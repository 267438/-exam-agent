"""
行测专项 Agent
"""

from app.agents.base_agent import BaseAgent
from app.services.llm_service import llm_service


class PracticeAgent(BaseAgent):
    """行测题目解析 Agent。"""

    _module_name = "行测"

    def run(self, user_input: str, context: dict) -> str:
        messages = self._build_llm_messages(user_input, context)
        return llm_service.chat_completion(messages)
