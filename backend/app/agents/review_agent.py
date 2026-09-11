"""
错题复盘专项 Agent
"""

from app.agents.base_agent import BaseAgent
from app.agents.runtime import run_chat_agent

MODULE_NAME = "错题复盘"


class ReviewAgent(BaseAgent):
    """错题复盘 Agent。"""

    def run(self, user_input: str, context: dict) -> str:
        return run_chat_agent(MODULE_NAME, user_input, context)
