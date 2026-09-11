"""
用户画像仓储层：封装用户画像数据的数据库操作
"""

from sqlalchemy.orm import Session

from app.models.user_profile import UserProfile


class ProfileRepository:
    """用户画像数据访问。"""

    def __init__(self, db: Session):
        """初始化仓储，注入数据库会话。"""
        self.db = db

    def get_by_user_id(self, user_id: str) -> UserProfile | None:
        """
        根据用户 ID 获取画像记录。

        Args:
            user_id: 用户标识

        Returns:
            UserProfile 记录，不存在则返回 None
        """
        return (
            self.db.query(UserProfile)
            .filter(UserProfile.user_id == user_id)
            .first()
        )

    def save(self, user_id: str, profile_data: dict) -> UserProfile:
        """
        保存或更新用户画像（upsert 语义）。
        若用户已有画像则更新字段，否则新建。

        Args:
            user_id: 用户标识
            profile_data: 要保存的画像字段字典（仅写入非 None 字段）

        Returns:
            保存后的 UserProfile 记录
        """
        record = self.get_by_user_id(user_id)

        if record is None:
            # 新建画像
            record = UserProfile(user_id=user_id, **profile_data)
            self.db.add(record)
        else:
            # 更新已有画像（只覆盖非 None 字段）
            for key, value in profile_data.items():
                if value is not None and hasattr(record, key):
                    setattr(record, key, value)

        self.db.commit()
        self.db.refresh(record)
        return record
