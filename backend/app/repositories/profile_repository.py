"""用户档案仓储层：真实读写 SQLite。"""

from __future__ import annotations

import json

from sqlalchemy.orm import Session

from app.models.learning import UserProfileModel

# 可由调用方覆盖的标量字段（结构性字段 user_id / weak_modules_json 单独处理）
_SCALAR_FIELDS = (
    "name",
    "target_exam",
    "target_region",
    "current_stage",
    "daily_study_hours",
    "exam_countdown_days",
)


class ProfileRepository:
    """用户档案数据访问。"""

    def __init__(self, db: Session | None = None):
        self.db = db

    def get_by_user_id(self, user_id: str) -> UserProfileModel | None:
        """根据用户 ID 获取档案；不存在返回 ``None``。"""
        if self.db is None:
            return None
        return self.db.get(UserProfileModel, user_id)

    def save(self, user_id: str, profile_data: dict) -> UserProfileModel:
        """按 ``user_id`` 幂等写入档案（存在则更新，不存在则插入）。"""
        if self.db is None:
            raise RuntimeError("ProfileRepository 需要传入 db 会话")

        row = self.get_by_user_id(user_id)
        if row is None:
            row = UserProfileModel(user_id=user_id)
            self.db.add(row)

        for field in _SCALAR_FIELDS:
            if field in profile_data and profile_data[field] is not None:
                setattr(row, field, profile_data[field])

        if "weak_modules" in profile_data:
            weak = profile_data["weak_modules"] or []
            row.weak_modules_json = json.dumps([str(i) for i in weak], ensure_ascii=False)

        self.db.commit()
        self.db.refresh(row)
        return row
