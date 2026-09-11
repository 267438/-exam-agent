"""共用 Agent 运行时。

六份专项 Agent **唯一**的消息构建与 LLM 调用路径都在这里。
新增专项 Agent 时不要再复制这段逻辑：只加一行模块名常量即可。

职责边界（刻意保持很窄）：

1. 从 ``context`` 取 ``stage`` / ``history`` / ``profile`` / ``injected_notes``
2. 调 ``build_system_prompt(module, stage, profile, injected_notes)``
3. 调 ``llm_service.build_messages`` + ``llm_service.chat_completion``
4. 返回文本

**不做**：不碰数据库（分层约束）、不写 Prompt 正文、不做业务判定。
"""

from __future__ import annotations

from app.services.llm_service import llm_service
from app.services.prompt_service import build_system_prompt


def run_chat_agent(module: str, user_input: str, context: dict | None = None) -> str:
    """按模块跑一轮对话，返回助手回复文本。

    Args:
        module: 模块名称（同时决定采样温度，见 ``TASK_TEMPERATURE``）
        user_input: 本轮用户输入
        context: 上下文，可含 ``stage`` / ``history`` / ``profile`` / ``injected_notes``

    Returns:
        助手回复文本

    Raises:
        LLMError: 由 ``llm_service`` 抛出的可预期调用错误（含 401 / 503 / 500 分类）
    """
    ctx = context or {}
    history = ctx.get("history") or []

    system_prompt = build_system_prompt(
        module=module,
        stage=ctx.get("stage"),
        profile=ctx.get("profile"),
        injected_notes=ctx.get("injected_notes") or [],
    )

    messages = llm_service.build_messages(system_prompt, history)
    messages.append({"role": "user", "content": user_input})

    return llm_service.chat_completion(messages, module=module)
