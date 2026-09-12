"""
自定义课程问答 Agent：只负责流式问答。

分层约定：
- **不碰数据库**：``context`` 由 API 层在关闭 Session 前构建为纯 dict；
- 不使用考公 / 大模型学习 prompt，走独立的 ``ASK_PROMPT``。
"""

from __future__ import annotations

from typing import Generator

from app.prompts.custom_course_ask_prompt import ASK_PROMPT
from app.services.custom_course_llm import render
from app.services.llm_service import llm_service

_CONTEXT_KEYS = (
    "title",
    "source_mode",
    "current_day",
    "total_days",
    "outline_titles",
    "knowledge_block",
)


class CustomCourseAgent:
    """自定义课程答疑 Agent。"""

    def run_stream(self, user_input: str, context: dict) -> Generator[str, None, None]:
        """流式回答学习者提问。"""
        messages = self._messages(user_input, context)
        yield from llm_service.chat_completion_stream(messages, temperature=0.3)

    def _messages(self, user_input: str, context: dict) -> list[dict]:
        """组装消息；``context`` 全为已序列化字段，无 ORM 对象。"""
        system = render(
            ASK_PROMPT,
            {key: str(context.get(key, "")) for key in _CONTEXT_KEYS},
        )
        return [
            {"role": "system", "content": system},
            {"role": "user", "content": user_input},
        ]
