"""对话里可用的学习进度工具。

Agent 只发起调用；真正写 ``progress.json`` 仍走 ``learning_progress_service``。
计划生成 / 错题分析不要开这些工具。
"""

from __future__ import annotations

import json

from app.services.learning_progress_service import (
    GateNotPassed,
    ProgressError,
    RepoCheckFailed,
    advance_if_ready,
    mark_repo_check,
    submit_quiz,
)

MAX_TOOL_ROUNDS = 4

TOOL_HINT = """【学习进度工具】
你有三个工具，达标动作必须调用工具，不要口头假装已经落盘：
1. submit_quiz：学习者交齐当天至少 3 题小测时调用，参数 answers 为完整作答正文。
2. run_repo_check：学习者要求做仓库验收、或声称命令已跑通时调用。系统会真正执行当天验收命令，不要假装跑过。
3. advance_learning_day：两关都过、学习者要进入下一天时调用。未达标时工具会返回 missing，原样告诉学习者。
不要在小测未交或验收未过时强行翻页。"""

LEARNING_TOOL_SCHEMAS: list[dict] = [
    {
        "type": "function",
        "function": {
            "name": "submit_quiz",
            "description": "提交当天小测作答并落盘。作答应包含至少 3 题。",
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
            "name": "run_repo_check",
            "description": "运行当天仓库验收命令，按退出码更新 repo_check_passed。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "advance_learning_day",
            "description": "两关都过后翻到下一天。未达标返回还缺什么，不改 current_day。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]


def _ok(payload: dict) -> str:
    body = {"ok": True, **payload}
    body.pop("lesson", None)
    return json.dumps(body, ensure_ascii=False)


def execute_learning_tool(name: str, arguments: dict | None) -> str:
    """执行一个学习进度工具，始终返回 JSON 字符串给模型。"""
    args = arguments if isinstance(arguments, dict) else {}
    try:
        if name == "submit_quiz":
            payload = submit_quiz(str(args.get("answers") or ""))
            return _ok(
                {
                    "current_day": payload["current_day"],
                    "quiz_submitted": payload["quiz_submitted"],
                    "repo_check_passed": payload["repo_check_passed"],
                    "status": payload["status"],
                }
            )
        if name == "run_repo_check":
            payload = mark_repo_check()
            return _ok(
                {
                    "current_day": payload["current_day"],
                    "quiz_submitted": payload["quiz_submitted"],
                    "repo_check_passed": payload["repo_check_passed"],
                    "command": payload.get("repo_check_command") or "",
                    "log": payload.get("repo_check_log") or "",
                }
            )
        if name == "advance_learning_day":
            payload = advance_if_ready()
            return _ok(
                {
                    "advanced": True,
                    "current_day": payload["current_day"],
                    "status": payload["status"],
                    "completed_days": payload["completed_days"],
                    "title": (payload.get("lesson") or {}).get("title") or "",
                }
            )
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
    except RepoCheckFailed as exc:
        return json.dumps(
            {
                "ok": False,
                "error": str(exc),
                "current_day": exc.current_day,
                "command": exc.command,
                "returncode": exc.returncode,
                "log": exc.log,
            },
            ensure_ascii=False,
        )
    except ProgressError as exc:
        return json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)
    except Exception as exc:  # noqa: BLE001
        return json.dumps(
            {"ok": False, "error": f"{type(exc).__name__}: {exc}"},
            ensure_ascii=False,
        )
