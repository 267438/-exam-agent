"""
Agent 基类：定义专项 Agent 的统一行为接口
"""

from abc import ABC, abstractmethod
from typing import Generator

from app.services.llm_service import llm_service
from app.services.prompt_service import build_system_prompt


class BaseAgent(ABC):
    """专项 Agent 基类。子类需指定 _module_name 属性。"""

    # 子类需覆盖此属性，指定对应模块名称
    _module_name: str = "通用"

    @abstractmethod
    def run(self, user_input: str, context: dict) -> str:
        """
        执行专项任务并返回结果。

        Args:
            user_input: 用户输入文本
            context: 上下文信息，包含 history、module、stage 等

        Returns:
            助手回复文本
        """
        raise NotImplementedError

    def _build_llm_messages(self, user_input: str, context: dict) -> list[dict]:
        """
        构建发送给 LLM 的完整消息列表（内部共用方法）。

        Args:
            user_input: 用户输入文本
            context: 上下文信息

        Returns:
            完整的消息列表
        """
        module = context.get("module", self._module_name)
        stage = context.get("stage")
        history = context.get("history", [])
        display_name = context.get("display_name") if isinstance(context.get("display_name"), str) else ""

        system_prompt = build_system_prompt(
            module=module,
            stage=stage,
            display_name=display_name,
        )
        messages = llm_service.build_messages(system_prompt, history)
        messages.append({"role": "user", "content": user_input})
        return messages

    def run_stream(self, user_input: str, context: dict) -> Generator[str, None, None]:
        """
        执行专项任务并以流式方式返回结果。
        基于 _build_llm_messages 构建消息后调用 LLM 流式接口。

        Args:
            user_input: 用户输入文本
            context: 上下文信息

        Yields:
            文本片段字符串
        """
        messages = self._build_llm_messages(user_input, context)
        yield from llm_service.chat_completion_stream(messages)
