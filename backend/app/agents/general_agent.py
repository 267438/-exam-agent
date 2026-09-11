"""
通用 Agent：处理未指定专项模块的对话
"""

from app.agents.base_agent import BaseAgent
from app.agents.runtime import run_chat_agent

MODULE_NAME = "通用"


class GeneralAgent(BaseAgent):
    """通用对话 Agent。"""

    def run(self, user_input: str, context: dict) -> str:
        return run_chat_agent(MODULE_NAME, user_input, context)
