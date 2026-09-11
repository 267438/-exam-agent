"""
资料总结专项 Agent
"""

from app.agents.base_agent import BaseAgent
from app.agents.runtime import run_chat_agent

MODULE_NAME = "资料总结"


class MaterialAgent(BaseAgent):
    """资料总结 Agent。"""

    def run(self, user_input: str, context: dict) -> str:
        return run_chat_agent(MODULE_NAME, user_input, context)
