"""
用户 Token 额度：月切、门控、记账（CHG-033）。

assert / record 都自己开短会话，不借用请求 Session——
SSE 生成器与 FastAPI BackgroundTasks 里不能跨线程使用请求会话。
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session
from sqlalchemy import update

from app.core.database import SessionLocal
from app.core.usage_context import QuotaExceededError, UsageAccountingError, get_usage_scope
from app.models.llm_usage_event import LlmUsageEvent
from app.models.user import User

logger = logging.getLogger(__name__)

SHANGHAI = ZoneInfo("Asia/Shanghai")
DEFAULT_MONTHLY_TOKEN_QUOTA = 1_000_000


def current_usage_month(now: datetime | None = None) -> str:
    """返回 Asia/Shanghai 的 YYYY-MM。"""
    stamp = now or datetime.now(SHANGHAI)
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(SHANGHAI).strftime("%Y-%m")


def next_usage_month(month: str) -> str:
    """``YYYY-MM`` 的下一个自然月。"""
    year_s, month_s = month.split("-")
    year, mon = int(year_s), int(month_s)
    if mon == 12:
        return f"{year + 1}-01"
    return f"{year}-{mon + 1:02d}"


def is_unlimited(user: User) -> bool:
    """管理员或不限量额度。"""
    return bool(user.is_platform_admin) or user.monthly_token_quota is None


class UsageService:
    """额度门控与流水记账。"""

    def rollover_if_needed(self, user: User, month: str | None = None) -> None:
        """跨月则清零本月计数。调用方负责 commit。"""
        current = month or current_usage_month()
        if user.token_usage_month != current:
            user.token_used_month = 0
            user.token_usage_month = current

    @staticmethod
    def _locked_user(db: Session, user_id: str) -> User | None:
        # UPDATE also serializes SQLite compatibility fixtures. Reload stale identities.
        db.execute(update(User).where(User.id == user_id).values(id=User.id))
        return db.query(User).filter(User.id == user_id).populate_existing().one_or_none()

    def snapshot(self, db: Session, user: User) -> dict:
        """给 /me 与管理端用的额度视图；会落盘月切。"""
        user_id = user.id
        user = self._locked_user(db, user_id)
        if user is None:
            db.rollback()
            raise UsageAccountingError()
        self.rollover_if_needed(user)
        db.commit()
        unlimited = is_unlimited(user)
        used = int(user.token_used_month or 0)
        quota = user.monthly_token_quota
        month = user.token_usage_month or current_usage_month()
        remaining = None if unlimited else max(0, int(quota or 0) - used)
        return {
            "monthly_token_quota": None if unlimited else quota,
            "token_used_month": used,
            "token_remaining": remaining,
            "usage_month": month,
        }

    def assert_quota(self, user_id: str) -> None:
        """已用尽则抛 QuotaExceededError。管理员不拦截。"""
        db = SessionLocal()
        try:
            user = self._locked_user(db, user_id)
            if user is None:
                raise UsageAccountingError()
            self.rollover_if_needed(user)
            db.commit()
            if is_unlimited(user):
                return
            quota = int(user.monthly_token_quota or 0)
            used = int(user.token_used_month or 0)
            if used >= quota:
                month = user.token_usage_month or current_usage_month()
                raise QuotaExceededError(used=used, quota=quota, next_month=next_usage_month(month))
        finally:
            db.close()

    def assert_current_quota(self) -> None:
        """有 usage_scope 才检查；供生成状态机在翻 generating 之前调用。"""
        scope = get_usage_scope()
        if scope is None:
            return
        self.assert_quota(scope.user_id)

    def record(
        self,
        user_id: str,
        purpose: str,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        total_tokens: int,
        call_id: str | None = None,
    ) -> None:
        """累加本月已用并写流水。管理员也记账，只是不门控。"""
        if total_tokens <= 0:
            return
        db = SessionLocal()
        try:
            user = self._locked_user(db, user_id)
            if user is None:
                raise UsageAccountingError()
            if call_id is not None and db.query(LlmUsageEvent.id).filter(LlmUsageEvent.call_id == call_id).first():
                db.rollback()
                return
            self.rollover_if_needed(user)
            user.token_used_month = int(user.token_used_month or 0) + int(total_tokens)
            db.add(
                LlmUsageEvent(
                    user_id=user_id,
                    call_id=call_id,
                    model=model or "",
                    purpose=purpose or "",
                    prompt_tokens=int(prompt_tokens or 0),
                    completion_tokens=int(completion_tokens or 0),
                    total_tokens=int(total_tokens),
                )
            )
            db.commit()
        except Exception:  # noqa: BLE001
            db.rollback()
            raise UsageAccountingError() from None
        finally:
            db.close()

    def list_events(self, db: Session, user_id: str, limit: int = 50) -> list[LlmUsageEvent]:
        """某用户最近用量流水（新的在前）。"""
        return (
            db.query(LlmUsageEvent)
            .filter(LlmUsageEvent.user_id == user_id)
            .order_by(LlmUsageEvent.id.desc())
            .limit(limit)
            .all()
        )


usage_service = UsageService()
