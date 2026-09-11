"""
申论专项 Agent
"""

from app.agents.base_agent import BaseAgent
from app.agents.runtime import run_chat_agent

MODULE_NAME = "申论"


class EssayAgent(BaseAgent):
    """申论批改与训练 Agent。"""

    def run(self, user_input: str, context: dict) -> str:
        return run_chat_agent(MODULE_NAME, user_input, context)
