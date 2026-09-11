"""
会话记忆模块：管理后端会话中的聊天记录
"""


def trim_history(history: list[dict], max_turns: int = 20) -> list[dict]:
    """
    裁剪聊天历史，保留最近 N 轮对话。

    Args:
        history: 完整聊天历史
        max_turns: 保留最近多少轮对话（一轮 = user + assistant）

    Returns:
        裁剪后的历史列表
    """
    max_messages = max_turns * 2
    if len(history) > max_messages:
        return history[-max_messages:]
    return history
