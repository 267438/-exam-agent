"""
授予 / 撤销平台管理员（CHG-033）。

用法（在 backend/ 目录下执行）：
    python -m scripts.set_admin --username huxiaodong
    python -m scripts.set_admin --username alice --revoke

提权只走本 CLI：管理 API 不能把别人设成管理员。
管理员不限量（monthly_token_quota 置空）；撤销后若额度为空则恢复默认 100 万。
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("APP_ENV", "production")

from app.core.database import SessionLocal  # noqa: E402
from app.models.user import User  # noqa: E402
from app.repositories.user_repository import UserRepository  # noqa: E402
from app.services.usage_service import DEFAULT_MONTHLY_TOKEN_QUOTA  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="授予或撤销平台管理员")
    parser.add_argument("--username", required=True, help="用户名（即 users.id）")
    parser.add_argument("--revoke", action="store_true", help="撤销管理员")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        repo = UserRepository(db)
        user = repo.get_by_id(args.username)
        if user is None:
            print(f"[ERROR] 账号 {args.username!r} 不存在")
            print(f"        当前账号: {[u.id for u in db.query(User).all()]}")
            return 3

        if args.revoke:
            if not user.is_platform_admin:
                print(f"[OK] {user.id} 本来就不是管理员")
                return 0
            user.is_platform_admin = False
            if user.monthly_token_quota is None:
                user.monthly_token_quota = DEFAULT_MONTHLY_TOKEN_QUOTA
            repo.save(user)
            print(f"[OK] 已撤销 {user.id} 的管理员；月额度={user.monthly_token_quota}")
            return 0

        user.is_platform_admin = True
        user.monthly_token_quota = None
        repo.save(user)
        print(f"[OK] 已授予 {user.id} 管理员（额度不限量）")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
