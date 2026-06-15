"""
学习计划仓储层（骨架）
"""

from sqlalchemy.orm import Session


class StudyPlanRepository:
    """学习计划数据访问。"""

    def __init__(self, db: Session | None = None):
        self.db = db

    def get_by_user_id(self, user_id: str) -> list[dict]:
        """获取用户的学习计划（待实现）。"""
        return []

    def save(self, user_id: str, plan_data: dict) -> None:
        """保存学习计划（待实现）。"""
        pass
