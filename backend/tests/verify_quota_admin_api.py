"""
额度与管理员 API 验证（CHG-033）。

数据库副本，不调真实 LLM：额度 0 时在调用上游前即 429。

运行：
    cd backend && python tests/verify_quota_admin_api.py
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_DIR)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

SRC_DB = os.path.join(BACKEND_DIR, "exam_agent.db")
if not os.path.exists(SRC_DB):
    print(f"SKIP: 找不到源数据库 {SRC_DB}")
    sys.exit(0)

_TMP_DIR = tempfile.mkdtemp(prefix="exam_agent_quota_api_")
_TEST_DB = os.path.join(_TMP_DIR, "exam_agent.db")
shutil.copy2(SRC_DB, _TEST_DB)
os.environ["DATABASE_URL"] = "sqlite:///" + _TEST_DB.replace("\\", "/")
os.environ["APP_ENV"] = "production"
os.environ.setdefault("AUTH_SECRET_KEY", "quota-admin-api-verify-secret")
os.environ["REGISTRATION_OPEN"] = "true"

from sqlalchemy import text  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.database import Base, SessionLocal, engine  # noqa: E402
import app.models  # noqa: F401,E402
from app.models.user import User  # noqa: E402
from app.services.security import hash_password  # noqa: E402
from scripts.sync_schema import _default_clause, _sql_type, find_missing  # noqa: E402

Base.metadata.create_all(bind=engine)
missing = find_missing()
if missing:
    with engine.begin() as conn:
        for table, columns in missing.items():
            model = Base.metadata.tables[table]
            for name in columns:
                column = model.columns[name]
                ddl = (
                    f'ALTER TABLE "{table}" ADD COLUMN "{name}" '
                    f"{_sql_type(column)}{_default_clause(column)}"
                )
                conn.execute(text(ddl))

from app.main import app  # noqa: E402
from app.services.pre_generation import pregen_next_day  # noqa: E402

ADMIN = "quota_admin"
LEARNER = "quota_learner"
CREATED = "quota_created"
PASSWORD = "Verify12345"

failures: list[str] = []


def check(name: str, condition, expected=None, actual=None) -> None:
    """记录一条断言结果。"""
    if condition:
        print(f"  [PASS] {name}")
    else:
        detail = "" if expected is None else f" 期望={expected!r} 实际={actual!r}"
        print(f"  [FAIL] {name}{detail}")
        failures.append(name)


def seed() -> None:
    """预置管理员与普通用户。"""
    db = SessionLocal()
    try:
        for uid, admin in ((ADMIN, True), (LEARNER, False)):
            row = db.query(User).filter(User.id == uid).first()
            if row is None:
                row = User(
                    id=uid,
                    password_hash=hash_password(PASSWORD),
                    display_name=uid,
                    is_platform_admin=admin,
                    monthly_token_quota=None if admin else 1_000_000,
                )
                db.add(row)
            else:
                row.password_hash = hash_password(PASSWORD)
                row.is_active = True
                row.is_platform_admin = admin
                row.monthly_token_quota = None if admin else 1_000_000
                row.token_used_month = 0
        db.commit()
    finally:
        db.close()


def login(client: TestClient, username: str) -> dict:
    """登录拿 Bearer。"""
    resp = client.post("/api/auth/login", json={"username": username, "password": PASSWORD})
    resp.raise_for_status()
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def main() -> int:
    seed()
    client = TestClient(app)

    with client:
        learner = login(client, LEARNER)
        admin = login(client, ADMIN)

        print("1) 非管理员调管理接口 403")
        resp = client.get("/api/admin/users", headers=learner)
        check("普通用户 GET /admin/users → 403", resp.status_code == 403, 403, resp.status_code)

        resp = client.post(
            "/api/admin/users",
            headers=learner,
            json={"username": "hacker1", "password": "Hacker123", "display_name": "x"},
        )
        check("普通用户 POST /admin/users → 403", resp.status_code == 403, 403, resp.status_code)

        print("2) 管理员列表与代开")
        resp = client.get("/api/admin/users", headers=admin)
        check("管理员 GET 200", resp.status_code == 200, 200, resp.status_code)
        ids = [i["id"] for i in resp.json().get("items", [])]
        check("列表含管理员与学员", ADMIN in ids and LEARNER in ids, ids)

        me = client.get("/api/auth/me", headers=admin).json()
        check("管理员 me 额度字段为 null", me.get("monthly_token_quota") is None)
        check("管理员 me.token_remaining 为 null", me.get("token_remaining") is None)
        check("管理员 is_platform_admin", me.get("is_platform_admin") is True)

        resp = client.post(
            "/api/admin/users",
            headers=admin,
            json={
                "username": CREATED,
                "password": PASSWORD,
                "display_name": "新用户",
                "monthly_token_quota": 5000,
            },
        )
        check("代开账号 201", resp.status_code == 201, 201, resp.status_code)
        check("新用户额度 5000", resp.json().get("monthly_token_quota") == 5000)

        print("3) 超额 429")
        resp = client.patch(
            f"/api/admin/users/{LEARNER}",
            headers=admin,
            json={"monthly_token_quota": 0},
        )
        check("把学员额度改为 0", resp.status_code == 200, 200, resp.status_code)

        resp = client.post(
            "/api/chat",
            headers=learner,
            json={"module": "通用", "message": "hello", "history": []},
        )
        check("额度 0 时对话 429", resp.status_code == 429, 429, resp.status_code)
        detail = resp.json().get("detail", "")
        check("429 文案含额度已用尽", "额度已用尽" in str(detail), detail)

        print("4) 改回额度后 me 显示剩余")
        resp = client.patch(
            f"/api/admin/users/{LEARNER}",
            headers=admin,
            json={"monthly_token_quota": 1000000},
        )
        check("改回 100 万", resp.status_code == 200, 200, resp.status_code)
        me = client.get("/api/auth/me", headers=learner).json()
        check("学员剩余 > 0", (me.get("token_remaining") or 0) > 0, me.get("token_remaining"))
        check("学员不是管理员", me.get("is_platform_admin") is False)

        print("5) 预生成超额只跳过")
        client.patch(
            f"/api/admin/users/{LEARNER}",
            headers=admin,
            json={"monthly_token_quota": 0},
        )
        try:
            pregen_next_day(LEARNER, 5, 25)
            check("pregen 额度不足不抛异常", True)
        except Exception as e:  # noqa: BLE001
            check("pregen 额度不足不抛异常", False, extra=str(e))

        print("6) 不能停用自己 / 不能经 API 提权")
        resp = client.patch(
            f"/api/admin/users/{ADMIN}",
            headers=admin,
            json={"is_active": False},
        )
        check("停用自己 400", resp.status_code == 400, 400, resp.status_code)

        resp = client.patch(
            f"/api/admin/users/{LEARNER}",
            headers=admin,
            json={"is_platform_admin": True},
        )
        db = SessionLocal()
        try:
            row = db.query(User).filter(User.id == LEARNER).one()
            check("PATCH 无法提权", row.is_platform_admin is False)
        finally:
            db.close()

    print()
    if failures:
        print(f"失败 {len(failures)} 项：{failures}")
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
