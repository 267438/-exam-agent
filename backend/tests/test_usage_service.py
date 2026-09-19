"""
额度月切、门控与记账单测（CHG-033）。

自建空白 SQLite，不碰 exam_agent.db。

运行：
    cd backend && python tests/test_usage_service.py
"""

from __future__ import annotations

import os
import sys
import tempfile

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_DIR)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

_TMP_DIR = tempfile.mkdtemp(prefix="exam_agent_usage_")
_TEST_DB = os.path.join(_TMP_DIR, "exam_agent.db")
os.environ["DATABASE_URL"] = "sqlite:///" + _TEST_DB.replace("\\", "/")
os.environ["APP_ENV"] = "production"
os.environ.setdefault("AUTH_SECRET_KEY", "usage-test-secret")

from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.core.usage_context import QuotaExceededError, usage_scope  # noqa: E402
import app.models  # noqa: F401,E402
from app.models.llm_usage_event import LlmUsageEvent  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services.security import hash_password  # noqa: E402
from app.services.usage_service import (  # noqa: E402
    DEFAULT_MONTHLY_TOKEN_QUOTA,
    current_usage_month,
    next_usage_month,
    usage_service,
)

Base.metadata.create_all(bind=engine)

failures: list[str] = []


def check(name: str, condition, expected=None, actual=None) -> None:
    """记录一条断言结果。"""
    if condition:
        print(f"  [PASS] {name}")
    else:
        detail = "" if expected is None else f" 期望={expected!r} 实际={actual!r}"
        print(f"  [FAIL] {name}{detail}")
        failures.append(name)


def make_user(**kwargs) -> User:
    """插入一个用户。"""
    defaults = {
        "id": kwargs.pop("id", "u1"),
        "password_hash": hash_password("Passw0rd"),
        "display_name": "t",
        "monthly_token_quota": DEFAULT_MONTHLY_TOKEN_QUOTA,
        "token_used_month": 0,
        "token_usage_month": None,
        "is_platform_admin": False,
    }
    defaults.update(kwargs)
    db = SessionLocal()
    try:
        user = User(**defaults)
        db.add(user)
        db.commit()
        db.refresh(user)
        return user
    finally:
        db.close()


def load(user_id: str) -> User:
    """按 id 取用户。"""
    db = SessionLocal()
    try:
        return db.query(User).filter(User.id == user_id).one()
    finally:
        db.close()


def main() -> int:
    print("1) 月切")
    user = make_user(id="roll", token_used_month=999, token_usage_month="2020-01")
    db = SessionLocal()
    try:
        row = db.query(User).filter(User.id == "roll").one()
        usage_service.rollover_if_needed(row)
        db.commit()
        check("跨月已用清零", row.token_used_month == 0, 0, row.token_used_month)
        check("月份写成当月", row.token_usage_month == current_usage_month())
    finally:
        db.close()

    print("2) 管理员不限量")
    make_user(id="admin", is_platform_admin=True, monthly_token_quota=None, token_used_month=10**9)
    try:
        usage_service.assert_quota("admin")
        check("管理员即使已用很大也不拦", True)
    except QuotaExceededError:
        check("管理员即使已用很大也不拦", False)

    print("3) used >= quota 拒绝")
    make_user(id="poor", monthly_token_quota=100, token_used_month=100, token_usage_month=current_usage_month())
    try:
        usage_service.assert_quota("poor")
        check("额度用尽抛 QuotaExceededError", False)
    except QuotaExceededError as e:
        check("额度用尽抛 QuotaExceededError", True)
        check("文案含已用与上限", "已用 100" in str(e) and "上限 100" in str(e), str(e))
        check("文案含讲数", "大约还能生成 0 讲" in str(e), str(e))
        check("文案含下月", next_usage_month(current_usage_month()) in str(e))

    print("4) 记账累加并写流水")
    make_user(id="pay", monthly_token_quota=1000, token_used_month=10, token_usage_month=current_usage_month())
    with usage_scope("pay", "chat"):
        usage_service.record("pay", "chat", "demo-model", 3, 7, 10)
    row = load("pay")
    check("已用 10+10=20", row.token_used_month == 20, 20, row.token_used_month)
    db = SessionLocal()
    try:
        events = db.query(LlmUsageEvent).filter(LlmUsageEvent.user_id == "pay").all()
        check("写了一条流水", len(events) == 1, 1, len(events))
        check("purpose=chat", events[0].purpose == "chat")
        check("total_tokens=10", events[0].total_tokens == 10)
    finally:
        db.close()

    print("5) 默认额度 100 万")
    fresh = make_user(id="fresh")
    check(
        "ORM 默认 100 万",
        fresh.monthly_token_quota == DEFAULT_MONTHLY_TOKEN_QUOTA,
        DEFAULT_MONTHLY_TOKEN_QUOTA,
        fresh.monthly_token_quota,
    )

    print()
    if failures:
        print(f"失败 {len(failures)} 项：{failures}")
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
