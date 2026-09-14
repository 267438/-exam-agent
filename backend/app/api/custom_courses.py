"""
自定义课程 API：课程 CRUD、按天讲义、小测判分、本课问答（SSE）。

- 一律 ``Depends(get_current_user)``；请求体不含 ``user_id``，非属主 404。
- ``CustomCourseError`` 统一转 ``HTTPException``：有 ``code`` 时
  ``detail={"code","message"}``，否则 ``detail=message``。
- 流式问答遵循方案 L7：``prepare_ask`` 内完成查库，生成器内**不接触任何 DB 对象**。
"""

from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.agents.custom_course_agent import CustomCourseAgent
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.schemas.custom_course_schema import (
    AskRequest,
    CourseCreateRequest,
    QuizSubmitRequest,
)
from app.services.custom_course_errors import CustomCourseError
from app.services.custom_course_service import custom_course_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/custom-courses", tags=["custom-courses"])


def _raise(e: CustomCourseError) -> None:
    """把自定义课程错误转换为 HTTPException。"""
    if e.code:
        raise HTTPException(
            status_code=e.status_code, detail={"code": e.code, "message": e.message}
        )
    raise HTTPException(status_code=e.status_code, detail=e.message)


# ==================== 课程生命周期 ====================

@router.post("", status_code=201)
def create_course(
    request: CourseCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """创建课程并生成大纲（draft）。LLM 失败不落课程行。"""
    try:
        course = custom_course_service.create_course(db, user.id, request)
        return custom_course_service.get_detail(db, user.id, course.id)
    except CustomCourseError as e:
        _raise(e)


@router.get("")
def list_courses(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """当前用户的课程列表。"""
    items = custom_course_service.list_courses(db, user.id)
    return {"items": items, "total": len(items)}


@router.get("/{course_id}")
def get_course(
    course_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """课程详情（含大纲与推导进度）。"""
    try:
        return custom_course_service.get_detail(db, user.id, course_id)
    except CustomCourseError as e:
        _raise(e)


@router.post("/{course_id}/regenerate-outline")
def regenerate_outline(
    course_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """重新生成大纲（仅 draft）。"""
    try:
        custom_course_service.regenerate_outline(db, user.id, course_id)
        return custom_course_service.get_detail(db, user.id, course_id)
    except CustomCourseError as e:
        _raise(e)


@router.post("/{course_id}/confirm")
def confirm_course(
    course_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """确认开课（draft → active）。"""
    try:
        custom_course_service.confirm(db, user.id, course_id)
        return custom_course_service.get_detail(db, user.id, course_id)
    except CustomCourseError as e:
        _raise(e)


@router.delete("/{course_id}", status_code=204)
def delete_course(
    course_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """级联删除本课全部行。"""
    try:
        custom_course_service.delete_course(db, user.id, course_id)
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
    """读或同步生成某天讲义（无答案）。可能耗时 10–40s。"""
    try:
        return custom_course_service.get_or_create_lesson(db, user.id, course_id, day)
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
    try:
        return custom_course_service.get_quiz(db, user.id, course_id, day)
    except CustomCourseError as e:
        _raise(e)


@router.post("/{course_id}/quiz/{day}/submit")
def submit_quiz(
    course_id: int,
    day: int,
    request: QuizSubmitRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """提交小测作答并判分（2/3 通过）。"""
    try:
        return custom_course_service.submit_quiz(
            db, user.id, course_id, day, [a.model_dump() for a in request.answers]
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
    try:
        ctx = custom_course_service.prepare_ask(db, user.id, course_id, request.question)
    except CustomCourseError as e:
        _raise(e)

    def event_generator():
        try:
            yield f"data: {json.dumps({'sources': ctx['sources']}, ensure_ascii=False)}\n\n"
            for piece in CustomCourseAgent().run_stream(request.question, ctx):
                yield f"data: {json.dumps({'text': piece}, ensure_ascii=False)}\n\n"
            yield "data: [DONE]\n\n"
        except Exception as e:  # noqa: BLE001
            logger.exception("自定义课程流式问答失败: %s", e)
            yield f"data: {json.dumps({'error': '问答失败，请稍后重试'}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
