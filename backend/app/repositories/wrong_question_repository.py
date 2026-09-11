"""错题记录仓储层：真实读写 SQLite。"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.learning import WrongQuestionModel


class WrongQuestionRepository:
    """错题记录数据访问。"""

    def __init__(self, db: Session | None = None):
        self.db = db

    def get_by_user_id(self, user_id: str, limit: int | None = None) -> list[WrongQuestionModel]:
        """按用户取错题，**最新的在前**。"""
        if self.db is None:
            return []
        stmt = (
            select(WrongQuestionModel)
            .where(WrongQuestionModel.user_id == user_id)
            .order_by(WrongQuestionModel.id.desc())
        )
        if limit is not None:
            stmt = stmt.limit(limit)
        return list(self.db.scalars(stmt))

    def save(self, user_id: str, question_data: dict) -> WrongQuestionModel:
        """新增一条错题记录。"""
        if self.db is None:
            raise RuntimeError("WrongQuestionRepository 需要传入 db 会话")

        row = WrongQuestionModel(
            user_id=user_id,
            question=question_data.get("question", ""),
            user_answer=question_data.get("user_answer", ""),
            correct_answer=question_data.get("correct_answer", ""),
            module=question_data.get("module", "通用"),
            error_type=question_data.get("error_type", "未分类"),
            analysis=question_data.get("analysis", ""),
        )
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row
