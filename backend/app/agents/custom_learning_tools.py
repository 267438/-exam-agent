"""对话里可用的**自定义课程**工具（与 ``learning_tools`` 的仓库 Agent 课工具并存）。

命名强制 ``custom_`` 前缀，避免模型把两套课的工具混用：
仓库 Agent 课 → ``submit_quiz`` / ``run_repo_check`` / ``advance_learning_day``；
自定义课程   → ``submit_custom_quiz`` / ``submit_custom_practice`` / ``advance_custom_day``。

Agent 只发起调用；真正写库走 ``custom_curriculum_service``，本层不写 SQL。
工具内部自行开关 ``SessionLocal()``（与 A 组工具「自管文件句柄」对称，runtime 不传 db）。
"""

from __future__ import annotations

import json

from app.core.database import SessionLocal
from app.services.custom_curriculum_service import (
    CurriculumNotFound,
    GateNotPassed,
    ProgressError,
    advance_if_ready,
    submit_practice,
    submit_quiz,
)

CUSTOM_TOOL_HINT = """【自定义课程工具】
学习者正在上一门**自定义课程**（科目由课程表决定，不是仓库 Agent 课）。
仓库 Agent 课用 submit_quiz / run_repo_check / advance_learning_day；
自定义课程**只能**用下面三个 custom_ 前缀工具，两套不要混用：
1. submit_custom_quiz：学习者交齐当天自定义课至少 3 题小测时调用，参数 answers 为完整作答正文。
2. submit_custom_practice：学习者交当天练习时调用，参数 content 为练习正文（至少 10 个字）。
3. advance_custom_day：两关都过、学习者要进入下一天时调用。未达标时工具会返回 missing，原样告诉学习者。
进度动作必须调用工具，不要口头假装已经落盘；两关未齐时不要强行翻页。"""

CUSTOM_LEARNING_TOOL_SCHEMAS: list[dict] = [
    {
        "type": "function",
        "function": {
            "name": "submit_custom_quiz",
            "description": "提交当前自定义课程当天的小测作答并落库。作答应包含至少 3 题。",
            "parameters": {
                "type": "object",
                "properties": {
                    "answers": {
                        "type": "string",
                        "description": "至少 3 题的作答正文，建议用 1. 2. 3. 编号",
                    }
                },
                "required": ["answers"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "submit_custom_practice",
            "description": "提交当前自定义课程当天的练习文本并落库（至少 10 个字）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "content": {
                        "type": "string",
                        "description": "练习正文：实际写了什么、跑出了什么结果",
                    }
                },
                "required": ["content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "advance_custom_day",
            "description": "自定义课程两关都过后翻到下一天。未达标返回还缺什么，不改 current_day。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]


def _ok(payload: dict) -> str:
    body = {"ok": True, **payload}
    body.pop("lesson", None)
    return json.dumps(body, ensure_ascii=False)


def _brief(payload: dict) -> dict:
    """从进度响应里挑给模型看的字段。"""
    return {
        "topic": payload.get("topic") or "",
        "title": payload.get("title") or "",
        "current_day": payload.get("current_day"),
        "quiz_submitted": payload.get("quiz_submitted"),
        "practice_submitted": payload.get("practice_submitted"),
        "status": payload.get("status"),
        "completed_days": payload.get("completed_days"),
    }


def execute_custom_learning_tool(
    name: str,
    arguments: dict | None,
    user_id: str = "default",
) -> str:
    """执行一个自定义课程工具，始终返回 JSON 字符串给模型。"""
    args = arguments if isinstance(arguments, dict) else {}
    try:
        if name == "submit_custom_quiz":
            with SessionLocal() as db:
                payload = submit_quiz(db, user_id, str(args.get("answers") or ""))
            return _ok(_brief(payload))
        if name == "submit_custom_practice":
            with SessionLocal() as db:
                payload = submit_practice(db, user_id, str(args.get("content") or ""))
            return _ok(_brief(payload))
        if name == "advance_custom_day":
            with SessionLocal() as db:
                payload = advance_if_ready(db, user_id)
            return _ok({"advanced": True, **_brief(payload)})
        return json.dumps({"ok": False, "error": f"未知工具：{name}"}, ensure_ascii=False)
    except GateNotPassed as exc:
        return json.dumps(
            {
                "ok": False,
                "error": str(exc),
                "missing": exc.missing,
                "current_day": exc.current_day,
            },
            ensure_ascii=False,
        )
    except CurriculumNotFound as exc:
        return json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)
    except ProgressError as exc:
        return json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)
    except Exception as exc:  # noqa: BLE001
        return json.dumps(
            {"ok": False, "error": f"{type(exc).__name__}: {exc}"},
            ensure_ascii=False,
        )
