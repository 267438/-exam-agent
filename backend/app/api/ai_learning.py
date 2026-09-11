"""
大模型学习 API：检索增强问答、进度、小测判分、间隔复习、用户私有资料

端点分工约定（与 /api/plan、/api/review 一致）：
- 聊天走 /api/chat（module="大模型学习"）
- 结构化能力走本文件的 /api/ai-learning/*

★ CHG-010 变更：
- 全部端点要求登录，`user_id` 一律来自**已认证会话**（不再有默认值）；
- 新增 `ensure_seeded` 依赖：首次访问时为新用户播种学习基线（方案 §6.6 / L5 / L12）；
- `POST /ingest` **已下线**（方案 L3：该端点无鉴权且可污染全局课程数据），
  日常入库改用 CLI：`python -m scripts.ingest_ai_learning`；
- 流式端点遵循方案 L7：**查库在端点内完成，生成器内不接触任何 DB 对象**。
"""

import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.schemas.ai_learning_schema import (
    AskRequest,
    AskResponse,
    CompleteReviewResponse,
    DueReviewResponse,
    LessonResponse,
    MaterialCreateRequest,
    MaterialItem,
    MaterialListResponse,
    ProgressResponse,
    QuizResponse,
    QuizSubmitRequest,
    QuizSubmitResponse,
    SourceItem,
)
from app.services.ai_learning_service import ai_learning_service
from app.services.llm_service import llm_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/ai-learning", tags=["ai-learning"])


def ensure_seeded(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
    """
    依赖：确保当前用户的学习基线已播种，返回该用户。

    播种是幂等的（以 `users.seeded_at` 为依据），因此可安全地挂在
    所有「学习态」端点上——新用户第一次访问任意一个入口就会就绪，
    而不是等到某个特定页面才播种。
    """
    try:
        ai_learning_service.ensure_user_seeded(db, user.id)
    except Exception as e:  # noqa: BLE001
        # 播种失败不应阻塞读接口（进度为空也能正常展示），但必须留痕
        db.rollback()
        logger.exception("学习基线播种失败（user=%s，接口继续）：%s", user.id, e)
    return user


# ==================== 检索增强问答 ====================

@router.post("/ask", response_model=AskResponse)
async def ask(
    request: AskRequest,
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
) -> AskResponse:
    """
    检索增强问答：检索笔记 → 注入知识块 → 调用 LLM。

    只注入命中的 Top-K 段落（受 AI_LEARNING_MAX_CONTEXT_CHARS 约束），
    绝不注入整篇笔记，以控制数据外发面。
    检索范围限于「公共课程卡 ∪ 当前用户私有资料」。
    """
    try:
        knowledge_block, chunks = ai_learning_service.build_knowledge_block(
            db=db,
            query=request.question,
            user_id=user.id,
            top_k=request.top_k,
            with_progress=request.include_progress,
        )

        from app.services.prompt_service import build_system_prompt

        system_prompt = build_system_prompt(
            module="大模型学习",
            knowledge_block=knowledge_block,
        )
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": request.question},
        ]
        answer = llm_service.chat_completion(messages, temperature=0.3)

        return AskResponse(
            answer=answer,
            sources=[SourceItem(**s) for s in ai_learning_service.extract_sources(chunks)],
            knowledge_chars=len(knowledge_block),
            retrieval_empty=not chunks,
        )
    except Exception as e:  # noqa: BLE001
        logger.exception("大模型学习问答失败: %s", e)
        raise HTTPException(status_code=502, detail=f"问答失败：{e}")


@router.post("/ask/stream")
def ask_stream(
    request: AskRequest,
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """
    检索增强问答（SSE 流式）。

    SSE 格式与 /api/chat/stream 一致：每个 chunk 为 `data: {"text": "片段"}`，
    结束标志 `data: [DONE]`，出错为 `data: {"error": "..."}`。

    ★ 流式实现约束（方案 L7）：全部查库在**端点内**完成，
    生成器内只做 LLM 流式输出，不接触任何 DB / SQLAlchemy 对象。
    这样 DB 会话随请求正常关闭，也不会出现在 threadpool 中
    使用「由事件循环创建的 Session」这类不受支持的跨线程用法。

    ⚠️ 注意：当前前端 AskPanel 走的是**非流式** `/ask`，本端点暂无消费者。
    """
    knowledge_block, chunks = ai_learning_service.build_knowledge_block(
        db=db,
        query=request.question,
        user_id=user.id,
        top_k=request.top_k,
        with_progress=request.include_progress,
    )
    sources = ai_learning_service.extract_sources(chunks)

    from app.services.prompt_service import build_system_prompt

    system_prompt = build_system_prompt(
        module="大模型学习",
        knowledge_block=knowledge_block,
    )
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": request.question},
    ]

    def event_generator():
        """生成器内不引用 db / ORM 对象。"""
        try:
            # 先推来源，便于前端立即渲染引用
            meta = json.dumps({"sources": sources}, ensure_ascii=False)
            yield f"data: {meta}\n\n"
            for piece in llm_service.chat_completion_stream(messages, temperature=0.3):
                yield f"data: {json.dumps({'text': piece}, ensure_ascii=False)}\n\n"
            yield "data: [DONE]\n\n"
        except Exception as e:  # noqa: BLE001
            logger.exception("大模型学习流式问答失败: %s", e)
            yield f"data: {json.dumps({'error': str(e)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ==================== 进度与路线 ====================

@router.get("/progress", response_model=ProgressResponse)
async def get_progress(
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
) -> ProgressResponse:
    """学习进度总览（含 25 天路线与门控上限）。"""
    try:
        return ProgressResponse(**ai_learning_service.get_progress_summary(db, user.id))
    except Exception as e:  # noqa: BLE001
        logger.exception("获取学习进度失败: %s", e)
        raise HTTPException(status_code=500, detail=f"获取进度失败：{e}")


@router.get("/outline")
async def get_outline(
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
) -> dict:
    """25 天路线（progress 的 days 字段单独返回，便于前端单独取用）。"""
    summary = ai_learning_service.get_progress_summary(db, user.id)
    return {
        "total_days": summary["total_days"],
        "max_unlocked_day": summary["max_unlocked_day"],
        "days": summary["days"],
    }


# ==================== 学习内容 ====================

@router.get("/lesson", response_model=LessonResponse)
async def get_lesson(
    day: int | None = Query(default=None, ge=1, le=25, description="Day，缺省取当前应学习的 Day"),
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
) -> LessonResponse:
    """
    取某天的学习内容：复习衔接 → 知识点 → 练习目标 → 学习策略。

    内容块按笔记的文档顺序（seq）返回，正文为 Markdown，由前端渲染。
    小测题目与 25 天路线表不在本接口内（分别走 /quiz 与 /outline）。
    """
    try:
        result = ai_learning_service.get_lesson(db, user_id=user.id, day=day)
    except Exception as e:  # noqa: BLE001
        logger.exception("获取学习内容失败: %s", e)
        raise HTTPException(status_code=500, detail=f"获取学习内容失败：{e}")

    if not result:
        target = f"Day {day}" if day else "当前学习日"
        raise HTTPException(status_code=404, detail=f"{target} 暂无学习内容（笔记未覆盖该 Day）")
    return LessonResponse(**result)


# ==================== 小测 ====================

@router.get("/quiz", response_model=QuizResponse)
async def get_quiz(
    day: int | None = Query(default=None, ge=1, le=25, description="Day，缺省取当前应练习的那天"),
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
) -> QuizResponse:
    """
    取小测题目。笔记原文不含答案，判分在提交时由 LLM 执行。

    不传 day 时按**学习进度**选天（已通过的天 + 1），不再按到期复习选天，
    否则会被长期存在的薄弱点卡在旧 Day 上无法前进。
    """
    try:
        return QuizResponse(**ai_learning_service.get_quiz(db=db, user_id=user.id, day=day))
    except Exception as e:  # noqa: BLE001
        logger.exception("获取小测失败: %s", e)
        raise HTTPException(status_code=500, detail=f"获取小测失败：{e}")


@router.post("/quiz/submit", response_model=QuizSubmitResponse)
async def submit_quiz(
    request: QuizSubmitRequest,
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
) -> QuizSubmitResponse:
    """
    提交小测作答：对照该 Day 知识点原文判分，结果落库。

    - 判错/部分正确的题目写入**当前用户**的错题本（module="大模型学习"）
    - 按得分调整该 Day 知识卡的复习间隔
    - 满分通过时在响应的 next_day 里给出可推进的下一日
    - 资料不足以判定时 judgement="无法判定"，且不写错题本（避免脏数据）
    """
    try:
        result = ai_learning_service.grade_quiz(
            db=db,
            user_id=user.id,
            day=request.day,
            answers=[a.model_dump() for a in request.answers],
        )
        return QuizSubmitResponse(**result)
    except Exception as e:  # noqa: BLE001
        logger.exception("小测判分失败: %s", e)
        raise HTTPException(status_code=502, detail=f"判分失败：{e}")


# ==================== 间隔复习 ====================

@router.get("/review/due", response_model=DueReviewResponse)
async def due_reviews(
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
) -> DueReviewResponse:
    """到期复习项（薄弱点优先，逾期越久越靠前）。"""
    try:
        return DueReviewResponse(**ai_learning_service.list_due_reviews(db, user.id))
    except Exception as e:  # noqa: BLE001
        logger.exception("获取到期复习失败: %s", e)
        raise HTTPException(status_code=500, detail=f"获取到期复习失败：{e}")


@router.post("/review/{chunk_id}/complete", response_model=CompleteReviewResponse)
async def complete_review(
    chunk_id: int,
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
) -> CompleteReviewResponse:
    """标记复习完成并推进间隔（薄弱点卡间隔上限 7 天）。

    只作用于**当前用户**的复习记录；他人的 chunk 无对应记录 → 404。
    """
    result = ai_learning_service.complete_review(db, user_id=user.id, chunk_id=chunk_id)
    if not result:
        raise HTTPException(status_code=404, detail="复习记录不存在")
    return CompleteReviewResponse(**result)


# ==================== 用户私有资料（方案 §7.3）====================

@router.get("/materials", response_model=MaterialListResponse)
async def list_materials(
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
) -> MaterialListResponse:
    """列出**当前用户**的私有资料卡（不含平台课程卡）。"""
    items = ai_learning_service.list_user_materials(db, user.id)
    return MaterialListResponse(
        count=len(items),
        items=[MaterialItem(**i) for i in items],
    )


@router.post("/materials", response_model=MaterialItem, status_code=201)
async def create_material(
    request: MaterialCreateRequest,
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
) -> MaterialItem:
    """
    新增一条用户私有资料卡。

    ★ 所有权由服务端强制赋值（`owner_user_id = user.id`），
    请求体不接受该字段——否则调用方可把资料写进他人空间。
    写入后只失效**该用户**的检索索引缓存。
    """
    try:
        result = ai_learning_service.create_user_material(
            db=db,
            user_id=user.id,
            title=request.title,
            content=request.content,
            day=request.day,
            section_type=request.section_type,
            tags=request.tags,
        )
    except Exception as e:  # noqa: BLE001
        logger.exception("新增私有资料失败: %s", e)
        raise HTTPException(status_code=500, detail=f"新增私有资料失败：{e}")
    return MaterialItem(**result)


@router.delete("/materials/{chunk_id}", status_code=204)
async def delete_material(
    chunk_id: int,
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
) -> None:
    """删除**当前用户自己**的私有资料卡（他人的或课程卡一律 404）。"""
    deleted = ai_learning_service.delete_user_material(db, user.id, chunk_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="资料不存在或无权删除")
