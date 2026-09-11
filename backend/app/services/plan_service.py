"""学习计划服务：接真实 LLM 生成计划并落库。

分层约束（不许破）：**Agent 只返回文本，保存动作留在本层**。
请求里缺的字段用持久化档案补齐；两边都没有时，交给 Prompt 里的规则去「只问一个最关键的问题」。
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.agents.runtime import run_chat_agent
from app.repositories.study_plan_repository import StudyPlanRepository
from app.schemas.plan_schema import PlanGenerateRequest
from app.services.profile_service import profile_service


def _effective_fields(request: PlanGenerateRequest, profile) -> dict:
    """请求优先，档案兜底。"""
    return {
        "target_exam": request.target_exam or (profile.target_exam if profile else ""),
        "current_stage": request.current_stage or (profile.current_stage if profile else ""),
        "daily_study_hours": request.daily_study_hours
        or (profile.daily_study_hours if profile else 0),
        "weak_modules": request.weak_modules or (profile.weak_modules if profile else []),
    }


def _build_user_input(request: PlanGenerateRequest, fields: dict) -> str:
    """把结构化字段拼成人话，交给 PlanningAgent。"""
    lines = ["请为我制定一份可执行的学习计划。"]
    if request.user_request.strip():
        lines.append(f"我的诉求：{request.user_request.strip()}")
    lines.append(
        "已知信息："
        f"目标考试={fields['target_exam'] or '未提供'}；"
        f"当前阶段={fields['current_stage'] or '未提供'}；"
        f"每日可学习={fields['daily_study_hours'] or '未提供'} 小时；"
        f"薄弱模块={'、'.join(fields['weak_modules']) or '未提供'}。"
    )
    lines.append("信息不全时按模板规则只问最关键的一个问题，不要一次问多个。")
    return "\n".join(lines)


class PlanService:
    """学习计划管理服务。"""

    def generate_plan(self, db: Session, user_id: str, request: PlanGenerateRequest) -> dict:
        """生成计划 → 落库 → 返回。"""
        profile = profile_service.get_profile(db, user_id)
        fields = _effective_fields(request, profile)

        plan_text = run_chat_agent(
            "学习计划",
            _build_user_input(request, fields),
            {
                "stage": fields["current_stage"] or None,
                "profile": profile.model_dump() if profile else None,
                "enable_learning_tools": False,
            },
        )

        row = StudyPlanRepository(db).save(
            user_id,
            {
                "plan_text": plan_text,
                "target_exam": fields["target_exam"],
                "current_stage": fields["current_stage"],
                "daily_study_hours": fields["daily_study_hours"],
                "weak_modules": fields["weak_modules"],
            },
        )
        return {
            "plan_id": row.id,
            "plan_text": plan_text,
            "profile_used": profile is not None,
        }

    def get_recent_plans(self, db: Session, user_id: str = "default", limit: int = 3) -> list[dict]:
        """最近 N 条计划（供聊天注入）。"""
        return [row.to_dict() for row in StudyPlanRepository(db).get_by_user_id(user_id, limit=limit)]


plan_service = PlanService()
