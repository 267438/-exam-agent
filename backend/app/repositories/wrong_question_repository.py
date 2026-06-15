"""
错题记录仓储层（骨架）
"""

from sqlalchemy.orm import Session


class WrongQuestionRepository:
    """错题记录数据访问。"""

    def __init__(self, db: Session | None = None):
        self.db = db

    def get_by_user_id(self, user_id: str) -> list[dict]:
        """获取用户的错题记录（待实现）。"""
        return []

    def save(self, user_id: str, question_data: dict) -> None:
        """保存错题记录（待实现）。"""
        pass
