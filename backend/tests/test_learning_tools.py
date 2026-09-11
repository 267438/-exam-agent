"""学习进度 / 自定义课程工具：不调模型，只测分发与 JSON 错误形状。

数据库指向临时目录（必须在导入 app 之前设置），绝不碰开发库 ``exam_agent.db``。
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

_TMP_DIR = Path(tempfile.mkdtemp(prefix="exam-agent-tools-"))
os.environ.setdefault("LLM_API_KEY", "test-key")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DIR.as_posix()}/tools.db"
os.environ["APP_ENV"] = "production"

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.agents.custom_learning_tools import (  # noqa: E402
    CUSTOM_LEARNING_TOOL_SCHEMAS,
    execute_custom_learning_tool,
)
from app.agents.learning_tools import execute_learning_tool  # noqa: E402
from app.core.database import SessionLocal, create_tables  # noqa: E402
from app.repositories.custom_curriculum_repository import CustomCurriculumRepository  # noqa: E402
from app.services.llm_service import llm_service  # noqa: E402

create_tables()

# 翻页会懒生成下一天课文 —— 打桩，绝不打真实 API
_original_chat_completion = llm_service.chat_completion
llm_service.chat_completion = (
    lambda messages, stream=False, temperature=None, module=None: (
        "# Day N · 课文\n\n## 核心讲解\n（工具测试桩）\n"
    )
)

_QUIZ = [{"q": f"题{i}", "hint": "提示"} for i in (1, 2, 3)]


def _make_curriculum(user_id: str) -> int:
    """直接经仓储层造一份 3 天课表（不调模型）。"""
    with SessionLocal() as db:
        row = CustomCurriculumRepository(db).create_with_days(
            user_id,
            {
                "topic": "Java",
                "title": "Java 零基础入门",
                "level": "零基础",
                "total_days": 3,
            },
            [
                {
                    "day": day,
                    "title": f"第 {day} 天",
                    "focus": "重点",
                    "gate": "掌握标准",
                    "objectives": ["目标 A"],
                    "quiz": _QUIZ,
                    "practice": "动手练习",
                }
                for day in (1, 2, 3)
            ],
        )
        return row.id


def test_unknown_tool_returns_error_json() -> None:
    raw = execute_learning_tool("not_a_tool", {})
    body = json.loads(raw)
    assert body["ok"] is False
    assert "未知工具" in body["error"]


def test_custom_tool_schemas_have_unique_names() -> None:
    """两组工具的命名不得冲突；自定义工具一律 custom_ 前缀。"""
    a_names = {item["function"]["name"] for item in CUSTOM_LEARNING_TOOL_SCHEMAS}
    assert a_names == {"submit_custom_quiz", "submit_custom_practice", "advance_custom_day"}


def test_custom_unknown_tool_returns_error_json() -> None:
    body = json.loads(execute_custom_learning_tool("not_a_tool", {}))
    assert body["ok"] is False
    assert "未知工具" in body["error"]


def test_custom_tools_missing_curriculum() -> None:
    """没有课程时，三个工具都必须温和报错，而不是抛异常。"""
    for name, args in (
        ("submit_custom_quiz", {"answers": "1. A\n2. B\n3. C"}),
        ("submit_custom_practice", {"content": "练习正文足够长"}),
        ("advance_custom_day", {}),
    ):
        body = json.loads(execute_custom_learning_tool(name, args, user_id="nobody"))
        assert body["ok"] is False, f"{name} 应失败"
        assert "error" in body


def test_custom_quiz_tool_persists() -> None:
    curriculum_id = _make_curriculum("tool-user-a")
    body = json.loads(
        execute_custom_learning_tool(
            "submit_custom_quiz", {"answers": "1. A\n2. B\n3. C"}, user_id="tool-user-a"
        )
    )
    assert body["ok"] is True
    assert body["current_day"] == 1
    assert body["quiz_submitted"] is True
    assert body["practice_submitted"] is False
    assert "lesson" not in body, "工具返回不应携带课文正文"

    with SessionLocal() as db:
        day_row = CustomCurriculumRepository(db).get_day(curriculum_id, 1)
    assert "1. A" in day_row.quiz_answers, "作答留痕必须落库"


def test_custom_practice_and_advance_tool() -> None:
    _make_curriculum("tool-user-b")

    short = json.loads(
        execute_custom_learning_tool(
            "submit_custom_practice", {"content": "太短"}, user_id="tool-user-b"
        )
    )
    assert short["ok"] is False
    assert "太短" in short["error"]

    blocked = json.loads(
        execute_custom_learning_tool("advance_custom_day", {}, user_id="tool-user-b")
    )
    assert blocked["ok"] is False
    assert len(blocked["missing"]) == 2
    assert blocked["current_day"] == 1

    practice = json.loads(
        execute_custom_learning_tool(
            "submit_custom_practice",
            {"content": "我写了 HelloWorld 并跑通了 javac 与 java。"},
            user_id="tool-user-b",
        )
    )
    assert practice["ok"] is True
    assert practice["practice_submitted"] is True

    # 只交了练习还不够，小测未交仍应拦住
    still_blocked = json.loads(
        execute_custom_learning_tool("advance_custom_day", {}, user_id="tool-user-b")
    )
    assert still_blocked["ok"] is False
    assert still_blocked["missing"] == ["小测未提交（quiz_submitted=false）"]

    quiz = json.loads(
        execute_custom_learning_tool(
            "submit_custom_quiz", {"answers": "1. A\n2. B\n3. C"}, user_id="tool-user-b"
        )
    )
    assert quiz["ok"] is True

    advanced = json.loads(
        execute_custom_learning_tool("advance_custom_day", {}, user_id="tool-user-b")
    )
    assert advanced["ok"] is True
    assert advanced["advanced"] is True
    assert advanced["current_day"] == 2
    assert advanced["completed_days"] == [1]
    assert advanced["quiz_submitted"] is False, "翻页后新一天两关应归零"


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
