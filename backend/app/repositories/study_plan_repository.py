"""
学习计划仓储层：封装学习计划数据的数据库操作
"""

from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.models.study_plan import StudyPlan


class StudyPlanRepository:
    """学习计划数据访问。"""

    def __init__(self, db: Session):
        """初始化仓储，注入数据库会话。"""
        self.db = db

    def get_by_user_id(self, user_id: str, limit: int = 10) -> list[StudyPlan]:
        """
        获取用户的学习计划列表（按创建时间倒序）。

        Args:
            user_id: 用户标识
            limit: 最多返回数量

        Returns:
            StudyPlan 列表
        """
        return (
            self.db.query(StudyPlan)
            .filter(StudyPlan.user_id == user_id)
            .order_by(desc(StudyPlan.created_at))
            .limit(limit)
            .all()
        )

    def get_latest(self, user_id: str) -> StudyPlan | None:
        """
        获取用户最新一份学习计划。

        Args:
            user_id: 用户标识

        Returns:
            最新的 StudyPlan 记录，不存在则返回 None
        """
        return (
            self.db.query(StudyPlan)
            .filter(StudyPlan.user_id == user_id)
            .order_by(desc(StudyPlan.created_at))
            .first()
        )

    def get_by_id(self, plan_id: int) -> StudyPlan | None:
        """
        根据 ID 获取单条学习计划。

        Args:
            plan_id: 计划 ID

        Returns:
            StudyPlan 记录，不存在则返回 None
        """
        return self.db.query(StudyPlan).filter(StudyPlan.id == plan_id).first()

    def save(self, user_id: str, plan_data: dict) -> StudyPlan:
        """
        保存学习计划（每次都新建一条记录，保留历史版本）。

        Args:
            user_id: 用户标识
            plan_data: 计划数据字典

        Returns:
            保存后的 StudyPlan 记录
        """
        record = StudyPlan(user_id=user_id, **plan_data)
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)
        return record
