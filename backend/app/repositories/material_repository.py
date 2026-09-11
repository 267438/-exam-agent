"""
资料仓储层（骨架）
"""

from sqlalchemy.orm import Session


class MaterialRepository:
    """资料数据访问。"""

    def __init__(self, db: Session | None = None):
        self.db = db

    def get_by_user_id(self, user_id: str) -> list[dict]:
        """获取用户的资料列表（待实现）。"""
        return []

    def save(self, user_id: str, material_data: dict) -> None:
        """保存资料（待实现）。"""
        pass
