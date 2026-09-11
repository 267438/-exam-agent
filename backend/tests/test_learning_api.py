"""学习进度 API：学完当天必须在同一轮返回并展示下一天。

不调真实模型。进度目录指向临时文件夹，绝不改仓库里的 ``docs/ai-learning/progress.json``。

可独立运行::

    cd backend && python tests/test_learning_api.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

_TMP_DIR = Path(tempfile.mkdtemp(prefix="exam-agent-learning-api-"))
os.environ.setdefault("LLM_API_KEY", "test-key")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DIR.as_posix()}/test.db"

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.services.llm_service import llm_service  # noqa: E402

_original_chat_completion = llm_service.chat_completion
_original_chat_turn = llm_service.chat_turn
CAPTURED: list[dict] = []

DAY3_PROGRESS = {
    "track": "exam-agent-repair",
    "current_day": 3,
    "status": "in_progress",
    "completed_days": [1, 2],
    "quiz_submitted": False,
    "repo_check_passed": False,
    "next_artifact": "",
    "updated_at": "2026-09-10",
}


def _fake_chat_completion(messages, stream=False, temperature=None, module=None):
    CAPTURED.append({"module": module, "messages": messages, "temperature": temperature})
    return "（学习进度测试桩）"


def _fake_chat_turn(messages, *, temperature=None, module=None, tools=None):
    CAPTURED.append(
        {"module": module, "messages": messages, "temperature": temperature, "tools": tools}
    )
    return {"role": "assistant", "content": "（学习进度测试桩）"}


def _client() -> TestClient:
    llm_service.chat_completion = _fake_chat_completion
    llm_service.chat_turn = _fake_chat_turn
    return TestClient(app)


def _restore() -> None:
    llm_service.chat_completion = _original_chat_completion
    llm_service.chat_turn = _original_chat_turn


@contextmanager
def isolated_learning_docs(progress: dict, files: dict[str, str]):
    """把 LEARNING_DOCS_DIR 指到临时目录，测完还原。"""
    docs = Path(tempfile.mkdtemp(prefix="learning-docs-")) / "ai-learning"
    docs.mkdir(parents=True)
    (docs / "progress.json").write_text(
        json.dumps(progress, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    for name, text in files.items():
        (docs / name).write_text(text, encoding="utf-8")
    old = os.environ.get("LEARNING_DOCS_DIR")
    os.environ["LEARNING_DOCS_DIR"] = str(docs)
    try:
        yield docs
    finally:
        if old is None:
            os.environ.pop("LEARNING_DOCS_DIR", None)
        else:
            os.environ["LEARNING_DOCS_DIR"] = old


def test_get_current_returns_day3_not_next() -> None:
    with isolated_learning_docs(
        DAY3_PROGRESS,
        {"ai-learning-day03.md": "# Day 3 课文\n第三天正文\n"},
    ):
        client = _client()
        try:
            resp = client.get("/api/learning/current")
            assert resp.status_code == 200, resp.text
            data = resp.json()
            assert data["current_day"] == 3
            assert data["lesson"]["day"] == 3
            assert "第三天正文" in data["lesson"]["content"]
        finally:
            _restore()


def test_advance_blocked_without_quiz() -> None:
    with isolated_learning_docs(
        DAY3_PROGRESS,
        {"ai-learning-day03.md": "# Day 3 课文\n第三天正文\n"},
    ) as docs:
        client = _client()
        try:
            resp = client.post("/api/learning/advance", json={})
            assert resp.status_code == 409, resp.text
            detail = resp.json()["detail"]
            assert detail["current_day"] == 3
            assert any("quiz" in item for item in detail["missing"])
            progress = json.loads((docs / "progress.json").read_text(encoding="utf-8"))
            assert progress["current_day"] == 3
        finally:
            _restore()


def test_complete_day3_returns_and_displays_day4() -> None:
    """交小测 + 仓库验收 + 翻页：响应和再次 GET 都必须是 Day 4。"""
    with isolated_learning_docs(
        DAY3_PROGRESS,
        {"ai-learning-day03.md": "# Day 3 课文\n第三天正文\n"},
    ) as docs:
        client = _client()
        try:
            quiz = client.post("/api/learning/quiz", json={"answers": "1. B\n2. A\n3. 终止保险"})
            assert quiz.status_code == 200, quiz.text
            assert quiz.json()["quiz_submitted"] is True
            assert quiz.json()["current_day"] == 3

            check = client.post("/api/learning/repo-check", json={"passed": True})
            assert check.status_code == 200, check.text
            assert check.json()["repo_check_passed"] is True

            advanced = client.post("/api/learning/advance", json={})
            assert advanced.status_code == 200, advanced.text
            body = advanced.json()
            assert body["advanced"] is True
            assert body["current_day"] == 4
            assert body["status"] == "in_progress"
            assert 3 in body["completed_days"]
            assert body["lesson"]["day"] == 4
            assert body["lesson"]["exists"] is True
            assert "第三天正文" not in body["lesson"]["content"]
            assert "掌握门槛" in body["lesson"]["content"]

            day04 = docs / "ai-learning-day04.md"
            assert day04.exists()

            again = client.get("/api/learning/current")
            assert again.status_code == 200, again.text
            second = again.json()
            assert second["current_day"] == 4
            assert second["lesson"]["day"] == 4
            assert "第三天正文" not in second["lesson"]["content"]
        finally:
            _restore()


def test_chat_injects_current_learning_day() -> None:
    with isolated_learning_docs(
        DAY3_PROGRESS,
        {"ai-learning-day03.md": "# Day 3 课文\n第三天正文\n"},
    ):
        client = _client()
        try:
            CAPTURED.clear()
            resp = client.post(
                "/api/chat",
                json={"module": "通用", "message": "今天学什么", "history": []},
            )
            assert resp.status_code == 200, resp.text
            system = CAPTURED[-1]["messages"][0]["content"]
            assert "【当前 Agent 学习课】" in system
            assert "Day 3" in system
            assert "submit_quiz" in system
            # 没有自定义课程时：不得注入自定义课指针，也不得暴露 custom_ 工具
            assert "【当前自定义课程】" not in system
            tools = CAPTURED[-1]["tools"] or []
            names = {t["function"]["name"] for t in tools}
            assert "submit_custom_quiz" not in names
            assert "advance_custom_day" not in names
        finally:
            _restore()


def test_chat_injects_custom_curriculum_pointer_and_tools() -> None:
    """存在激活自定义课程时：Agent 课指针仍在，自定义课指针并列注入，两组工具都暴露。"""
    from app.core.database import SessionLocal  # noqa: E402
    from app.schemas.custom_learning_schema import CustomGenerateRequest  # noqa: E402
    from app.services import custom_curriculum_service as ccs  # noqa: E402

    outline = json.dumps(
        {
            "title": "Java 零基础入门",
            "topic": "Java",
            "total_days": 3,
            "days": [
                {
                    "day": day,
                    "title": f"第 {day} 天",
                    "objectives": ["目标 A"],
                    "focus": "重点",
                    "gate": "掌握标准",
                    "quiz": [{"q": f"题{i}", "hint": "提示"} for i in (1, 2, 3)],
                    "practice": "动手练习",
                }
                for day in (1, 2, 3)
            ],
        },
        ensure_ascii=False,
    )
    lesson = "# Day 1 · 第 1 天\n\n## 核心讲解\nHello World\n"

    with isolated_learning_docs(
        DAY3_PROGRESS,
        {"ai-learning-day03.md": "# Day 3 课文\n第三天正文\n"},
    ):
        # 造一份激活的自定义课程（大纲 + Day1 课文两次桩输出）
        def _generate_stub(messages, stream=False, temperature=None, module=None):
            system = messages[0]["content"]
            return outline if "JSON 对象" in system else lesson

        llm_service.chat_completion = _generate_stub
        try:
            with SessionLocal() as db:
                ccs.generate(
                    db,
                    CustomGenerateRequest(topic="Java", total_days=3, user_id="default"),
                )
        finally:
            llm_service.chat_completion = _fake_chat_completion

        client = _client()
        try:
            CAPTURED.clear()
            resp = client.post(
                "/api/chat",
                json={"module": "通用", "message": "今天学什么", "history": []},
            )
            assert resp.status_code == 200, resp.text
            system = CAPTURED[-1]["messages"][0]["content"]
            # 两个课指针必须**同时**在（文案前缀不同，避免模型搞混两套课表）
            assert "【当前 Agent 学习课】" in system
            assert "【当前自定义课程】" in system
            assert "Java 零基础入门" in system
            assert "Day 1" in system
            assert "Day 3" in system

            tools = CAPTURED[-1]["tools"] or []
            names = {t["function"]["name"] for t in tools}
            assert {"submit_quiz", "run_repo_check", "advance_learning_day"} <= names
            assert {
                "submit_custom_quiz",
                "submit_custom_practice",
                "advance_custom_day",
            } <= names

            # 在「自定义课程」模块里提问：必须带专项模块指令（考公约束让路）
            CAPTURED.clear()
            resp = client.post(
                "/api/chat",
                json={"module": "自定义课程", "message": "讲解一下今天的内容", "history": []},
            )
            assert resp.status_code == 200, resp.text
            system = CAPTURED[-1]["messages"][0]["content"]
            assert "考公约束在本模块" in system, "自定义课程模块应带专项指令"
            assert CAPTURED[-1]["module"] == "自定义课程"
            # 对话工具真的能落库：交小测 + 交练习 + 翻页
            def _tool_turn(messages, *, temperature=None, module=None, tools=None):
                _tool_turn.step += 1
                if _tool_turn.step == 1:
                    return {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call_custom_quiz",
                                "type": "function",
                                "function": {
                                    "name": "submit_custom_quiz",
                                    "arguments": json.dumps(
                                        {"answers": "1. A\n2. B\n3. C"}, ensure_ascii=False
                                    ),
                                },
                            }
                        ],
                    }
                if _tool_turn.step == 2:
                    return {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call_custom_practice",
                                "type": "function",
                                "function": {
                                    "name": "submit_custom_practice",
                                    "arguments": json.dumps(
                                        {"content": "我写了 HelloWorld 并跑通了。"},
                                        ensure_ascii=False,
                                    ),
                                },
                            }
                        ],
                    }
                if _tool_turn.step == 3:
                    return {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "id": "call_custom_advance",
                                "type": "function",
                                "function": {"name": "advance_custom_day", "arguments": "{}"},
                            }
                        ],
                    }
                return {"role": "assistant", "content": "已进入 Day 2"}

            _tool_turn.step = 0
            llm_service.chat_turn = _tool_turn
            try:
                CAPTURED.clear()
                resp = client.post(
                    "/api/chat",
                    json={"module": "自定义课程", "message": "我完成了，进入下一天", "history": []},
                )
                assert resp.status_code == 200, resp.text
                assert "已进入 Day 2" in resp.json()["reply"]
            finally:
                llm_service.chat_turn = _fake_chat_turn

            with SessionLocal() as db:
                current = ccs.get_current(db, "default")
            assert current["current_day"] == 2, "对话工具应真的推进了自定义课程"
            assert current["completed_days"] == [1]
        finally:
            _restore()


def test_chat_injects_learning_day_for_practice_module() -> None:
    with isolated_learning_docs(
        DAY3_PROGRESS,
        {"ai-learning-day03.md": "# Day 3 课文\n第三天正文\n"},
    ):
        client = _client()
        try:
            CAPTURED.clear()
            resp = client.post(
                "/api/chat",
                json={"module": "行测", "message": "今天学什么", "history": []},
            )
            assert resp.status_code == 200, resp.text
            system = CAPTURED[-1]["messages"][0]["content"]
            assert "【当前 Agent 学习课】" in system
            assert "Day 3" in system
        finally:
            _restore()


def test_quiz_rejects_short_answers() -> None:
    with isolated_learning_docs(
        DAY3_PROGRESS,
        {"ai-learning-day03.md": "# Day 3 课文\n第三天正文\n"},
    ):
        client = _client()
        try:
            resp = client.post("/api/learning/quiz", json={"answers": "随便写一句"})
            assert resp.status_code == 400, resp.text
        finally:
            _restore()


def test_allow_quiz_only_rejected_when_not_day4() -> None:
    with isolated_learning_docs(
        DAY3_PROGRESS,
        {"ai-learning-day03.md": "# Day 3 课文\n第三天正文\n"},
    ):
        client = _client()
        try:
            client.post("/api/learning/quiz", json={"answers": "1. B\n2. A\n3. 终止保险"})
            resp = client.post("/api/learning/advance", json={"allow_quiz_only": True})
            assert resp.status_code == 400, resp.text
            assert "Day 4" in resp.text
        finally:
            _restore()


def test_chat_tool_submits_quiz() -> None:
    with isolated_learning_docs(
        DAY3_PROGRESS,
        {"ai-learning-day03.md": "# Day 3 课文\n第三天正文\n"},
    ) as docs:
        client = _client()
        calls = {"n": 0}

        def _tool_turn(messages, *, temperature=None, module=None, tools=None):
            calls["n"] += 1
            if calls["n"] == 1:
                return {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "call_quiz",
                            "type": "function",
                            "function": {
                                "name": "submit_quiz",
                                "arguments": json.dumps(
                                    {"answers": "1. B\n2. A\n3. 终止条件"},
                                    ensure_ascii=False,
                                ),
                            },
                        }
                    ],
                }
            return {"role": "assistant", "content": "小测已经落盘"}

        llm_service.chat_turn = _tool_turn
        try:
            resp = client.post(
                "/api/chat",
                json={"module": "通用", "message": "小测：1. B 2. A 3. 终止条件", "history": []},
            )
            assert resp.status_code == 200, resp.text
            assert "小测已经落盘" in resp.json()["reply"]
            progress = json.loads((docs / "progress.json").read_text(encoding="utf-8"))
            assert progress["quiz_submitted"] is True
            assert progress["current_day"] == 3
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
    print(f"\n{len(tests) - len(failed)}/{len(tests)} 通过")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
