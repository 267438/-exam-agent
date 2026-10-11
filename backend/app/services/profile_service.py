"""
用户画像服务：管理用户备考画像的获取、更新和持久化
"""

import logging

from sqlalchemy.orm import Session

from app.repositories.profile_repository import ProfileRepository
from app.models.user_profile import UserProfile
from app.services.string_field_validation import validate_string_fields

logger = logging.getLogger(__name__)


def _profile_to_dict(record: UserProfile) -> dict:
    """
    将 UserProfile ORM 对象转为字典，用于传给 LLM 作为 user_profile 输入。

    Args:
        record: UserProfile ORM 记录

    Returns:
        画像字段字典
    """
    return {
        "target_exam": record.target_exam or "",
        "target_region": record.target_region or "",
        "exam_date": record.exam_date,
        "days_to_exam": record.days_to_exam,
        "daily_available_minutes": record.daily_available_minutes,
        "current_stage": record.current_stage or "未知",
        "strengths": record.strengths or [],
        "weaknesses": record.weaknesses or [],
        "high_frequency_error_reasons": record.high_frequency_error_reasons or [],
        "study_rhythm": record.study_rhythm or "未知",
        "risk_flags": record.risk_flags or [],
    }


class ProfileService:
    """用户画像管理服务。"""

    def get_profile(self, db: Session, user_id: str) -> UserProfile | None:
        """
        获取用户画像记录。

        Args:
            db: 数据库会话
            user_id: 用户标识

        Returns:
            UserProfile 记录，不存在返回 None
        """
        repo = ProfileRepository(db)
        return repo.get_by_user_id(user_id)

    def get_profile_dict(self, db: Session, user_id: str) -> dict:
        """
        获取用户画像字典（便于传给 LLM）。

        Args:
            db: 数据库会话
            user_id: 用户标识

        Returns:
            画像字典，不存在时返回空字典
        """
        record = self.get_profile(db, user_id)
        if record is None:
            return {}
        return _profile_to_dict(record)

    def save_profile(self, db: Session, user_id: str, profile_update: dict) -> UserProfile:
        """
        保存/更新用户画像（由 LLM 返回的 profile_update 数据驱动）。

        Args:
            db: 数据库会话
            user_id: 用户标识
            profile_update: LLM 返回的 profile_update 字典

        Returns:
            保存后的 UserProfile 记录
        """
        string_limits = {"target_exam": 50, "target_region": 100, "current_stage": 20,
                         "study_rhythm": 200, "exam_date": 10}
        validate_string_fields(profile_update, string_limits, nullable=set(string_limits))
        # 过滤出 DB 模型中存在的字段，排除 None 值
        allowed_fields = {
            "target_exam", "target_region", "exam_date", "days_to_exam",
            "daily_available_minutes", "current_stage", "strengths", "weaknesses",
            "high_frequency_error_reasons", "study_rhythm", "risk_flags",
        }
        filtered = {
            k: v for k, v in profile_update.items()
            if k in allowed_fields and v is not None
        }

        repo = ProfileRepository(db)
        return repo.save(user_id, filtered)


profile_service = ProfileService()
