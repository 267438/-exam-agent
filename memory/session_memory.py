"""
会话记忆模块：管理 Streamlit 当前会话中的聊天记录
"""

from typing import TypedDict


class Message(TypedDict):
    """聊天消息结构"""
    role: str   # "user" | "assistant" | "system"
    content: str


def get_chat_history(session_state, max_turns: int = 20) -> list[Message]:
    """
    从 Streamlit session_state 中获取聊天历史。
    max_turns: 保留最近多少轮对话（一轮 = user + assistant）
    """
    if "messages" not in session_state:
        session_state.messages = []

    # 只返回最近 max_turns 轮（每轮 2 条消息）
    max_messages = max_turns * 2
    return session_state.messages[-max_messages:] if len(session_state.messages) > max_messages else session_state.messages


def add_message(session_state, role: str, content: str) -> None:
    """
    向 session_state 中添加一条消息。
    """
    if "messages" not in session_state:
        session_state.messages = []
    session_state.messages.append({"role": role, "content": content})


def clear_history(session_state) -> None:
    """
    清空当前会话的所有聊天记录。
    """
    session_state.messages = []


def get_display_messages(session_state) -> list[Message]:
    """
    获取用于页面展示的消息列表（不包含 system 消息）。
    """
    return [msg for msg in get_chat_history(session_state) if msg.get("role") != "system"]
