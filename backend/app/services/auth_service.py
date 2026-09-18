"""
认证服务：注册 / 登录 / 口令升级（CHG-010）

职责边界：不直接操作数据库，一律经 repository。
"""

from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.services.security import (
    hash_password,
    issue_token,
    needs_rehash,
    verify_password,
)

logger = logging.getLogger(__name__)

# 统一的失败文案：不区分「用户不存在」与「密码错误」，避免用户名枚举。
INVALID_CREDENTIALS = "用户名或密码错误"


class AuthError(Exception):
    """认证领域异常。

    Attributes:
        code: 机器可读错误码，供 API 层映射 HTTP 状态码。
        message: 面向用户的中文说明。
    """

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class AuthService:
    """认证服务。"""

    def register(
        self,
        db: Session,
        username: str,
        password: str,
        display_name: str = "",
    ) -> tuple[User, str]:
        """
        注册新用户。

        Returns:
            (用户, 令牌)

        Raises:
            AuthError: code=registration_closed / username_taken
        """
        if not settings.registration_open:
            raise AuthError("registration_closed", "本站已关闭自助注册，请联系管理员开通账号")

        repo = UserRepository(db)
        if repo.exists(username):
            raise AuthError("username_taken", "该用户名已被占用")

        user = repo.create(
            user_id=username,
            password_hash=hash_password(password),
            display_name=display_name,
        )
        token = issue_token(user.id)
        logger.info("新用户注册：%s", user.id)
        return user, token

    def create_by_admin(
        self,
        db: Session,
        username: str,
        password: str,
        display_name: str = "",
        monthly_token_quota: int | None = None,
    ) -> User:
        """管理员代开账号，不受 REGISTRATION_OPEN 限制，不能设为管理员。"""
        repo = UserRepository(db)
        if repo.exists(username):
            raise AuthError("username_taken", "该用户名已被占用")
        user = repo.create(
            user_id=username,
            password_hash=hash_password(password),
            display_name=display_name,
        )
        if monthly_token_quota is not None:
            user.monthly_token_quota = monthly_token_quota
            repo.save(user)
        logger.info("管理员开通账号：%s", user.id)
        return user

    def login(
        self,
        db: Session,
        username: str,
        password: str,
    ) -> tuple[User, str]:
        """
        登录。

        Returns:
            (用户, 令牌)

        Raises:
            AuthError: code=invalid_credentials / account_disabled
        """
        repo = UserRepository(db)
        user = repo.get_by_id(username)
        if not user or not verify_password(password, user.password_hash):
            # 不区分「用户不存在」与「密码错误」
            raise AuthError("invalid_credentials", INVALID_CREDENTIALS)
        if not user.is_active:
            raise AuthError("account_disabled", "账号已停用")

        # 迭代数升级：登录成功且哈希偏低时原地重算
        if needs_rehash(user.password_hash):
            try:
                repo.update_password_hash(user, hash_password(password))
            except Exception as e:  # noqa: BLE001
                # 升级失败不应影响登录本身
                logger.warning("口令哈希升级失败（登录仍成功）：%s", e)

        repo.touch_login(user)
        token = issue_token(user.id)
        return user, token

    @staticmethod
    def token_ttl_seconds() -> int:
        """令牌有效期秒数（供响应体告知前端）。"""
        return settings.auth_token_ttl_hours * 3600


# 全局服务单例
auth_service = AuthService()
