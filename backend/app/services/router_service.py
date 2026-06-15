"""
路由服务：封装模块到 Agent 的映射，避免 API 层写大量 if/else
"""

from app.agents.orchestrator_agent import orchestrator
from app.core.config import settings


def route_chat(
    module: str,
    stage: str | None,
    user_input: str,
    history: list[dict],
) -> str:
    """
    将聊天请求路由到对应的 Agent 处理。

    Args:
        module: 模块名称
        stage: 备考阶段
        user_input: 用户输入
        history: 历史消息列表

    Returns:
        助手回复文本
    """
    # 裁剪历史消息，不超过最大轮次
    max_messages = settings.max_history_turns * 2
    trimmed_history = history[-max_messages:] if len(history) > max_messages else history

    context = {
        "module": module,
        "stage": stage,
        "history": trimmed_history,
    }

    return orchestrator.dispatch(module, user_input, context)
