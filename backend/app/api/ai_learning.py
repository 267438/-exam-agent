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

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.usage_context import QuotaExceededError, UsageAccountingError, usage_scope, iter_with_usage_scope
from app.models.user import User
from app.models.ai_learning import DEFAULT_COURSE_SLUG
from app.schemas.ai_learning_schema import (
    AskRequest,
    AskResponse,
    CompleteReviewResponse,
    CompleteReviewRequest,
    PracticeSubmitRequest,
    DueReviewResponse,
    GeneratedDayResponse,
    GenerationActionResponse,
    GenerationStatusResponse,
    LessonResponse,
    MaterialCreateRequest,
    MaterialItem,
    MaterialListResponse,
    ProgressResponse,
    PublicCourseItem,
    QuizResponse,
    QuizSubmitRequest,
    QuizSubmitResponse,
    SourceItem,
)
from app.schemas.generation_review_schema import GenerationReviewResponse
from app.services.ai_learning_service import (
    DayLockedError,
    GenerationError,
    ai_learning_service,
)
from app.services.public_course_catalog import CatalogError, get_course, list_courses
from app.services.generation_review_service import (
    GenerationReviewError,
    generation_review_service,
)
from app.services.llm_service import llm_service
from app.services.pre_generation import continue_day_generation_job, pregen_next_day
from app.services.usage_service import usage_service
from app.services.learning_grading import QuizAnswerError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/ai-learning", tags=["ai-learning"])


def course_slug_param(
    course_slug: str = Query(default=DEFAULT_COURSE_SLUG, description="公开课 slug"),
) -> str:
    """校验 catalog 中的 slug；未知则 404。"""
    try:
        return get_course(course_slug).slug
    except CatalogError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def _generation_http_error(exc: GenerationError) -> HTTPException:
    """把生成业务错误转成 HTTPException（detail 形态与自定义课程一致）。"""
    detail: object = exc.message
    if exc.code:
        detail = {"code": exc.code, "message": exc.message}
    return HTTPException(status_code=exc.status_code, detail=detail)


def ensure_seeded(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    course_slug: str = Depends(course_slug_param),
) -> User:
    """
    依赖：确保当前用户**该课**的学习基线已播种，返回该用户。

    播种是幂等的（以 `ai_learning_seed` 为依据），因此可安全地挂在
    所有「学习态」端点上——新用户第一次访问任意一个入口就会就绪。
    首页禁止挂本依赖（会写库）。
    """
    user_id = user.id
    try:
        ai_learning_service.ensure_user_seeded(db, user_id, course_slug=course_slug)
    except UsageAccountingError as e:
        raise HTTPException(status_code=503, detail=str(e)) from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="数据库暂不可用，请稍后重试") from None
    except Exception as e:  # noqa: BLE001
        # 播种失败不应阻塞读接口（进度为空也能正常展示），但必须留痕
        db.rollback()
        logger.exception("学习基线播种失败（user=%s，接口继续）：%s", user_id, e)
    return user


@router.get("/courses", response_model=list[PublicCourseItem])
async def list_public_courses(
    user: User = Depends(get_current_user),
) -> list[PublicCourseItem]:
    """既定公开课目录（只读，不播种）。"""
    user_id = user.id
    _ = user
    return [
        PublicCourseItem(
            slug=c.slug,
            title=c.title,
            total_days=c.total_days,
            allow_generated_days=c.allow_generated_days,
            source=c.source,
        )
        for c in list_courses()
    ]


# ==================== 检索增强问答 ====================

@router.post("/ask", response_model=AskResponse)
async def ask(
    request: AskRequest,
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
    course_slug: str = Depends(course_slug_param),
) -> AskResponse:
    """
    检索增强问答：检索笔记 → 注入知识块 → 调用 LLM。

    只注入命中的 Top-K 段落（受 AI_LEARNING_MAX_CONTEXT_CHARS 约束），
    绝不注入整篇笔记，以控制数据外发面。
    检索范围限于「公共课程卡 ∪ 当前用户私有资料」。
    """
    user_id = user.id
    try:
        knowledge_block, chunks = ai_learning_service.build_knowledge_block(
            db=db,
            query=request.question,
            user_id=user_id,
            top_k=request.top_k,
            with_progress=request.include_progress,
            course_slug=course_slug,
        )

        from app.services.prompt_service import build_system_prompt

        system_prompt = build_system_prompt(
            module="大模型学习",
            knowledge_block=knowledge_block,
            display_name=user.display_name if isinstance(user.display_name, str) else "",
        )
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": request.question},
        ]
        db.expunge_all()
        db.close()
        with usage_scope(user_id, "ask"):
            answer = llm_service.chat_completion(messages, temperature=0.3)

        return AskResponse(
            answer=answer,
            sources=[SourceItem(**s) for s in ai_learning_service.extract_sources(chunks)],
            knowledge_chars=len(knowledge_block),
            retrieval_empty=not chunks,
        )
    except QuotaExceededError as e:
        raise HTTPException(status_code=429, detail=str(e)) from e
    except UsageAccountingError as e:
        raise HTTPException(status_code=503, detail=str(e)) from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="数据库暂不可用，请稍后重试") from None
    except Exception as e:  # noqa: BLE001
        logger.exception("大模型学习问答失败: %s", e)
        raise HTTPException(status_code=502, detail="问答失败，请稍后重试")


@router.post("/ask/stream")
def ask_stream(
    request: AskRequest,
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
    course_slug: str = Depends(course_slug_param),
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
    user_id = user.id
    knowledge_block, chunks = ai_learning_service.build_knowledge_block(
        db=db,
        query=request.question,
        user_id=user_id,
        top_k=request.top_k,
        with_progress=request.include_progress,
        course_slug=course_slug,
    )
    sources = ai_learning_service.extract_sources(chunks)

    from app.services.prompt_service import build_system_prompt

    system_prompt = build_system_prompt(
        module="大模型学习",
        knowledge_block=knowledge_block,
        display_name=user.display_name if isinstance(user.display_name, str) else "",
    )
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": request.question},
    ]
    user_id = user.id
    try:
        with usage_scope(user_id, "ask"):
            usage_service.assert_quota(user_id)
    except QuotaExceededError as e:
        raise HTTPException(status_code=429, detail=str(e)) from e

    db.expunge_all()
    db.close()

    def event_generator():
        """生成器内不引用 db / ORM 对象。"""
        try:
            meta = json.dumps({"sources": sources}, ensure_ascii=False)
            yield f"data: {meta}\n\n"
            for piece in iter_with_usage_scope(llm_service.chat_completion_stream(messages, temperature=0.3), user_id, "ask"):
                yield f"data: {json.dumps({'text': piece}, ensure_ascii=False)}\n\n"
            yield "data: [DONE]\n\n"
        except QuotaExceededError as e:
            yield f"data: {json.dumps({'error': str(e)}, ensure_ascii=False)}\n\n"
        except UsageAccountingError as e:
            yield f"data: {json.dumps({'error': str(e)}, ensure_ascii=False)}\n\n"
        except Exception as e:  # noqa: BLE001
            logger.warning("大模型学习流式问答失败: %s", type(e).__name__)
            yield f"data: {json.dumps({'error': '问答失败，请稍后重试'}, ensure_ascii=False)}\n\n"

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
    course_slug: str = Depends(course_slug_param),
) -> ProgressResponse:
    """学习进度总览（含该课路线与门控上限）。"""
    user_id = user.id
    try:
        return ProgressResponse(**ai_learning_service.get_progress_summary(db, user_id, course_slug=course_slug))
    except UsageAccountingError as e:
        raise HTTPException(status_code=503, detail=str(e)) from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="数据库暂不可用，请稍后重试") from None
    except Exception as e:  # noqa: BLE001
        logger.exception("获取学习进度失败: %s", e)
        raise HTTPException(status_code=500, detail="获取进度失败，请稍后重试")


@router.get("/outline")
async def get_outline(
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
    course_slug: str = Depends(course_slug_param),
) -> dict:
    """该课路线（progress 的 days 字段单独返回，便于前端单独取用）。"""
    user_id = user.id
    summary = ai_learning_service.get_progress_summary(db, user_id, course_slug=course_slug)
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
    course_slug: str = Depends(course_slug_param),
) -> LessonResponse:
    """
    取某天的学习内容：复习衔接 → 知识点 → 练习目标 → 学习策略。

    内容块按笔记的文档顺序（seq）返回，正文为 Markdown，由前端渲染。
    小测题目与 25 天路线表不在本接口内（分别走 /quiz 与 /outline）。

    ★ 该天属于「当前待学日」且内容缺失时，本接口会**按需触发生成**；
    内容尚未就绪时返回 200 且 ``generation_status`` 非 active、``sections`` 为空，
    由前端渲染生成/审阅面板——**不再用 404 表示「还没生成」**，
    404 只保留给「Day 未解锁」。
    """
    user_id = user.id
    try:
        result = ai_learning_service.get_lesson(
            db, user_id=user_id, day=day, course_slug=course_slug,
        )
    except DayLockedError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except UsageAccountingError as e:
        raise HTTPException(status_code=503, detail=str(e)) from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="数据库暂不可用，请稍后重试") from None
    except Exception as e:  # noqa: BLE001
        logger.exception("获取学习内容失败: %s", e)
        raise HTTPException(status_code=500, detail="获取学习内容失败，请稍后重试")

    return LessonResponse(**result)


# ==================== 小测 ====================

@router.get("/quiz", response_model=QuizResponse)
async def get_quiz(
    day: int | None = Query(default=None, ge=1, le=25, description="Day，缺省取当前应练习的那天"),
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
    course_slug: str = Depends(course_slug_param),
) -> QuizResponse:
    """
    取小测题目。笔记原文不含答案，判分在提交时由 LLM 执行。

    不传 day 时按**学习进度**选天（已通过的天 + 1），不再按到期复习选天，
    否则会被长期存在的薄弱点卡在旧 Day 上无法前进。
    """
    user_id = user.id
    try:
        return QuizResponse(**ai_learning_service.get_quiz(
            db=db, user_id=user_id, day=day, course_slug=course_slug,
        ))
    except DayLockedError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except UsageAccountingError as e:
        raise HTTPException(status_code=503, detail=str(e)) from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="数据库暂不可用，请稍后重试") from None
    except Exception as e:  # noqa: BLE001
        logger.exception("获取小测失败: %s", e)
        raise HTTPException(status_code=500, detail="获取小测失败，请稍后重试")


@router.post("/quiz/submit", response_model=QuizSubmitResponse)
async def submit_quiz(
    request: QuizSubmitRequest,
    background_tasks: BackgroundTasks,
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
    course_slug: str = Depends(course_slug_param),
) -> QuizSubmitResponse:
    """
    提交小测作答：对照该 Day 知识点原文判分，结果落库。

    - 判错/部分正确的题目写入**当前用户**的错题本（module="大模型学习"）
    - 按得分调整该 Day 知识卡的复习间隔
    - 满分通过时在响应的 next_day 里给出可推进的下一日
    - 满分通过后**后台预生成**下一日内容（CHG-030）：判分是明确的 POST
      用户动作，此刻顺带把 Day N+1 生成起来，用户进入下一天时通常已就绪。
      预生成复用 ``generate_day_content`` 的全部门控（非当前待学天、平台课
      已覆盖、已在生成等情况零花费早退），失败只记日志不影响本响应。
    - 资料不足以判定时 judgement="无法判定"，且不写错题本（避免脏数据）
    """
    user_id = user.id
    try:
        with usage_scope(user_id, "grade"):
            result = ai_learning_service.grade_quiz(
                db=db,
                user_id=user_id,
                day=request.day,
                answers=[a.model_dump() for a in request.answers],
                course_slug=course_slug,
            )
        spec = get_course(course_slug)
        if (
            spec.allow_generated_days
            and result.pop("first_pass", True)
            and result.get("total")
            and result.get("score", 0) >= result["total"]
            and request.day < spec.unlock_ceiling()
        ):
            background_tasks.add_task(
                pregen_next_day, user_id, request.day + 1, spec.unlock_ceiling()
            )
        response = QuizSubmitResponse(**result)
        db.expunge_all()
        db.close()
        return response
    except DayLockedError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except QuotaExceededError as e:
        raise HTTPException(status_code=429, detail=str(e)) from e
    except GenerationError as e:
        raise _generation_http_error(e) from None
    except QuizAnswerError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except UsageAccountingError as e:
        raise HTTPException(status_code=503, detail=str(e)) from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="数据库暂不可用，请稍后重试") from None
    except Exception as e:  # noqa: BLE001
        logger.exception("小测判分失败: %s", e)
        raise HTTPException(status_code=502, detail="判分失败，请稍后重试")


# ==================== 间隔复习 ====================

@router.get("/review/due", response_model=DueReviewResponse)
async def due_reviews(
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
    course_slug: str = Depends(course_slug_param),
) -> DueReviewResponse:
    """到期复习项（薄弱点优先，逾期越久越靠前）。"""
    user_id = user.id
    try:
        return DueReviewResponse(
            **ai_learning_service.list_due_reviews(db, user_id, course_slug=course_slug)
        )
    except UsageAccountingError as e:
        raise HTTPException(status_code=503, detail=str(e)) from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="数据库暂不可用，请稍后重试") from None
    except Exception as e:  # noqa: BLE001
        logger.exception("获取到期复习失败: %s", e)
        raise HTTPException(status_code=500, detail="获取到期复习失败，请稍后重试")


@router.post("/review/{chunk_id}/complete", response_model=CompleteReviewResponse)
async def complete_review(
    chunk_id: int,
    request: CompleteReviewRequest,
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
    course_slug: str = Depends(course_slug_param),
) -> CompleteReviewResponse:
    """标记复习完成并推进间隔（薄弱点卡间隔上限 7 天）。

    只作用于**当前用户**的复习记录；他人的 chunk 无对应记录 → 404。
    """
    user_id = user.id
    if not request.recall.strip():
        raise HTTPException(status_code=400, detail="请先填写回忆作答。")
    try:
        result = ai_learning_service.complete_review(
            db, user_id=user_id, chunk_id=chunk_id,
            outcome=request.outcome, course_slug=course_slug,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not result:
        raise HTTPException(status_code=404, detail="复习记录不存在")
    return CompleteReviewResponse(**result)


@router.post("/practice/{day}")
async def submit_practice(
    request: PracticeSubmitRequest,
    day: int = Path(ge=1, le=25),
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
    course_slug: str = Depends(course_slug_param),
) -> dict:
    """保存当前用户的实战自评证据，不执行代码，不改变小测门控。"""
    user_id = user.id
    try:
        return ai_learning_service.submit_practice(
            db, user_id, day, course_slug,
            request.command, request.result, request.checked_items,
        )
    except DayLockedError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except GenerationError as exc:
        raise _generation_http_error(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ==================== 用户私有资料（方案 §7.3）====================

@router.get("/materials", response_model=MaterialListResponse)
async def list_materials(
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
) -> MaterialListResponse:
    """列出**当前用户**的私有资料卡（不含平台课程卡）。"""
    user_id = user.id
    items = ai_learning_service.list_user_materials(db, user_id)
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

    ★ 所有权由服务端强制赋值（`owner_user_id = user_id`），
    请求体不接受该字段——否则调用方可把资料写进他人空间。
    写入后只失效**该用户**的检索索引缓存。
    """
    user_id = user.id
    try:
        result = ai_learning_service.create_user_material(
            db=db,
            user_id=user_id,
            title=request.title,
            content=request.content,
            day=request.day,
            section_type=request.section_type,
            tags=request.tags,
        )
    except UsageAccountingError as e:
        raise HTTPException(status_code=503, detail=str(e)) from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="数据库暂不可用，请稍后重试") from None
    except Exception as e:  # noqa: BLE001
        logger.exception("新增私有资料失败: %s", e)
        raise HTTPException(status_code=500, detail="新增私有资料失败，请稍后重试")
    return MaterialItem(**result)


@router.delete("/materials/{chunk_id}", status_code=204)
async def delete_material(
    chunk_id: int,
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
) -> None:
    """删除**当前用户自己**的私有资料卡（他人的或课程卡一律 404）。"""
    user_id = user.id
    deleted = ai_learning_service.delete_user_material(db, user_id, chunk_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="资料不存在或无权删除")


# ==================== 按需生成下一日课程 ====================
#
# 场景：满分通过 Day N 后课程内容只到 Day N（平台笔记的覆盖范围），
# 学习无法继续。本组接口让系统按需生成 Day N+1。
#
# 三条约束（详见 services/ai_learning_service「按需生成下一日课程」段）：
# 1. **私有**：生成物 owner 恒为当前用户，API 侧永远写不了公共课程卡；
# 2. **待审**：先落 ai_learning_generated_day，审核通过才物化为可学 chunk；
# 3. **惰性**：取课 / 取题命中「当前待学日」且内容缺失时会自动触发。


@router.get("/day-content/status", response_model=GenerationStatusResponse)
async def get_day_content_status(
    day: int = Query(..., ge=1, le=25, description="要查询的 Day"),
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
    course_slug: str = Depends(course_slug_param),
) -> GenerationStatusResponse:
    """只读查询某天的生成状态（前端轮询用，**不触发**任何生成）。"""
    user_id = user.id
    try:
        ai_learning_service.assert_day_accessible(db, user_id, day, course_slug=course_slug)
    except DayLockedError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e

    # ★ 必须用只读方法:不能用 get_lesson（它会按需触发生成,让 GET 产生副作用）
    status = ai_learning_service.get_generation_status(
        db, user_id, day, course_slug=course_slug,
    )
    record = ai_learning_service.get_generated_day(db, user_id, day)
    return GenerationStatusResponse(
        day=day,
        status=status,
        error_message=record["error_message"] if record else "",
        updated_at=record["updated_at"] if record else "",
    )


@router.get("/day-content/{day}", response_model=GeneratedDayResponse)
async def get_generated_day(
    day: int = Path(..., ge=1, le=25, description="要查看的 Day"),
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
) -> GeneratedDayResponse:
    """
    查看**本人**某天的生成内容全文（含小测答案与解析），供人工审阅。

    他人内容与不存在的记录一律 404（不返回 403，避免泄漏记录是否存在）。
    """
    user_id = user.id
    record = ai_learning_service.get_generated_day(db, user_id, day)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Day {day} 没有生成记录")
    return GeneratedDayResponse(**record)


@router.post("/day-content/{day}/approve", response_model=GenerationActionResponse)
async def approve_generated_day(
    day: int = Path(..., ge=1, le=25, description="目标 Day"),
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
) -> GenerationActionResponse:
    """
    审核通过：把待审内容物化为该用户的私有卡，Day 随即可学、可出题。

    幂等——重复调用不会产生重复卡片（内部整体替换）。
    """
    user_id = user.id
    try:
        result = ai_learning_service.approve_generated_day(db, user_id, day)
    except GenerationError as e:
        raise _generation_http_error(e) from e
    except UsageAccountingError as e:
        raise HTTPException(status_code=503, detail=str(e)) from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="数据库暂不可用，请稍后重试") from None
    except Exception as e:  # noqa: BLE001
        logger.exception("审核生成内容失败: %s", e)
        raise HTTPException(status_code=500, detail="审核失败，请稍后重试")
    return GenerationActionResponse(**result)


@router.post("/day-content/{day}/reject", response_model=GenerationActionResponse)
async def reject_generated_day(
    day: int = Path(..., ge=1, le=25, description="目标 Day"),
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
) -> GenerationActionResponse:
    """弃用某天的生成内容（同时撤下已物化的卡片），此后不再自动重生。"""
    user_id = user.id
    try:
        result = ai_learning_service.reject_generated_day(db, user_id, day)
    except GenerationError as e:
        raise _generation_http_error(e) from e
    except UsageAccountingError as e:
        raise HTTPException(status_code=503, detail=str(e)) from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="数据库暂不可用，请稍后重试") from None
    except Exception as e:  # noqa: BLE001
        logger.exception("弃用生成内容失败: %s", e)
        raise HTTPException(status_code=500, detail="弃用失败，请稍后重试")
    return GenerationActionResponse(**result)


@router.post("/day-content/{day}/generate", response_model=GenerationActionResponse)
async def generate_day_content(
    background_tasks: BackgroundTasks,
    day: int = Path(..., ge=1, le=25, description="目标 Day"),
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
    course_slug: str = Depends(course_slug_param),
) -> GenerationActionResponse:
    """
    显式触发（首生成 / 重新生成）某天课程内容。

    先落 ``generating`` 占位并立刻返回；LLM 在后台任务中跑完。
    前端靠轮询 ``GET /day-content/status`` 感知 ``pending_review`` / ``failed``。
    """
    user_id = user.id
    try:
        with usage_scope(user_id, "generate"):
            result = ai_learning_service.generate_day_content(
                db, user_id, day, run_llm=False, course_slug=course_slug,
            )
    except DayLockedError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except GenerationError as e:
        raise _generation_http_error(e) from e
    except QuotaExceededError as e:
        raise HTTPException(status_code=429, detail=str(e)) from e
    except UsageAccountingError as e:
        raise HTTPException(status_code=503, detail=str(e)) from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="数据库暂不可用，请稍后重试") from None
    except Exception as e:  # noqa: BLE001
        logger.exception("生成课程内容失败: %s", e)
        raise HTTPException(status_code=500, detail="生成失败，请稍后重试")
    if result.get("accepted"):
        background_tasks.add_task(continue_day_generation_job, user_id, day, result.pop("generation_version"))
    response = GenerationActionResponse(**{k: v for k, v in result.items() if k != "accepted"})
    db.expunge_all()
    db.close()
    return response


@router.post("/day-content/{day}/review", response_model=GenerationReviewResponse)
async def review_day_content(
    day: int = Path(..., ge=1, le=25, description="目标 Day"),
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
) -> GenerationReviewResponse:
    """
    让**第二家模型**审查某天生成的内容与小测（CHG-026）。

    - 仅 ``pending_review``（确认生效前）与 ``active``（已生效复查）可审；
      生成中 / 失败 / 已弃用一律 409。
    - 结论**仅建议**：不门控、不影响 `approve`、不自动重新生成。
    - **只读生成物**：不会触发任何生成（生成入口仍只有 `/generate`）。
    - 审查期间内容被重新生成 → 指纹不一致 → 409 且**不写库**。
    """
    user_id = user.id
    try:
        with usage_scope(user_id, "review"):
            result = generation_review_service.review_day_content(db, user_id, day)
    except QuotaExceededError as e:
        raise HTTPException(status_code=429, detail=str(e)) from e
    except GenerationReviewError as e:
        detail: object = e.message
        if e.code:
            detail = {"code": e.code, "message": e.message}
        raise HTTPException(status_code=e.status_code, detail=detail) from e
    return GenerationReviewResponse(**result)


@router.post("/day-content/{day}/revise", response_model=GenerationActionResponse)
async def revise_day_content(
    day: int = Path(..., ge=1, le=25, description="目标 Day"),
    user: User = Depends(ensure_seeded),
    db: Session = Depends(get_db),
    course_slug: str = Depends(course_slug_param),
) -> GenerationActionResponse:
    """
    按审查意见修订某天的生成内容（主模型重写，生成级耗时）。

    - 仅 ``pending_review`` / ``active`` 且已审出问题可修订；否则 409 / 400。
    - 门控同 ``/generate``：只允许修订当前待学的 Day。
    - 修订成功清空旧审查结论；失败恢复原稿到待审。
    """
    user_id = user.id
    try:
        with usage_scope(user_id, "revise"):
            result = ai_learning_service.revise_day_content(
                db, user_id, day, course_slug=course_slug,
            )
    except GenerationError as e:
        raise _generation_http_error(e) from e
    except QuotaExceededError as e:
        raise HTTPException(status_code=429, detail=str(e)) from e
    except UsageAccountingError as e:
        raise HTTPException(status_code=503, detail=str(e)) from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=503, detail="数据库暂不可用，请稍后重试") from None
    except Exception as e:  # noqa: BLE001
        logger.exception("按审查意见修订生成内容失败: %s", e)
        raise HTTPException(status_code=500, detail="修订失败，请稍后重试")
    return GenerationActionResponse(**result)
