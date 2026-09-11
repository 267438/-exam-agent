"""共用 Agent 运行时。

六份专项 Agent **唯一**的消息构建与 LLM 调用路径都在这里。
新增专项 Agent 时不要再复制这段逻辑：只加一行模块名常量即可。

职责边界（刻意保持很窄）：

1. 从 ``context`` 取 ``stage`` / ``history`` / ``profile`` / ``injected_notes``
   / ``enable_learning_tools`` / ``enable_custom_learning_tools``
2. 调 ``build_system_prompt(module, stage, profile, injected_notes)``
3. 调 ``llm_service.build_messages`` + ``chat_completion`` 或带工具的 ``chat_turn``
4. 返回文本

**不做**：不碰数据库（分层约束）、不写 Prompt 正文、不做业务判定。
写 ``progress.json`` 只通过学习进度工具转给 ``learning_progress_service``；
写自定义课程进度只通过 custom_ 前缀工具转给 ``custom_curriculum_service``。
"""

from __future__ import annotations

import json

from app.agents.custom_learning_tools import (
    CUSTOM_LEARNING_TOOL_SCHEMAS,
    CUSTOM_TOOL_HINT,
    execute_custom_learning_tool,
)
from app.agents.learning_tools import (
    LEARNING_TOOL_SCHEMAS,
    MAX_TOOL_ROUNDS,
    TOOL_HINT,
    execute_learning_tool,
)
from app.services.llm_service import llm_service
from app.services.prompt_service import build_system_prompt


def run_chat_agent(module: str, user_input: str, context: dict | None = None) -> str:
    """按模块跑一轮对话，返回助手回复文本。

    Args:
        module: 模块名称（同时决定采样温度，见 ``TASK_TEMPERATURE``）
        user_input: 本轮用户输入
        context: 上下文，可含 ``stage`` / ``history`` / ``profile`` / ``injected_notes``
            / ``enable_learning_tools``

    Returns:
        助手回复文本

    Raises:
        LLMError: 由 ``llm_service`` 抛出的可预期调用错误（含 401 / 503 / 500 分类）
    """
    ctx = context or {}
    history = ctx.get("history") or []
    notes = list(ctx.get("injected_notes") or [])
    enable_tools = bool(ctx.get("enable_learning_tools"))
    enable_custom = bool(ctx.get("enable_custom_learning_tools"))
    user_id = str(ctx.get("user_id") or "default")
    if enable_tools:
        notes.append(TOOL_HINT)
    if enable_custom:
        notes.append(CUSTOM_TOOL_HINT)

    system_prompt = build_system_prompt(
        module=module,
        stage=ctx.get("stage"),
        profile=ctx.get("profile"),
        injected_notes=notes,
    )

    messages = llm_service.build_messages(system_prompt, history)
    messages.append({"role": "user", "content": user_input})

    tools: list[dict] = []
    if enable_tools:
        tools.extend(LEARNING_TOOL_SCHEMAS)
    if enable_custom:
        tools.extend(CUSTOM_LEARNING_TOOL_SCHEMAS)
    if not tools:
        return llm_service.chat_completion(messages, module=module)
    return _run_with_tools(messages, module, tools, user_id)


def _run_with_tools(
    messages: list[dict],
    module: str,
    tools: list[dict],
    user_id: str = "default",
) -> str:
    """最多若干轮工具调用，最终返回模型文本。

    两组工具并存：仓库 Agent 课的三工具 + 自定义课程的三工具（``custom_`` 前缀）。
    """
    for _ in range(MAX_TOOL_ROUNDS):
        turn = llm_service.chat_turn(messages, module=module, tools=tools)
        tool_calls = turn.get("tool_calls") or []
        if not tool_calls:
            return turn.get("content") or ""
        messages.append(turn)
        for call in tool_calls:
            fn = call.get("function") or {}
            raw = fn.get("arguments") or "{}"
            try:
                arguments = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                arguments = {}
            if not isinstance(arguments, dict):
                arguments = {}
            result = _dispatch_tool(fn.get("name") or "", arguments, user_id)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.get("id") or "",
                    "content": result,
                }
            )
    return "工具调用次数过多。请根据工具返回的结果直接告诉学习者下一步，或再试一次。"


_CUSTOM_TOOL_NAMES = {item["function"]["name"] for item in CUSTOM_LEARNING_TOOL_SCHEMAS}


def _dispatch_tool(name: str, arguments: dict, user_id: str) -> str:
    """按工具名集合分发给对应的工具组。

    注意不要用 ``startswith("custom_")`` 判断：``submit_custom_quiz`` 并不以
    ``custom_`` 开头，只有 ``advance_custom_day`` 才是 —— 按前缀分发会漏掉两个工具。
    """
    if name in _CUSTOM_TOOL_NAMES:
        return execute_custom_learning_tool(name, arguments, user_id=user_id)
    return execute_learning_tool(name, arguments)
