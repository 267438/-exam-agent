"""
安全原语：密码哈希 + 令牌签发/校验（CHG-010）

设计取舍：**零第三方依赖**。
本项目既有取向是「自研优先、控制依赖」（见 `services/retriever.py` 的模块注释，
以及 ADR 中不引入重型框架的约定）。因此：
- 密码哈希用标准库 `hashlib.pbkdf2_hmac`
- 令牌用标准库 `hmac` 自签 HS256 JWT

★ 替换位：本模块对外只暴露 4 个函数
(`hash_password` / `verify_password` / `issue_token` / `verify_token`)，
将来若要换成 `passlib` + `PyJWT`，只需改这一个文件，调用方不动。

安全要点（每条都对应一类真实攻击）：
1. 口令校验用 `hmac.compare_digest` 常量时间比较，避免时序侧信道。
2. 令牌校验【先验签名、再验 exp】，顺序不可颠倒。
3. `alg` 白名单硬校验为 HS256，显式拒绝 `none`（JWT 经典漏洞）。
4. 所有解析失败路径一律返回 None，绝不抛出可区分原因的异常。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import time

from app.core.config import settings

logger = logging.getLogger(__name__)

# 密码哈希算法标识与参数
_ALGO = "pbkdf2_sha256"
_SALT_BYTES = 16
# 允许的令牌算法白名单（拒绝 none / RS256 等一切其它取值）
_ALGORITHM = "HS256"


# ==================== 内部编码工具 ====================


def _b64url_encode(raw: bytes) -> str:
    """base64url 编码并去掉 padding（JWT 规范要求）。"""
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    """base64url 解码，自动补回 padding。"""
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


# ==================== 密码哈希 ====================


def hash_password(password: str, iterations: int | None = None) -> str:
    """
    生成口令哈希串：``pbkdf2_sha256$<iterations>$<salt_b64>$<hash_b64>``。

    迭代数写进哈希串本身，因此将来提高迭代数时**旧哈希仍可验证**，
    可在用户下次登录成功时原地升级。
    """
    if not password:
        raise ValueError("密码不能为空")
    iterations = iterations or settings.password_pbkdf2_iterations
    salt = os.urandom(_SALT_BYTES)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"{_ALGO}${iterations}${_b64url_encode(salt)}${_b64url_encode(dk)}"


def verify_password(password: str, stored: str) -> bool:
    """
    校验口令。任何解析失败都返回 False（不抛异常，避免调用方漏处理）。
    """
    if not password or not stored:
        return False
    try:
        algo, iterations_text, salt_b64, hash_b64 = stored.split("$")
        if algo != _ALGO:
            return False
        iterations = int(iterations_text)
        salt = _b64url_decode(salt_b64)
        expected = _b64url_decode(hash_b64)
    except (ValueError, TypeError, base64.binascii.Error):
        return False

    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    # ★ 常量时间比较
    return hmac.compare_digest(dk, expected)


def needs_rehash(stored: str, iterations: int | None = None) -> bool:
    """判断已有哈希是否低于当前迭代数（用于登录成功后原地升级）。"""
    target = iterations or settings.password_pbkdf2_iterations
    try:
        algo, iterations_text, _salt, _hash = stored.split("$")
        return algo != _ALGO or int(iterations_text) < target
    except (ValueError, TypeError, AttributeError):
        return True


# ==================== 令牌 ====================


def _secret_bytes() -> bytes:
    """读取签名密钥。缺失时抛错——不允许静默使用空/随机密钥。"""
    secret = settings.auth_secret_key
    if not secret:
        raise RuntimeError(
            "AUTH_SECRET_KEY 未配置，无法签发或校验令牌。"
            "请在 backend/.env 中设置（见 backend/.env.example）。"
        )
    return secret.encode("utf-8")


def _sign(signing_input: bytes) -> bytes:
    """HMAC-SHA256 签名。"""
    return hmac.new(_secret_bytes(), signing_input, hashlib.sha256).digest()


def issue_token(username: str, ttl_hours: int | None = None) -> str:
    """
    签发 HS256 令牌。

    载荷只放最小必要信息：`sub`(用户名) / `iat` / `exp` / `jti`。
    不放邮箱、手机号等个人可识别信息。
    """
    if not username:
        raise ValueError("username 不能为空")
    ttl = ttl_hours if ttl_hours is not None else settings.auth_token_ttl_hours
    now = int(time.time())

    header = {"alg": _ALGORITHM, "typ": "JWT"}
    payload = {
        "sub": username,
        "iat": now,
        "exp": now + int(ttl) * 3600,
        "jti": os.urandom(8).hex(),
    }

    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    signature_b64 = _b64url_encode(_sign(signing_input))
    return f"{header_b64}.{payload_b64}.{signature_b64}"


def verify_token(token: str | None) -> dict | None:
    """
    校验令牌，成功返回载荷，失败返回 None。

    校验顺序（不可颠倒）：
      1. 结构必须为三段
      2. **先验签名**（常量时间比较）——防止伪造
      3. 再校验 `alg` 白名单——拒绝 `none` 等算法混淆
      4. 最后校验 `exp` 与 `sub`

    第 2、3 步的顺序很关键：先确认「是我们签的」，再信任头部内容；
    若先读 alg 再验签，攻击者可用 `alg: none` 绕过验签。
    """
    if not token or not isinstance(token, str):
        return None

    parts = token.split(".")
    if len(parts) != 3:
        return None
    header_b64, payload_b64, signature_b64 = parts

    # ---- ① 先验签名 ----
    try:
        provided_sig = _b64url_decode(signature_b64)
    except (ValueError, TypeError, base64.binascii.Error):
        return None
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    try:
        expected_sig = _sign(signing_input)
    except RuntimeError:
        logger.error("AUTH_SECRET_KEY 缺失，无法校验令牌")
        return None
    if not hmac.compare_digest(provided_sig, expected_sig):
        return None

    # ---- ② 验签通过后，才信任头部并做算法白名单校验 ----
    try:
        header = json.loads(_b64url_decode(header_b64))
        payload = json.loads(_b64url_decode(payload_b64))
    except (ValueError, TypeError, base64.binascii.Error):
        return None
    if not isinstance(header, dict) or header.get("alg") != _ALGORITHM:
        # 显式拒绝 alg=none 与任何非预期算法
        return None
    if not isinstance(payload, dict):
        return None

    # ---- ③ 校验时效与主体 ----
    exp = payload.get("exp")
    if not isinstance(exp, int) or exp < int(time.time()):
        return None
    if not payload.get("sub"):
        return None

    return payload
