"""用户档案服务：入参/出参统一使用 ``UserProfile`` schema。

Agent 不直接碰数据库 —— 读档、存档都在这一层完成。
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.repositories.profile_repository import ProfileRepository
from app.schemas.profile_schema import UserProfile


def _row_to_schema(row) -> UserProfile:
    """ORM 行 → schema。"""
    return UserProfile(
        name=row.name,
        target_exam=row.target_exam,
        target_region=row.target_region,
        current_stage=row.current_stage,
        daily_study_hours=row.daily_study_hours,
        weak_modules=row.weak_modules,
        exam_countdown_days=row.exam_countdown_days,
    )


class ProfileService:
    """用户档案管理服务。"""

    def get_profile(self, db: Session, user_id: str = "default") -> UserProfile | None:
        """读取档案；不存在返回 ``None``（不要编一份默认档案）。"""
        row = ProfileRepository(db).get_by_user_id(user_id)
        return _row_to_schema(row) if row is not None else None

    def get_profile_dict(self, db: Session, user_id: str = "default") -> dict | None:
        """给 Prompt 注入用的字典形态；不存在返回 ``None``。"""
        row = ProfileRepository(db).get_by_user_id(user_id)
        return row.to_dict() if row is not None else None

    def save_profile(self, db: Session, user_id: str, profile: UserProfile) -> UserProfile:
        """保存（或更新）档案并回读，保证返回值就是库里的真实状态。"""
        row = ProfileRepository(db).save(user_id, profile.model_dump())
        return _row_to_schema(row)


profile_service = ProfileService()
