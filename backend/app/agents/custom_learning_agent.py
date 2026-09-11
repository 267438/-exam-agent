"""
自定义课程 Agent：辅导用户自定义课表（如 Java）的当天内容
"""

from app.agents.base_agent import BaseAgent
from app.agents.runtime import run_chat_agent

MODULE_NAME = "自定义课程"


class CustomLearningAgent(BaseAgent):
    """自定义课程辅导 Agent。"""

    def run(self, user_input: str, context: dict) -> str:
        return run_chat_agent(MODULE_NAME, user_input, context)
