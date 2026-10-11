"""
学习计划 API：提供学习计划生成和查询接口
"""

import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.usage_context import QuotaExceededError, UsageAccountingError, usage_scope
from app.models.user import User
from app.schemas.plan_schema import (
    PlanGenerateRequest,
    PlanGenerateResponse,
    StudyPlanResponse,
    StudyPlanListResponse,
)
from app.services.plan_service import plan_service
from app.services.string_field_validation import StringFieldValidationError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/plan", tags=["plan"])


@router.post("/generate", response_model=PlanGenerateResponse)
async def generate_plan(
    request: PlanGenerateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PlanGenerateResponse:
    """
    生成学习计划：接收用户请求和上下文数据，调用 LLM 生成完整计划，
    同时更新用户画像并持久化计划记录。

    计划的归属由**已认证会话**决定（`user.id`），请求体不接受 user_id。
    """
    try:
        # 将 wrong_questions 转为字典列表
        wrong_questions = [wq.model_dump() for wq in request.wrong_questions]

        with usage_scope(user.id, "plan"):
            llm_result = plan_service.generate_plan(
                db=db,
                user_id=user.id,
                user_request=request.user_request,
                exam_goal=request.exam_goal,
                recent_performance=request.recent_performance,
                wrong_questions=wrong_questions,
                current_date=request.current_date,
            )

        if "error" in llm_result:
            raise HTTPException(status_code=502, detail=llm_result["error"])

        return PlanGenerateResponse(
            profile_update=llm_result.get("profile_update", {}),
            assumptions=llm_result.get("assumptions", []),
            study_plan=llm_result.get("study_plan", {}),
            wrong_question_review=llm_result.get("wrong_question_review", {}),
            daily_execution=llm_result.get("daily_execution", {}),
            memory_updates=llm_result.get("memory_updates", {}),
            follow_up_question=llm_result.get("follow_up_question", ""),
        )

    except HTTPException:
        raise
    except QuotaExceededError as e:
        raise HTTPException(status_code=429, detail=str(e)) from e
    except UsageAccountingError as e:
        raise HTTPException(status_code=503, detail=str(e)) from None
    except StringFieldValidationError as e:
        raise HTTPException(status_code=502, detail="生成内容校验失败：" + str(e)) from e
    except SQLAlchemyError:
        db.rollback()
        logger.error("学习计划数据库写入失败")
        raise HTTPException(status_code=503, detail="数据库暂时不可用，请稍后重试") from None
    except Exception as e:
        logger.exception("生成学习计划失败: %s", e)
        raise HTTPException(status_code=500, detail="生成计划失败，请稍后重试")


@router.get("/list", response_model=StudyPlanListResponse)
async def list_plans(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StudyPlanListResponse:
    """
    获取**当前用户**的学习计划列表。

    ★ 已移除 `?user_id=` 查询参数（CHG-010 / 方案 L4）：
    该参数允许任意调用方指定他人 user_id 读取数据，属水平越权。
    用户身份只能来自已认证会话。
    """
    plans = plan_service.get_plans(db, user.id)
    return StudyPlanListResponse(
        items=[StudyPlanResponse.model_validate(p) for p in plans],
        total=len(plans),
    )


@router.get("/latest", response_model=StudyPlanResponse | None)
async def get_latest_plan(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StudyPlanResponse | None:
    """获取**当前用户**最新的学习计划。"""
    plan = plan_service.get_latest_plan(db, user.id)
    if plan is None:
        return None
    return StudyPlanResponse.model_validate(plan)
