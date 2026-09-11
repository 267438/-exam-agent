"""自定义课程 API：生成课表、读当前课、交小测 / 练习、达标翻页、课程列表与切换。

与 ``/api/learning``（固定 8 天「修本仓库 Agent」课）**互不影响**：
本层只做 HTTP 适配，状态机在 ``custom_curriculum_service``，Agent 不碰数据库。
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.custom_learning_schema import (
    CustomAdvanceRequest,
    CustomCurriculumListResponse,
    CustomCurriculumSummary,
    CustomGenerateRequest,
    CustomPracticeRequest,
    CustomProgressResponse,
    CustomQuizRequest,
)
from app.services.custom_curriculum_service import (
    CurriculumNotFound,
    GateNotPassed,
    ProgressError,
    activate,
    advance_if_ready,
    generate,
    get_current,
    list_curricula,
    submit_practice,
    submit_quiz,
)
from app.services.llm_service import LLMError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/custom-learning", tags=["custom-learning"])


def _llm_http_error(exc: LLMError, where: str) -> HTTPException:
    """模型侧可预期失败 → 对应状态码 + 公开文案（不泄露 SDK 内部信息）。"""
    logger.error("%s 失败（%s）：%s", where, exc.status_code, exc.detail or exc.public_message)
    return HTTPException(status_code=exc.status_code, detail=exc.public_message)


@router.post("/generate", response_model=CustomProgressResponse)
async def post_generate(
    request: CustomGenerateRequest,
    db: Session = Depends(get_db),
) -> CustomProgressResponse:
    """按科目生成一份按天课程，落库并顺带写好 Day 1 课文。"""
    try:
        payload = generate(db, request)
    except LLMError as exc:
        raise _llm_http_error(exc, "生成自定义课程") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("生成自定义课程失败")
        raise HTTPException(status_code=500, detail="生成课程失败，请查看后端日志。") from exc
    return CustomProgressResponse(**payload)


@router.get("/current", response_model=CustomProgressResponse)
async def get_custom_current(
    user_id: str = Query(default="default", description="用户标识"),
    db: Session = Depends(get_db),
) -> CustomProgressResponse:
    """读当前自定义课程与当天课文（缺正文则懒生成）。"""
    try:
        payload = get_current(db, user_id)
    except CurriculumNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except LLMError as exc:
        raise _llm_http_error(exc, "生成当天课文") from exc
    return CustomProgressResponse(**payload)


@router.get("/list", response_model=CustomCurriculumListResponse)
async def get_custom_list(
    user_id: str = Query(default="default", description="用户标识"),
    db: Session = Depends(get_db),
) -> CustomCurriculumListResponse:
    """列出该用户的全部自定义课程（最新的在前）。"""
    items = [CustomCurriculumSummary(**row) for row in list_curricula(db, user_id)]
    return CustomCurriculumListResponse(items=items, total=len(items))


@router.post("/{curriculum_id}/activate", response_model=CustomCurriculumSummary)
async def post_activate(
    curriculum_id: int,
    user_id: str = Query(default="default", description="用户标识"),
    db: Session = Depends(get_db),
) -> CustomCurriculumSummary:
    """把指定课程切为当前激活课程（该用户其它课程自动取消激活）。"""
    try:
        summary = activate(db, user_id, curriculum_id)
    except CurriculumNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return CustomCurriculumSummary(**summary)


@router.post("/quiz", response_model=CustomProgressResponse)
async def post_quiz(
    request: CustomQuizRequest,
    db: Session = Depends(get_db),
) -> CustomProgressResponse:
    """提交当天小测（至少 3 题）。"""
    try:
        payload = submit_quiz(db, request.user_id, request.answers)
    except CurriculumNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ProgressError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return CustomProgressResponse(**payload)


@router.post("/practice", response_model=CustomProgressResponse)
async def post_practice(
    request: CustomPracticeRequest,
    db: Session = Depends(get_db),
) -> CustomProgressResponse:
    """提交当天练习文本（自定义课不跑仓库命令，提交即过关）。"""
    try:
        payload = submit_practice(db, request.user_id, request.content)
    except CurriculumNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ProgressError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return CustomProgressResponse(**payload)


@router.post("/advance", response_model=CustomProgressResponse)
async def post_advance(
    request: CustomAdvanceRequest,
    db: Session = Depends(get_db),
) -> CustomProgressResponse:
    """两关都过则翻页并返回下一天课文。

    未达标返回 **409**，附 ``missing`` 与 ``current_day``，且**不改** ``current_day``。
    """
    try:
        payload = advance_if_ready(db, request.user_id)
    except CurriculumNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except GateNotPassed as exc:
        logger.info("自定义课翻页被门槛拦住：Day %s missing=%s", exc.current_day, exc.missing)
        raise HTTPException(
            status_code=409,
            detail={
                "message": str(exc),
                "missing": exc.missing,
                "current_day": exc.current_day,
            },
        ) from exc
    except ProgressError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LLMError as exc:
        raise _llm_http_error(exc, "生成下一天课文") from exc
    return CustomProgressResponse(**payload)
