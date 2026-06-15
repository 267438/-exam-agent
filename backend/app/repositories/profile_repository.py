"""
用户档案仓储层（骨架）
"""

from sqlalchemy.orm import Session


class ProfileRepository:
    """用户档案数据访问。"""

    def __init__(self, db: Session | None = None):
        self.db = db

    def get_by_user_id(self, user_id: str) -> dict | None:
        """根据用户ID获取档案（待实现）。"""
        return None

    def save(self, user_id: str, profile_data: dict) -> None:
        """保存用户档案（待实现）。"""
        pass
