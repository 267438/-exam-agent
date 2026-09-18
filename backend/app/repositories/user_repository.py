"""
用户仓储层：封装 users 表的数据访问（CHG-010）

分层约定：Agent / API 不直接操作数据库，一律经 service / repository。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from app.models.user import User


class UserRepository:
    """用户数据访问。"""

    def __init__(self, db: Session):
        """初始化仓储，注入数据库会话。"""
        self.db = db

    def get_by_id(self, user_id: str) -> User | None:
        """按主键（= 用户名）获取用户。"""
        if not user_id:
            return None
        return self.db.query(User).filter(User.id == user_id).first()

    def exists(self, user_id: str) -> bool:
        """判断用户名是否已存在。"""
        return self.get_by_id(user_id) is not None

    def create(
        self,
        user_id: str,
        password_hash: str,
        display_name: str = "",
    ) -> User:
        """创建用户。"""
        user = User(
            id=user_id,
            password_hash=password_hash,
            display_name=display_name or user_id,
        )
        self.db.add(user)
        self.db.commit()
        self.db.refresh(user)
        return user

    def list_all(self) -> list[User]:
        """全部账号，按创建时间。"""
        return self.db.query(User).order_by(User.created_at.asc()).all()

    def save(self, user: User) -> User:
        """提交对用户行的修改。"""
        self.db.add(user)
        self.db.commit()
        self.db.refresh(user)
        return user

    def touch_login(self, user: User, when: datetime | None = None) -> None:
        """更新最后登录时间。"""
        user.last_login_at = when or datetime.now()
        self.db.commit()

    def mark_seeded(self, user: User, when: datetime | None = None) -> None:
        """标记已完成学习基线播种（幂等依据）。"""
        user.seeded_at = when or datetime.now()
        self.db.commit()

    def update_password_hash(self, user: User, password_hash: str) -> None:
        """更新口令哈希（用于迭代数升级）。"""
        user.password_hash = password_hash
        self.db.commit()

    def set_active(self, user: User, active: bool) -> None:
        """启用 / 停用账号。"""
        user.is_active = active
        self.db.commit()
