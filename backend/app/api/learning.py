"""Agent 学习进度 API：读当前课、交小测、记仓库验收、达标翻页。

Agent 只返回文本；写 ``progress.json`` / 课文文件 / README 全部在
``learning_progress_service``，本层只做 HTTP 适配。
"""

import logging

from fastapi import APIRouter, HTTPException

from app.schemas.learning_schema import (
    AdvanceRequest,
    LearningProgressResponse,
    QuizSubmitRequest,
    RepoCheckRequest,
)
from app.services.learning_progress_service import (
    GateNotPassed,
    ProgressError,
    RepoCheckFailed,
    advance_if_ready,
    get_current,
    mark_repo_check,
    submit_quiz,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/learning", tags=["learning"])


def _http_error(exc: ProgressError, status_code: int = 404) -> HTTPException:
    return HTTPException(status_code=status_code, detail=str(exc))


@router.get("/current", response_model=LearningProgressResponse)
async def get_learning_current() -> LearningProgressResponse:
    """读取当前课指针与课文正文。第二次进入学习只打这个接口。"""
    try:
        payload = get_current()
    except ProgressError as exc:
        raise _http_error(exc) from exc
    return LearningProgressResponse(**payload)


@router.post("/quiz", response_model=LearningProgressResponse)
async def post_learning_quiz(request: QuizSubmitRequest) -> LearningProgressResponse:
    """提交当天小测并落盘到 logs/dayNN-attempt.md。"""
    try:
        payload = submit_quiz(request.answers)
    except ProgressError as exc:
        raise _http_error(exc, status_code=400) from exc
    return LearningProgressResponse(**payload)


@router.post("/repo-check", response_model=LearningProgressResponse)
async def post_learning_repo_check(request: RepoCheckRequest) -> LearningProgressResponse:
    """运行当天仓库验收命令（不采信 request.passed）。"""
    try:
        payload = mark_repo_check(request.passed)
    except RepoCheckFailed as exc:
        logger.info("仓库验收未通过：Day %s rc=%s", exc.current_day, exc.returncode)
        raise HTTPException(
            status_code=400,
            detail={
                "message": str(exc),
                "current_day": exc.current_day,
                "command": exc.command,
                "returncode": exc.returncode,
                "log": exc.log,
            },
        ) from exc
    except ProgressError as exc:
        raise _http_error(exc) from exc
    return LearningProgressResponse(**payload)


@router.post("/advance", response_model=LearningProgressResponse)
async def post_learning_advance(request: AdvanceRequest) -> LearningProgressResponse:
    """两关都过则翻页、确保下一天课文存在，并返回新课。

    未达标返回 409，**不修改** ``current_day``。
    """
    try:
        payload = advance_if_ready(allow_quiz_only=request.allow_quiz_only)
    except GateNotPassed as exc:
        logger.info("翻页被门槛拦住：Day %s missing=%s", exc.current_day, exc.missing)
        raise HTTPException(
            status_code=409,
            detail={
                "message": str(exc),
                "missing": exc.missing,
                "current_day": exc.current_day,
            },
        ) from exc
    except ProgressError as exc:
        raise _http_error(exc, status_code=400) from exc
    return LearningProgressResponse(**payload)
