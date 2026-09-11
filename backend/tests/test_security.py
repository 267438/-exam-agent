"""
安全原语单测（CHG-010）：口令哈希与令牌

可直接运行，无需 pytest：
    cd backend && python tests/test_security.py
"""

from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("APP_ENV", "production")
# 测试用密钥（避免依赖本地 .env）
os.environ.setdefault("AUTH_SECRET_KEY", "test-secret-key-for-unit-tests-only")
# 降低迭代数以加快测试（生产默认 600k，由 settings 读取）
os.environ.setdefault("PASSWORD_PBKDF2_ITERATIONS", "1000")

import base64  # noqa: E402
import hashlib  # noqa: E402
import hmac  # noqa: E402
import json  # noqa: E402

from app.services.security import (  # noqa: E402
    _b64url_encode,
    hash_password,
    issue_token,
    needs_rehash,
    verify_password,
    verify_token,
)

failures: list[str] = []


def check(name: str, condition: bool, extra: str = "") -> None:
    """记录一条断言结果。"""
    if condition:
        print(f"  [PASS] {name}")
    else:
        print(f"  [FAIL] {name} {extra}")
        failures.append(name)


# ==================== 口令哈希 ====================

print("口令哈希：")
h = hash_password("pass1234")
check("哈希串格式为 pbkdf2_sha256$iters$salt$hash", h.count("$") == 3, h)
check("哈希串不含明文口令", "pass1234" not in h)
check("同一口令两次哈希不同（盐随机）", hash_password("pass1234") != hash_password("pass1234"))
check("正确口令通过", verify_password("pass1234", h) is True)
check("错误口令拒绝", verify_password("pass1235", h) is False)
check("空口令拒绝", verify_password("", h) is False)
check("损坏哈希串拒绝（不抛异常）", verify_password("pass1234", "garbage") is False)
check("算法不符拒绝", verify_password("pass1234", "md5$1000$aaaa$bbbb") is False)
check("needs_rehash 低迭代数为真", needs_rehash(h, iterations=999999) is True)
check("needs_rehash 同迭代数为假", needs_rehash(h, iterations=1000) is False)

print("常量时间比较：")
check(
    "使用 hmac.compare_digest（源码中存在）",
    "compare_digest" in open(
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "app", "services", "security.py"),
        encoding="utf-8",
    ).read(),
)

# ==================== 令牌 ====================

print("令牌签发与校验：")
token = issue_token("alice")
parts = token.split(".")
check("令牌为三段式", len(parts) == 3)
check("有效令牌可解析", verify_token(token) is not None)
check("载荷 sub 为用户名", (verify_token(token) or {}).get("sub") == "alice")
check("载荷含 exp 且为未来", (verify_token(token) or {}).get("exp", 0) > time.time())

print("伪造与篡改（必须全部拒绝）：")
check("空令牌拒绝", verify_token("") is None)
check("None 拒绝", verify_token(None) is None)
check("非三段拒绝", verify_token("a.b") is None)
check("篡改签名拒绝", verify_token(parts[0] + "." + parts[1] + ".AAAA") is None)
check("篡改载荷拒绝", verify_token(parts[0] + "." + _b64url_encode(b'{"sub":"admin","exp":9999999999}') + "." + parts[2]) is None)
check("随机串拒绝", verify_token("not.a.token") is None)

print("alg=none 攻击（经典漏洞）必须拒绝：")
# 构造 alg=none 令牌：签名段为空
none_header = _b64url_encode(json.dumps({"alg": "none", "typ": "JWT"}).encode())
none_payload = _b64url_encode(json.dumps({"sub": "admin", "exp": int(time.time()) + 9999}).encode())
check("alg=none + 空签名 拒绝", verify_token(f"{none_header}.{none_payload}.") is None)

# alg=none 但签名段用【正确密钥】签 —— 仍必须拒绝（算法白名单）
signing_input = f"{none_header}.{none_payload}".encode("ascii")
forged_sig = _b64url_encode(
    hmac.new(b"test-secret-key-for-unit-tests-only", signing_input, hashlib.sha256).digest()
)
check("alg=none 但签名正确 仍拒绝（白名单）", verify_token(f"{none_header}.{none_payload}.{forged_sig}") is None)

print("过期令牌必须拒绝：")
check("已过期令牌拒绝", verify_token(issue_token("alice", ttl_hours=-1)) is None)

print("密钥隔离：")
import app.core.config as config_module  # noqa: E402

original = config_module.settings.auth_secret_key
config_module.settings.auth_secret_key = "another-secret"
try:
    check("换密钥后旧令牌失效", verify_token(token) is None)
finally:
    config_module.settings.auth_secret_key = original


# ==================== 汇总 ====================

print()
if failures:
    print(f"[FAILED] {len(failures)} 项未通过：{failures}")
    raise SystemExit(1)
print("[OK] 安全原语单测全部通过")
