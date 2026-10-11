"""
学习计划服务：调用 LLM 生成学习计划并持久化
"""

import json
import logging

from sqlalchemy.orm import Session

from app.repositories.study_plan_repository import StudyPlanRepository
from app.services.llm_plan_helper import call_llm_for_plan_review
from app.services.profile_service import profile_service

logger = logging.getLogger(__name__)


class PlanService:
    """学习计划管理服务。"""

    def generate_plan(
        self,
        db: Session,
        user_id: str,
        user_request: str,
        exam_goal: dict | None = None,
        recent_performance: dict | None = None,
        wrong_questions: list[dict] | None = None,
        current_date: str = "",
    ) -> dict:
        """
        调用 LLM 生成学习计划，同时将画像更新和计划保存到 DB。

        Args:
            db: 数据库会话
            user_request: 用户自然语言请求
            exam_goal: 备考目标
            recent_performance: 近期表现
            wrong_questions: 错题列表
            current_date: 当前日期
            user_id: 用户标识

        Returns:
            LLM 返回的完整 JSON 字典（含 profile_update / study_plan / wrong_question_review 等）
        """
        # 从 DB 获取当前画像
        user_profile = profile_service.get_profile_dict(db, user_id)
        if db is not None:
            db.close()

        # 调用 LLM
        llm_result = call_llm_for_plan_review(
            user_profile=user_profile,
            exam_goal=exam_goal or {},
            recent_performance=recent_performance or {},
            wrong_questions=wrong_questions or [],
            user_request=user_request,
            current_date=current_date,
        )

        if "error" in llm_result:
            logger.error("LLM 调用失败: %s", llm_result["error"])
            return llm_result

        # 保存画像更新
        profile_update = llm_result.get("profile_update", {})
        if profile_update:
            profile_service.save_profile(db, user_id, profile_update)

        # 保存学习计划
        study_plan = llm_result.get("study_plan", {})
        if study_plan:
            plan_repo = StudyPlanRepository(db)
            plan_repo.save(user_id, {
                "plan_goal": study_plan.get("plan_goal", ""),
                "today": study_plan.get("today", {}),
                "seven_day_plan": study_plan.get("seven_day_plan", []),
                "module_allocation": study_plan.get("module_allocation", []),
                "checkpoints": study_plan.get("checkpoints", []),
                "assumptions": llm_result.get("assumptions", []),
                "daily_execution": llm_result.get("daily_execution", {}),
                "follow_up_question": llm_result.get("follow_up_question", ""),
                "raw_llm_output": json.dumps(llm_result, ensure_ascii=False),
            })

        return llm_result

    def get_plans(self, db: Session, user_id: str) -> list:
        """
        获取用户的学习计划列表。

        Args:
            db: 数据库会话
            user_id: 用户标识

        Returns:
            StudyPlan 记录列表
        """
        repo = StudyPlanRepository(db)
        return repo.get_by_user_id(user_id)

    def get_latest_plan(self, db: Session, user_id: str):
        """
        获取用户最新的学习计划。

        Args:
            db: 数据库会话
            user_id: 用户标识

        Returns:
            最新的 StudyPlan 记录
        """
        repo = StudyPlanRepository(db)
        return repo.get_latest(user_id)


plan_service = PlanService()
