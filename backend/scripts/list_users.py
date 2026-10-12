"""查看当前账号状态（不打印任何哈希明文，只看是否存在与元信息）。"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("APP_ENV", "production")

from app.core.database import SessionLocal  # noqa: E402
from app.models.user import User  # noqa: E402

db = SessionLocal()
try:
    users = db.query(User).order_by(User.created_at).all()
    print(f"账号总数: {len(users)}\n")
    if not users:
        print("（数据库里当前没有任何账号）")
    for u in users:
        print(f"用户名: {u.id}")
        print(f"  展示名      : {u.display_name}")
        print(f"  是否启用    : {u.is_active}")
        print(f"  维护者      : {u.is_platform_admin}")
        print(f"  月额度      : {'不限量' if u.is_platform_admin or u.monthly_token_quota is None else u.monthly_token_quota}")
        print(f"  本月已用    : {u.token_used_month}（{u.token_usage_month or '-'}）")
        print(f"  已播种基线  : {u.seeded_at is not None}")
        print(f"  最后登录    : {u.last_login_at}")
        print(f"  创建时间    : {u.created_at}")
        print(f"  口令哈希算法: {u.password_hash.split('$')[0]}")
        print(f"  迭代次数    : {u.password_hash.split('$')[1]}")
        print()
finally:
    db.close()
