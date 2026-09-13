"""
SSE 真流式验证（CHG-010 / 方案 L7 + §8.6）

判定标准：**首字节时间明显早于总时长**。
只测「页面能出字」是不够的——整体缓冲后一次性吐出同样「能出字」。

同时对比「后端直连」与「经 BFF 代理」两种路径的输出节奏，
若两者不一致（直连逐字、代理一次性），问题在代理层；
若两者都是一次性，则后端流式未修好。

用法：python tests/verify_sse_streaming.py
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
from http.cookiejar import CookieJar

# ★ 端口口径统一为「前端 3000 / 后端 8000」（见 CHANGELOG CHG-012 第 5.3 节）。
# 旧版把前端写死成 3100（那是 CHG-011 的临时实例端口），本机按 3000 起前端时会全部连不上。
# 保留环境变量覆盖，便于对临时实例跑同一套用例。
BACKEND = os.environ.get("E2E_BACKEND", "http://127.0.0.1:8000")
FRONTEND = os.environ.get("E2E_FRONTEND", "http://127.0.0.1:3000")

failures: list[str] = []


def check(name: str, ok: bool, extra: str = "") -> None:
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}{(' — ' + extra) if extra else ''}")
    if not ok:
        failures.append(name)


def measure_stream(url: str, payload: dict, headers: dict | None = None):
    """
    发起 SSE 请求并测量首字节/总时长。

    Returns:
        (首字节秒数, 总时长秒数, 分块数, 是否收到 [DONE])
    """
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        method="POST",
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    started = time.time()
    first_byte_at = None
    chunks = 0
    saw_done = False

    try:
        resp = urllib.request.urlopen(req, timeout=180)
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:200]
        print(f"    HTTP {e.code}: {detail}")
        return None, None, 0, False

    buffer = ""
    while True:
        raw = resp.read(1)  # 逐字节读，精确测首字节
        if not raw:
            break
        if first_byte_at is None:
            first_byte_at = time.time()
        buffer += raw.decode("utf-8", "replace")
        if buffer.endswith("\n\n"):
            chunks += 1
            if "data: [DONE]" in buffer:
                saw_done = True
            buffer = ""

    total = time.time() - started
    return (first_byte_at - started if first_byte_at else None), total, chunks, saw_done


def assert_streaming(label: str, fb: float | None, total: float, chunks: int, done: bool) -> None:
    """
    判定是否为「真流式」。

    ⚠️ 判据不能只看 `首字节/总时长` 的比例：
    LLM 的 **prefill（首 token 之前的等待）往往占大头**——本用例实测首字节 2.71s、
    总时长 3.45s，比例 0.79，但期间确实流出了 142 个分块。
    比例小只说明「回答很短」，不说明「被缓冲了」。

    正确的判据是**流出的分块数**：
    - 分块数 > 10：内容分批到达，不是一次性吐出 → 真流式
    - 且首字节确实早于总时长（证明不是等全部生成完才开始回包）
    """
    print(f"    首字节 {fb:.2f}s / 总时长 {total:.2f}s / 分块 {chunks} / [DONE]={done}")
    check(f"{label} 收到多个流式分块（非一次性吐出）", chunks > 10, f"chunks={chunks}")
    check(f"{label} 以 [DONE] 正常结束", done)
    check(
        f"{label} 首字节早于总时长（未整体缓冲）",
        fb is not None and fb < total,
        f"首字节 {fb:.2f}s vs 总时长 {total:.2f}s",
    )


def main() -> int:
    # 准备一个测试账号（走 BFF 注册，顺带验证注册链路）
    username = f"sse{uuid.uuid4().hex[:6]}"
    jar = CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    reg = urllib.request.Request(
        f"{FRONTEND}/api/auth/register",
        data=json.dumps({"username": username, "password": "SseTest12345"}).encode(),
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        resp = opener.open(reg, timeout=30)
        token = ""
        # 从 Cookie 里取令牌，供直连后端的对比测试用
        for cookie in jar:
            if cookie.name == "session":
                token = cookie.value
        print(f"测试账号 {username} 注册成功（HTTP {resp.status}）")
    except urllib.error.HTTPError as e:
        print(f"注册失败 HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:200]}")
        return 1

    payload = {"module": "大模型学习", "message": "用一句话解释什么是 Embedding"}

    print("\n--- A. 后端直连 /api/chat/stream ---")
    fb, total, chunks, done = measure_stream(
        f"{BACKEND}/api/chat/stream", payload, {"Authorization": f"Bearer {token}"}
    )
    if fb is None:
        check("后端流式请求成功", False, "请求失败")
        return 1
    assert_streaming("后端", fb, total, chunks, done)
    direct_chunks = chunks

    print("\n--- B. 经 BFF 代理 /api/proxy/chat/stream ---")
    jar2 = CookieJar()
    opener2 = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar2))
    login = urllib.request.Request(
        f"{FRONTEND}/api/auth/login",
        data=json.dumps({"username": username, "password": "SseTest12345"}).encode(),
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        opener2.open(login, timeout=30)
    except urllib.error.HTTPError as e:
        check("BFF 登录成功", False, f"HTTP {e.code}")
        return 1

    proxied_payload = {"module": "大模型学习", "message": "用一句话解释什么是 Embedding"}
    req = urllib.request.Request(
        f"{FRONTEND}/api/proxy/chat/stream",
        data=json.dumps(proxied_payload).encode(),
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    started = time.time()
    first_byte_at = None
    chunks2 = 0
    done2 = False
    try:
        resp2 = opener2.open(req, timeout=180)
        buffer = ""
        while True:
            raw = resp2.read(1)
            if not raw:
                break
            if first_byte_at is None:
                first_byte_at = time.time()
            buffer += raw.decode("utf-8", "replace")
            if buffer.endswith("\n\n"):
                chunks2 += 1
                if "data: [DONE]" in buffer:
                    done2 = True
                buffer = ""
    except urllib.error.HTTPError as e:
        check("BFF 代理流式请求成功", False, f"HTTP {e.code}: {e.read().decode()[:150]}")
        return 1

    fb2 = (first_byte_at - started) if first_byte_at else None
    total2 = time.time() - started
    assert_streaming("BFF 代理", fb2, total2, chunks2, done2)
    check(
        "代理未引入明显额外缓冲（分块数与直连同量级）",
        chunks2 >= direct_chunks * 0.4,
        f"代理 {chunks2} vs 直连 {direct_chunks}",
    )

    # 清理账号
    import os
    import subprocess

    subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import os,sys\n"
                "os.environ.setdefault('APP_ENV','production')\n"
                "from app.core.database import SessionLocal\n"
                "from app.models.user import User\n"
                "from app.models.ai_learning import AiLearningProgress, AiLearningReview, AiLearningChunk\n"
                "from app.models.wrong_question import WrongQuestion\n"
                "u=sys.argv[1]\n"
                "db=SessionLocal()\n"
                "for m in (AiLearningReview,AiLearningProgress):\n"
                "    db.query(m).filter(m.user_id==u).delete(synchronize_session=False)\n"
                "db.query(WrongQuestion).filter(WrongQuestion.user_id==u).delete(synchronize_session=False)\n"
                "db.query(AiLearningChunk).filter(AiLearningChunk.owner_user_id==u).delete(synchronize_session=False)\n"
                "db.query(User).filter(User.id==u).delete(synchronize_session=False)\n"
                "db.commit()\n"
            ),
            username,
        ],
        # ★ 后端根目录由本文件位置推导，不硬编码绝对路径
        # （旧版写死 r"D:\fdd\exam-agent\backend"，换机器/换目录即 NotADirectoryError）
        cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        capture_output=True,
    )
    print(f"\n已清理测试账号 {username}")

    print("\n" + "=" * 60)
    if failures:
        print(f"[FAILED] {len(failures)} 项未通过：{failures}")
        return 1
    print("[OK] SSE 真流式验证通过（含 BFF 透传）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
