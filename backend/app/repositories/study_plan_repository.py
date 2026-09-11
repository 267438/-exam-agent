"""学习计划仓储层：真实读写 SQLite。"""

from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.learning import StudyPlanModel


class StudyPlanRepository:
    """学习计划数据访问。"""

    def __init__(self, db: Session | None = None):
        self.db = db

    def get_by_user_id(self, user_id: str, limit: int | None = None) -> list[StudyPlanModel]:
        """按用户取计划，**最新的在前**。"""
        if self.db is None:
            return []
        stmt = (
            select(StudyPlanModel)
            .where(StudyPlanModel.user_id == user_id)
            .order_by(StudyPlanModel.id.desc())
        )
        if limit is not None:
            stmt = stmt.limit(limit)
        return list(self.db.scalars(stmt))

    def save(self, user_id: str, plan_data: dict) -> StudyPlanModel:
        """新增一条计划记录。"""
        if self.db is None:
            raise RuntimeError("StudyPlanRepository 需要传入 db 会话")

        row = StudyPlanModel(
            user_id=user_id,
            plan_text=plan_data.get("plan_text", ""),
            target_exam=plan_data.get("target_exam", ""),
            current_stage=plan_data.get("current_stage", ""),
            daily_study_hours=float(plan_data.get("daily_study_hours") or 0),
            weak_modules_json=json.dumps(
                [str(i) for i in (plan_data.get("weak_modules") or [])], ensure_ascii=False
            ),
        )
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row
