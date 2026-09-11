"""自定义课程 HTTP 接口测试。

**不调真实模型**（``llm_service`` 被替换成队列桩），数据库指向临时目录，
绝不碰开发库 ``exam_agent.db``。

可独立运行::

    cd backend && python tests/test_custom_learning_api.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

_TMP_DIR = Path(tempfile.mkdtemp(prefix="exam-agent-custom-api-"))
os.environ.setdefault("LLM_API_KEY", "test-key")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DIR.as_posix()}/test.db"
os.environ["APP_ENV"] = "production"

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402  导入即建表
from app.services.llm_service import llm_service  # noqa: E402

_original_chat_completion = llm_service.chat_completion
_original_chat_turn = llm_service.chat_turn
CAPTURED: list[dict] = []
QUEUE: list[str] = []


def _fake_chat_completion(messages, stream=False, temperature=None, module=None):
    CAPTURED.append({"module": module, "messages": messages, "temperature": temperature})
    if not QUEUE:
        raise AssertionError("测试桩没有更多预设输出了，检查 QUEUE 是否给够")
    return QUEUE.pop(0)


def _fake_chat_turn(messages, *, temperature=None, module=None, tools=None):
    CAPTURED.append({"module": module, "messages": messages, "temperature": temperature, "tools": tools})
    return {"role": "assistant", "content": "（测试桩）"}


def _client() -> TestClient:
    llm_service.chat_completion = _fake_chat_completion
    llm_service.chat_turn = _fake_chat_turn
    return TestClient(app)


def _restore() -> None:
    llm_service.chat_completion = _original_chat_completion
    llm_service.chat_turn = _original_chat_turn
    CAPTURED.clear()
    QUEUE.clear()


def _outline_json(total_days: int = 3, quiz_per_day: int = 3, title: str = "Java 零基础入门") -> str:
    days = []
    for day in range(1, total_days + 1):
        days.append(
            {
                "day": day,
                "title": f"第 {day} 天",
                "objectives": [f"目标 {day}A"],
                "focus": f"重点 {day}",
                "gate": f"Day {day} 掌握标准",
                "quiz": [
                    {"q": f"Day{day} 题 {i}", "hint": f"提示 {i}"}
                    for i in range(1, quiz_per_day + 1)
                ],
                "practice": f"Day {day} 动手练习",
            }
        )
    return json.dumps(
        {"title": title, "topic": "Java", "total_days": total_days, "days": days},
        ensure_ascii=False,
    )


def _lesson_md(day: int = 1) -> str:
    return (
        f"# Day {day} · 第 {day} 天\n\n## 今日目标\n- 目标 A\n\n"
        "## 核心讲解\n正文\n\n## 动手练习\n练习\n\n"
        "## 概念小测（3 题）\n1. 题一\n2. 题二\n3. 题三\n\n## 掌握标准\n- 达标\n"
    )


_uid_seq = 0


def _uid() -> str:
    global _uid_seq
    _uid_seq += 1
    return f"api-u{_uid_seq}"


def _generate(client: TestClient, user_id: str, total_days: int = 3, topic: str = "Java"):
    """生成一份课程（自动备好「大纲 + Day1 课文」两次桩输出）。"""
    QUEUE.extend([_outline_json(total_days), _lesson_md(1)])
    return client.post(
        "/api/custom-learning/generate",
        json={"topic": topic, "total_days": total_days, "level": "零基础", "user_id": user_id},
    )


def test_routes_registered() -> None:
    paths = {route.path for route in app.routes}
    for path in (
        "/api/custom-learning/generate",
        "/api/custom-learning/current",
        "/api/custom-learning/list",
        "/api/custom-learning/{curriculum_id}/activate",
        "/api/custom-learning/quiz",
        "/api/custom-learning/practice",
        "/api/custom-learning/advance",
    ):
        assert path in paths, f"缺少路由 {path}"
    assert "/api/learning/current" in paths, "原有 Agent 学习路由必须保留"


def test_generate_then_current_shows_day_one() -> None:
    client = _client()
    uid = _uid()
    try:
        resp = _generate(client, uid)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["current_day"] == 1
        assert body["total_days"] == 3
        assert body["lesson"]["day"] == 1
        assert body["lesson"]["exists"] is True
        assert "# Day 1" in body["lesson"]["content"]

        current = client.get("/api/custom-learning/current", params={"user_id": uid})
        assert current.status_code == 200, current.text
        data = current.json()
        assert data["curriculum_id"] == body["curriculum_id"]
        assert data["current_day"] == 1
        assert "# Day 1" in data["lesson"]["content"]
    finally:
        _restore()


def test_current_without_curriculum_returns_404() -> None:
    client = _client()
    try:
        resp = client.get("/api/custom-learning/current", params={"user_id": _uid()})
        assert resp.status_code == 404, resp.text
        assert "没有自定义课程" in resp.json()["detail"]
    finally:
        _restore()


def test_quiz_rejects_fewer_than_three_answers() -> None:
    client = _client()
    uid = _uid()
    try:
        _generate(client, uid)
        resp = client.post(
            "/api/custom-learning/quiz",
            json={"answers": "只有一句话", "user_id": uid},
        )
        assert resp.status_code == 400, resp.text
        assert "至少作答 3 题" in resp.json()["detail"]
    finally:
        _restore()


def test_advance_with_quiz_only_returns_409_and_keeps_day() -> None:
    client = _client()
    uid = _uid()
    try:
        _generate(client, uid)
        quiz = client.post(
            "/api/custom-learning/quiz", json={"answers": "1. A\n2. B\n3. C", "user_id": uid}
        )
        assert quiz.status_code == 200, quiz.text
        assert quiz.json()["quiz_submitted"] is True
        assert quiz.json()["practice_submitted"] is False

        resp = client.post("/api/custom-learning/advance", json={"user_id": uid})
        assert resp.status_code == 409, resp.text
        detail = resp.json()["detail"]
        assert detail["current_day"] == 1
        assert any("练习" in item for item in detail["missing"])

        current = client.get("/api/custom-learning/current", params={"user_id": uid}).json()
        assert current["current_day"] == 1, "409 后 current_day 不得变化"
    finally:
        _restore()


def test_full_gate_then_advance_moves_to_day_two() -> None:
    client = _client()
    uid = _uid()
    try:
        _generate(client, uid)
        assert client.post(
            "/api/custom-learning/quiz", json={"answers": "1. A\n2. B\n3. C", "user_id": uid}
        ).status_code == 200
        practice = client.post(
            "/api/custom-learning/practice",
            json={"content": "我写了一个 HelloWorld 并跑通了 javac 与 java。", "user_id": uid},
        )
        assert practice.status_code == 200, practice.text
        assert practice.json()["practice_submitted"] is True

        QUEUE.append(_lesson_md(2))  # 翻页懒生成 Day 2 课文
        resp = client.post("/api/custom-learning/advance", json={"user_id": uid})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["advanced"] is True
        assert body["current_day"] == 2
        assert body["completed_days"] == [1]
        assert body["quiz_submitted"] is False
        assert body["practice_submitted"] is False
        assert body["lesson"]["day"] == 2
        assert "# Day 2" in body["lesson"]["content"]

        again = client.get("/api/custom-learning/current", params={"user_id": uid}).json()
        assert again["current_day"] == 2
    finally:
        _restore()


def test_list_and_activate_switch_current() -> None:
    client = _client()
    uid = _uid()
    try:
        first = _generate(client, uid, topic="Java").json()
        second = _generate(client, uid, topic="Python").json()
        assert second["curriculum_id"] != first["curriculum_id"]

        listing = client.get("/api/custom-learning/list", params={"user_id": uid})
        assert listing.status_code == 200, listing.text
        data = listing.json()
        assert data["total"] == 2
        assert sum(1 for i in data["items"] if i["is_active"]) == 1

        switched = client.post(
            f"/api/custom-learning/{first['curriculum_id']}/activate",
            params={"user_id": uid},
        )
        assert switched.status_code == 200, switched.text
        assert switched.json()["is_active"] is True

        current = client.get("/api/custom-learning/current", params={"user_id": uid}).json()
        assert current["curriculum_id"] == first["curriculum_id"]
        assert current["topic"] == "Java"

        missing = client.post(
            "/api/custom-learning/999999/activate", params={"user_id": uid}
        )
        assert missing.status_code == 404, missing.text
    finally:
        _restore()


def test_invalid_payload_rejected_by_schema() -> None:
    client = _client()
    try:
        blank = client.post("/api/custom-learning/generate", json={"topic": "   "})
        assert blank.status_code == 422, blank.text

        too_many = client.post(
            "/api/custom-learning/generate", json={"topic": "Java", "total_days": 30}
        )
        assert too_many.status_code == 422, too_many.text
    finally:
        _restore()


def main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failed: list[str] = []
    for func in tests:
        try:
            func()
        except AssertionError as exc:
            failed.append(f"{func.__name__}: {exc}")
            print(f"FAIL {func.__name__}: {exc}")
        else:
            print(f"PASS {func.__name__}")
    print(f"\n{len(tests) - len(failed)}/{len(tests)} 通过（临时库：{_TMP_DIR}）")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
