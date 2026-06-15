"""
Agent 基类：定义专项 Agent 的统一行为接口
"""

from abc import ABC, abstractmethod


class BaseAgent(ABC):
    """专项 Agent 基类。"""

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
