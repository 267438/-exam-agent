"""
自定义课程 API：课程 CRUD、按天讲义、小测判分、本课问答（SSE）、生成内容 AI 审查。

- 一律 ``Depends(get_current_user)``；请求体不含 ``user_id``，非属主 404。
- ``CustomCourseError`` 统一转 ``HTTPException``：有 ``code`` 时
  ``detail={"code","message"}``，否则 ``detail=message``。
- 流式问答遵循方案 L7：``prepare_ask`` 内完成查库，生成器内**不接触任何 DB 对象**。
"""

from __future__ import annotations

import json
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.agents.custom_course_agent import CustomCourseAgent
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.usage_context import QuotaExceededError, UsageAccountingError, usage_scope, iter_with_usage_scope
from app.models.user import User
from app.schemas.custom_course_schema import (
    AskRequest,
    CourseCreateRequest,
    QuizSubmitRequest,
    RecallCompleteRequest,
)
from app.schemas.generation_review_schema import (
    GenerationReviewResponse,
    LessonAiReviewResponse,
)
from app.services.custom_course_errors import CustomCourseError
from app.services.custom_course_service import custom_course_service
from app.services.generation_review_service import (
    GenerationReviewError,
    generation_review_service,
)
from app.services.pre_generation import (
    complete_lesson_job,
    fill_outline_job,
    pregen_next_lesson,
)
from app.services.usage_service import usage_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/custom-courses", tags=["custom-courses"])


def _raise(e: CustomCourseError) -> None:
    """把自定义课程错误转换为 HTTPException。"""
    if e.code:
        raise HTTPException(
            status_code=e.status_code, detail={"code": e.code, "message": e.message}
        )
    raise HTTPException(status_code=e.status_code, detail=e.message)


def _raise_review(e: GenerationReviewError) -> None:
    """把审查错误转换为 HTTPException（detail 形态与自定义课程一致）。

    未配置审查模型走这里抛出 **503**——接口层兜底，防止前端在
    ``ai_review_available=false`` 之外用直连接口的方式绕过。
    """
    if e.code:
        raise HTTPException(
            status_code=e.status_code, detail={"code": e.code, "message": e.message}
        )
    raise HTTPException(status_code=e.status_code, detail=e.message)


# ==================== 课程生命周期 ====================

@router.post("", status_code=201)
def create_course(
    request: CourseCreateRequest,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """创建课程占位（generating），大纲在后台生成。"""
    user_id = user.id
    try:
        with usage_scope(user_id, "generate"):
            usage_service.assert_quota(user_id)
            course = custom_course_service.create_course(
                db, user_id, request, run_llm=False
            )
        background_tasks.add_task(fill_outline_job, user_id, course.id, course.generation_version)
        view = custom_course_service.get_detail(db, user_id, course.id)
        db.expunge_all()
        db.close()
        return view
    except QuotaExceededError as e:
        raise HTTPException(status_code=429, detail=str(e)) from e
    except CustomCourseError as e:
        _raise(e)


@router.get("")
def list_courses(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """当前用户的课程列表。"""
    user_id = user.id
    items = custom_course_service.list_courses(db, user_id)
    return {"items": items, "total": len(items)}


@router.get("/{course_id}")
def get_course(
    course_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """课程详情（含大纲与推导进度）。"""
    user_id = user.id
    try:
        return custom_course_service.get_detail(db, user_id, course_id)
    except CustomCourseError as e:
        _raise(e)


@router.post("/{course_id}/regenerate-outline")
def regenerate_outline(
    course_id: int,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """重新生成大纲（仅 draft / failed）。立刻返回 generating，LLM 后台跑。"""
    user_id = user.id
    try:
        with usage_scope(user_id, "generate"):
            usage_service.assert_quota(user_id)
            course = custom_course_service.begin_regenerate_outline(db, user_id, course_id)
        background_tasks.add_task(fill_outline_job, user_id, course_id, course.generation_version)
        view = custom_course_service.get_detail(db, user_id, course_id)
        db.expunge_all()
        db.close()
        return view
    except QuotaExceededError as e:
        raise HTTPException(status_code=429, detail=str(e)) from e
    except CustomCourseError as e:
        _raise(e)


@router.post("/{course_id}/revise-outline")
def revise_outline(
    course_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """按审查意见修订草稿大纲（仅 draft 且已审出问题）。LLM 失败保留旧大纲。"""
    user_id = user.id
    try:
        with usage_scope(user_id, "revise"):
            custom_course_service.revise_outline(db, user_id, course_id)
        return custom_course_service.get_detail(db, user_id, course_id)
    except QuotaExceededError as e:
        raise HTTPException(status_code=429, detail=str(e)) from e
    except CustomCourseError as e:
        _raise(e)


@router.post("/{course_id}/confirm")
def confirm_course(
    course_id: int,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """确认开课（draft → active），并后台预生成 Day 1 讲义。"""
    user_id = user.id
    try:
        custom_course_service.confirm(db, user_id, course_id)
        background_tasks.add_task(pregen_next_lesson, user_id, course_id, 1)
        view = custom_course_service.get_detail(db, user_id, course_id)
        db.expunge_all()
        db.close()
        return view
    except CustomCourseError as e:
        _raise(e)


@router.delete("/{course_id}", status_code=204)
def delete_course(
    course_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """级联删除本课全部行。"""
    user_id = user.id
    try:
        custom_course_service.delete_course(db, user_id, course_id)
    except CustomCourseError as e:
        _raise(e)


# ==================== 按天讲义 ====================

@router.get("/{course_id}/lessons/{day}")
def get_lesson(
    course_id: int,
    day: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """只读取某天讲义（无答案）。不调用 LLM。"""
    user_id = user.id
    try:
        return custom_course_service.get_lesson(db, user_id, course_id, day)
    except CustomCourseError as e:
        _raise(e)


@router.post("/{course_id}/lessons/{day}/generate")
def generate_lesson(
    course_id: int,
    day: int,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """显式触发生成某天讲义。占位后立刻返回，LLM 后台跑。"""
    user_id = user.id
    try:
        with usage_scope(user_id, "lesson"):
            view = custom_course_service.start_lesson_generation(
                db, user_id, course_id, day
            )
        version = view.pop("generation_version", None)
        if view.get("status") == "generating":
            background_tasks.add_task(complete_lesson_job, user_id, course_id, day, version)
        db.expunge_all()
        db.close()
        return view
    except QuotaExceededError as e:
        raise HTTPException(status_code=429, detail=str(e)) from e
    except CustomCourseError as e:
        _raise(e)


# ==================== 生成内容 AI 审查（CHG-026）====================
#
# 由**第二家模型**审查 LLM 生成物，结论仅建议、不门控、不自动重生成。
# 审查不会触发任何生成：讲义不存在 → 404，不调用 get_or_create_lesson。


@router.post("/{course_id}/review-outline", response_model=GenerationReviewResponse)
def review_outline(
    course_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GenerationReviewResponse:
    """审查草稿大纲。仅 ``draft`` 可审；他人课程 404。未配置审查模型 → 503。"""
    user_id = user.id
    try:
        with usage_scope(user_id, "review"):
            result = generation_review_service.review_outline(db, user_id, course_id)
    except QuotaExceededError as e:
        raise HTTPException(status_code=429, detail=str(e)) from e
    except GenerationReviewError as e:
        _raise_review(e)
    return GenerationReviewResponse(**result)


@router.post(
    "/{course_id}/lessons/{day}/review", response_model=GenerationReviewResponse
)
def review_lesson(
    course_id: int,
    day: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GenerationReviewResponse:
    """审查某天讲义与小测。讲义须已就绪；**只读**，不会触发生成。"""
    user_id = user.id
    try:
        with usage_scope(user_id, "review"):
            result = generation_review_service.review_lesson(db, user_id, course_id, day)
    except QuotaExceededError as e:
        raise HTTPException(status_code=429, detail=str(e)) from e
    except GenerationReviewError as e:
        _raise_review(e)
    return GenerationReviewResponse(**result)


@router.get("/{course_id}/lessons/{day}/ai-review", response_model=LessonAiReviewResponse)
def get_lesson_ai_review(
    course_id: int,
    day: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LessonAiReviewResponse:
    """
    只读某天讲义的审查结论（质检面板刷新用）。

    ★ 刻意**不**并入 ``GET /lessons/{day}``：那条 GET 的契约是学习视图、
    小测无答案（已有单测锁定），而审查意见可能直接点出答案。
    """
    user_id = user.id
    try:
        result = generation_review_service.get_lesson_review(db, user_id, course_id, day)
    except GenerationReviewError as e:
        _raise_review(e)
    return LessonAiReviewResponse(**result)


@router.post("/{course_id}/lessons/{day}/revise")
def revise_lesson(
    course_id: int,
    day: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """按审查意见修订某天讲义（须已就绪且已审出问题）。同步重写，可能耗时 10–40s。"""
    user_id = user.id
    try:
        with usage_scope(user_id, "revise"):
            return custom_course_service.revise_lesson(db, user_id, course_id, day)
    except QuotaExceededError as e:
        raise HTTPException(status_code=429, detail=str(e)) from e
    except CustomCourseError as e:
        _raise(e)


@router.post("/{course_id}/lessons/{day}/regenerate")
def regenerate_lesson(
    course_id: int,
    day: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """整单重生成某天讲义（须已就绪且为当前学习天）。同步重写，失败不落库。"""
    user_id = user.id
    try:
        with usage_scope(user_id, "lesson"):
            return custom_course_service.regenerate_lesson(db, user_id, course_id, day)
    except QuotaExceededError as e:
        raise HTTPException(status_code=429, detail=str(e)) from e
    except CustomCourseError as e:
        _raise(e)


# ==================== 小测 ====================

@router.get("/{course_id}/quiz/{day}")
def get_quiz(
    course_id: int,
    day: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """取某天小测题目（无答案）。"""
    user_id = user.id
    try:
        return custom_course_service.get_quiz(db, user_id, course_id, day)
    except CustomCourseError as e:
        _raise(e)


@router.post("/{course_id}/quiz/{day}/submit")
def submit_quiz(
    course_id: int,
    day: int,
    request: QuizSubmitRequest,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """
    提交小测作答并判分（2/3 通过）。

    通过后**后台预生成**下一天讲义（CHG-030）：判分是明确的 POST 用户动作。
    预生成复用 ``get_or_create_lesson`` 的全部门控（越界 / 已就绪 / 生成中均零花费早退），失败只记日志。
    """
    user_id = user.id
    try:
        result = custom_course_service.submit_quiz(
            db, user_id, course_id, day, [a.model_dump() for a in request.answers]
        )
    except CustomCourseError as e:
        _raise(e)
    first_pass = result.pop("first_pass", True)
    if first_pass and result.get("passed") and result.get("current_day", 0) > day:
        background_tasks.add_task(pregen_next_lesson, user_id, course_id, day + 1)
    db.expunge_all()
    db.close()
    return result


# ==================== 答对题召回 ====================

@router.get("/{course_id}/recalls")
def list_recalls(
    course_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """本课已到期的已掌握点。只读，不改到期日。"""
    user_id = user.id
    try:
        return custom_course_service.list_course_recalls(db, user_id, course_id)
    except CustomCourseError as e:
        _raise(e)


@router.post("/{course_id}/recalls/{recall_id}/complete")
def complete_recall(
    course_id: int,
    recall_id: int,
    request: RecallCompleteRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """还记得则拉长间隔，没记住则改为本地明天。他人的行返回 404。"""
    user_id = user.id
    try:
        return custom_course_service.complete_recall(
            db, user_id, course_id, recall_id, request.remembered
        )
    except CustomCourseError as e:
        _raise(e)


# ==================== 本课问答（SSE）====================

@router.post("/{course_id}/ask")
def ask_stream(
    course_id: int,
    request: AskRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """
    检索增强问答（SSE）。

    事件格式与 /api/ai-learning/ask/stream 一致：
    ``data: {"sources": [...]}`` → ``data: {"text": "..."}`` → ``data: [DONE]``，
    出错为 ``data: {"error": "..."}``。

    ★ ctx 在端点内查库构建为纯 dict；生成器内**不含任何 ORM 对象**。
    """
    user_id = user.id
    try:
        ctx = custom_course_service.prepare_ask(db, user_id, course_id, request.question)
        with usage_scope(user_id, "ask"):
            usage_service.assert_quota(user_id)
    except QuotaExceededError as e:
        raise HTTPException(status_code=429, detail=str(e)) from e
    except CustomCourseError as e:
        _raise(e)

    user_id = user.id

    db.expunge_all()
    db.close()

    def event_generator():
        try:
            yield f"data: {json.dumps({'sources': ctx['sources']}, ensure_ascii=False)}\n\n"
            for piece in iter_with_usage_scope(CustomCourseAgent().run_stream(request.question, ctx), user_id, "ask"):
                yield f"data: {json.dumps({'text': piece}, ensure_ascii=False)}\n\n"
            yield "data: [DONE]\n\n"
        except QuotaExceededError as e:
            yield f"data: {json.dumps({'error': str(e)}, ensure_ascii=False)}\n\n"
        except UsageAccountingError as e:
            yield f"data: {json.dumps({'error': str(e)}, ensure_ascii=False)}\n\n"
        except Exception as e:  # noqa: BLE001
            logger.warning("自定义课程流式问答失败: %s", type(e).__name__)
            yield f"data: {json.dumps({'error': '问答失败，请稍后重试'}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
