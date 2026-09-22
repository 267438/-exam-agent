"""
端到端验证：BFF 登录 → httpOnly Cookie → 代理 → 后端鉴权（CHG-010）

用真实 HTTP 请求跑通整条链路，验证：
1. 未登录访问 /ai-learning → 302 到 /login（proxy.ts 生效）
2. /login 与 /register 可正常打开（matcher 排除，无重定向死循环）
3. 登录 → 拿到 httpOnly Cookie，且响应体不含 token
4. 带 Cookie 访问 /api/proxy/ai-learning/progress → 200，且是新用户的 Day 1
5. 不带 Cookie 访问代理 → 401（不是 302，避免 fetch 收到 HTML）
6. A 用户按 ID 读 B 用户错题 → 404
7. 登出 → Cookie 清除 → 再访问被拦
"""

import json
import os
import re
import sys
import urllib.error
import urllib.request
import uuid
from http.cookiejar import CookieJar

from app.core.config import settings

# ★ 端口口径统一为「前端 3000 / 后端 8000」（见 CHANGELOG CHG-012 第 5.3 节）。
# 可用环境变量覆盖，便于对临时实例（如 CHG-011 用过的 :3100）跑同一套用例。
FRONTEND = os.environ.get("E2E_FRONTEND", "http://127.0.0.1:3000")
BACKEND = os.environ.get("E2E_BACKEND", "http://127.0.0.1:8000")

failures: list[str] = []


def check(name: str, ok: bool, extra: str = "") -> None:
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}{(' — ' + extra) if extra else ''}")
    if not ok:
        failures.append(name)


def _no_proxy_handler() -> urllib.request.ProxyHandler:
    """
    ★ 本机环境设有 http_proxy（如 127.0.0.1:54793），urllib 默认会走它，
    导致请求 localhost 被代理拦成 502「upstream connect failed」，
    把「服务没起」误判成「上游错误」。本用例全打本机地址，一律直连。
    """
    return urllib.request.ProxyHandler({})


def make_opener() -> urllib.request.OpenerDirector:
    """带 CookieJar 的 opener（自动保存/发送 httpOnly Cookie）。"""
    return urllib.request.build_opener(
        _no_proxy_handler(),
        urllib.request.HTTPCookieProcessor(CookieJar()),
        urllib.request.HTTPRedirectHandler(),
    )


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """禁用自动跳转，便于断言 302 本身。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request(opener, url, method="GET", body=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        resp = opener.open(req, timeout=60)
        return resp.status, dict(resp.headers), resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001
        return 0, {}, f"连接失败: {e}"


def header(headers: dict, name: str) -> str:
    """
    大小写不敏感的响应头读取。

    urllib 会把响应头名规范成小写（`Set-Cookie` → `set-cookie`），
    直接按首字母大写取值会取不到——这是测试脚本的坑，不是实现的问题。
    """
    target = name.lower()
    for key, value in headers.items():
        if key.lower() == target:
            return value
    return ""


def main() -> int:
    suffix = uuid.uuid4().hex[:6]
    user_a = f"e2ea{suffix}"
    user_b = f"e2eb{suffix}"
    pwd = "E2eTest12345"

    # ---------- 1. 未登录访问受保护页面 → 重定向 /login ----------
    print("\n--- 1. 未登录访问 /ai-learning ---")
    op = make_opener()
    op_noredir = urllib.request.build_opener(_no_proxy_handler(), NoRedirect)
    status, headers, _ = request(op_noredir, f"{FRONTEND}/ai-learning")
    location = header(headers, "Location")
    # Next 的 redirect() 用 307（保留方法与正文），不是 302——两者都算重定向
    check("返回 3xx 重定向", 300 <= status < 400, f"HTTP {status}")
    check("跳转到 /login", "/login" in location, location)
    check("带上原地址 next 参数", "next=" in location, location)

    # ---------- 2. /login 与 /register 不被拦（无重定向死循环）----------
    print("\n--- 2. /login 与 /register 可正常打开（matcher 排除）---")
    status, _, body = request(op_noredir, f"{FRONTEND}/login")
    check("/login 返回 200", status == 200, f"HTTP {status}")
    check("/login 含表单文案", "登录" in body and "用户名" in body)
    status, _, body = request(op_noredir, f"{FRONTEND}/register")
    check("/register 返回 200", status == 200, f"HTTP {status}")
    status, _, body = request(op_noredir, f"{FRONTEND}/login?next=/chat")
    check("/login?next= 仍返回 200", status == 200, f"HTTP {status}")

    # ---------- 3. 注册两个用户（走 BFF）----------
    print("\n--- 3. 经 BFF 注册两个用户 ---")
    op_a, op_b = make_opener(), make_opener()
    st, hdrs, body = request(
        op_a, f"{FRONTEND}/api/auth/register", "POST",
        {"username": user_a, "password": pwd, "display_name": "端到端A"},
    )
    check(f"注册 {user_a} 成功", st == 200, f"HTTP {st} {body[:120]}")
    data = json.loads(body) if st == 200 else {}
    check("响应体不含 token（令牌只在 httpOnly Cookie 里）", "token" not in data, str(list(data.keys())))

    set_cookie = header(hdrs, "Set-Cookie")
    check("下发了 session Cookie", "session=" in set_cookie, set_cookie[:80])
    check("Cookie 标记 HttpOnly", "HttpOnly" in set_cookie, set_cookie[:120])
    check("Cookie 标记 SameSite", "SameSite" in set_cookie, set_cookie[:120])
    max_age_m = re.search(r"Max-Age=(\d+)", set_cookie, re.I)
    expected_age = settings.auth_token_ttl_hours * 3600
    check(
        "Cookie Max-Age 与后端 expires_in 一致",
        max_age_m is not None and int(max_age_m.group(1)) == expected_age,
        f"cookie={set_cookie[:160]} expected={expected_age}",
    )

    st, _, body = request(
        op_b, f"{FRONTEND}/api/auth/register", "POST",
        {"username": user_b, "password": pwd, "display_name": "端到端B"},
    )
    check(f"注册 {user_b} 成功", st == 200, f"HTTP {st} {body[:120]}")

    # ---------- 4. 带 Cookie 走代理访问业务接口 ----------
    print("\n--- 4. 带 Cookie 经 BFF 代理访问业务接口 ---")
    st, _, body = request(op_a, f"{FRONTEND}/api/proxy/ai-learning/progress")
    check("代理 GET progress 返回 200", st == 200, f"HTTP {st} {body[:160]}")
    if st == 200:
        prog = json.loads(body)
        check("新用户进度为 Day 1（不继承他人进度）", prog["max_unlocked_day"] == 0, f"max_unlocked={prog['max_unlocked_day']}")
        check("新用户已播种复习卡", prog["review_total"] > 0, f"review_total={prog['review_total']}")

    st, _, body = request(op_a, f"{FRONTEND}/api/auth/me")
    check("代理 /api/auth/me 返回 200", st == 200, f"HTTP {st}")
    if st == 200:
        check("me 返回正确用户名", json.loads(body).get("id") == user_a, body[:100])

    # ---------- 5. 不带 Cookie 访问代理 → 401 ----------
    print("\n--- 5. 未登录访问 BFF 代理必须 401（不是 302）---")
    anon = make_opener()
    st, hdrs, body = request(anon, f"{FRONTEND}/api/proxy/ai-learning/progress")
    check("返回 401", st == 401, f"HTTP {st}")
    check("响应是 JSON 而非 HTML 登录页", body.strip().startswith("{"), body[:80])

    # ---------- 6. 白名单外路径必须 404 ----------
    print("\n--- 6. 代理白名单（不得成为开放转发器）---")
    st, _, body = request(op_a, f"{FRONTEND}/api/proxy/auth/me")
    check("白名单外的 auth 路径被拒", st == 404, f"HTTP {st} {body[:80]}")
    st, _, body = request(op_a, f"{FRONTEND}/api/proxy/../secret")
    check("越权路径被拒（非 200）", st != 200, f"HTTP {st}")

    # ---------- 7. 跨用户越权：A 读 B 的错题 → 404 ----------
    print("\n--- 7. 错题按 ID 跨用户访问必须 404 ---")
    st, _, body = request(
        op_b, f"{FRONTEND}/api/proxy/review/questions", "POST",
        {
            "question": "B 的私有错题",
            "user_answer": "X",
            "correct_answer": "Y",
            "module": "行测",
        },
    )
    check("B 创建错题成功", st == 201, f"HTTP {st} {body[:160]}")
    b_id = json.loads(body)["id"] if st == 201 else None

    if b_id:
        st, _, body = request(op_a, f"{FRONTEND}/api/proxy/review/questions/{b_id}")
        check("A 读 B 的错题 → 404", st == 404, f"HTTP {st}")
        st, _, _ = request(
            op_a, f"{FRONTEND}/api/proxy/review/questions/{b_id}", "PUT", {"module": "被篡改"}
        )
        check("A 改 B 的错题 → 404", st == 404, f"HTTP {st}")
        st, _, _ = request(op_a, f"{FRONTEND}/api/proxy/review/questions/{b_id}", "DELETE")
        check("A 删 B 的错题 → 404", st == 404, f"HTTP {st}")

        # A 的列表里不应出现 B 的错题
        st, _, body = request(op_a, f"{FRONTEND}/api/proxy/review/questions?page_size=50")
        if st == 200:
            ids = [i["id"] for i in json.loads(body)["items"]]
            check("A 的错题列表不含 B 的记录", b_id not in ids, str(ids[:10]))

        # 伪造 user_id 查询参数不管用
        st, _, body = request(
            op_a, f"{FRONTEND}/api/proxy/review/questions?user_id={user_b}&page_size=50"
        )
        if st == 200:
            ids = [i["id"] for i in json.loads(body)["items"]]
            check("伪造 user_id 参数无效", b_id not in ids, str(ids[:10]))

    # ---------- 8. 登出后 Cookie 失效 ----------
    print("\n--- 8. 登出 ---")
    st, hdrs, body = request(op_a, f"{FRONTEND}/api/auth/logout", "POST")
    check("登出返回 200", st == 200, f"HTTP {st}")
    st, _, body = request(op_a, f"{FRONTEND}/api/proxy/ai-learning/progress")
    check("登出后访问被拒（401）", st == 401, f"HTTP {st}")

    # ---------- 9. 登录限流 ----------
    print("\n--- 9. 登录失败限流 ---")
    codes = []
    for _ in range(6):
        st, _, _ = request(
            make_opener(), f"{FRONTEND}/api/auth/login", "POST",
            {"username": user_a, "password": "wrongpass123"},
        )
        codes.append(st)
    check("连续失败后出现 429", 429 in codes, str(codes))

    # ---------- 清理 ----------
    print("\n--- 清理测试账号 ---")
    import subprocess

    for u in (user_a, user_b):
        subprocess.run(
            [sys.executable, "-c", CLEANUP_SCRIPT, u],
            # ★ 后端根目录由本文件位置推导，不硬编码绝对路径。
            # 旧版写死 r"D:\fdd\exam-agent\backend"，换机器/换目录即 NotADirectoryError
            # （WinError 267），导致清理步骤整体崩溃、测试账号残留。
            cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            capture_output=True,
        )
    print(f"  已请求清理 {user_a} / {user_b}")

    print("\n" + "=" * 60)
    if failures:
        print(f"[FAILED] {len(failures)} 项未通过：")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("[OK] BFF + 鉴权端到端验证全部通过")
    return 0


CLEANUP_SCRIPT = r"""
import os, sys
os.environ.setdefault("APP_ENV", "production")
from app.core.database import SessionLocal
from app.models.user import User
from app.models.ai_learning import AiLearningProgress, AiLearningReview, AiLearningChunk
from app.models.wrong_question import WrongQuestion
u = sys.argv[1]
db = SessionLocal()
for m in (AiLearningReview, AiLearningProgress):
    db.query(m).filter(m.user_id == u).delete(synchronize_session=False)
db.query(WrongQuestion).filter(WrongQuestion.user_id == u).delete(synchronize_session=False)
db.query(AiLearningChunk).filter(AiLearningChunk.owner_user_id == u).delete(synchronize_session=False)
db.query(User).filter(User.id == u).delete(synchronize_session=False)
db.commit()
db.close()
"""

if __name__ == "__main__":
    raise SystemExit(main())
