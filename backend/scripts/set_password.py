"""
修改账号密码（CHG-010）

用法（在 backend/ 目录下执行）
------------------------------
    python -m scripts.set_password --username huxiaodong            # 交互式输入新密码
    python -m scripts.set_password --username huxiaodong --password 'NewPass123'

说明
----
- 密码以 PBKDF2-HMAC-SHA256（默认 60 万次迭代）加盐哈希后存储，**不保存明文**。
- 交互式输入时不会回显，且要求二次确认，避免把密码留在命令行历史里。
- 口令规则与注册接口一致：长度 ≥ 8 且同时包含字母与数字。
"""

from __future__ import annotations

import argparse
import getpass
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("APP_ENV", "production")

from app.core.database import SessionLocal  # noqa: E402
from app.repositories.user_repository import UserRepository  # noqa: E402
from app.services.security import hash_password  # noqa: E402

MIN_LENGTH = 8


def validate(password: str) -> str:
    """返回错误说明，空字符串表示通过。"""
    if len(password) < MIN_LENGTH:
        return f"密码长度至少 {MIN_LENGTH} 位"
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "密码需同时包含字母与数字"
    return ""


def main() -> int:
    parser = argparse.ArgumentParser(description="修改账号密码")
    parser.add_argument("--username", required=True, help="用户名（即 users.id）")
    parser.add_argument("--password", help="新密码；不传则交互式输入（推荐）")
    args = parser.parse_args()

    password = args.password
    if not password:
        password = getpass.getpass(f"为 {args.username} 输入新密码: ")
        confirm = getpass.getpass("再输入一次确认: ")
        if password != confirm:
            print("[ERROR] 两次输入不一致")
            return 2
    else:
        print("[WARN] 通过 --password 传参会把密码留在命令行历史与进程列表中，")
        print("       建议改用交互式输入（省略 --password）。")

    problem = validate(password)
    if problem:
        print(f"[ERROR] {problem}")
        return 2

    db = SessionLocal()
    try:
        repo = UserRepository(db)
        user = repo.get_by_id(args.username)
        if user is None:
            print(f"[ERROR] 账号 {args.username!r} 不存在")
            existing = [u.id for u in db.query(type(user) if user else None).all()] if False else None
            from app.models.user import User

            print(f"        当前账号: {[u.id for u in db.query(User).all()]}")
            return 3

        repo.update_password_hash(user, hash_password(password))
        print(f"[OK] 已更新 {user.id} 的密码（PBKDF2-HMAC-SHA256，迭代 {hash_password('x').split('$')[1]} 次）")
        print("     注意：已签发的令牌仍然有效（JWT 无状态，无吊销机制），")
        print("     如需强制所有设备重新登录，可更换 backend/.env 的 AUTH_SECRET_KEY 并重启后端。")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
