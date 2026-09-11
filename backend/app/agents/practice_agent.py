"""
行测专项 Agent
"""

from app.agents.base_agent import BaseAgent
from app.agents.runtime import run_chat_agent

MODULE_NAME = "行测"


class PracticeAgent(BaseAgent):
    """行测题目解析 Agent。"""

    def run(self, user_input: str, context: dict) -> str:
        return run_chat_agent(MODULE_NAME, user_input, context)
