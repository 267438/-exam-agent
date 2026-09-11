"""
通用 Agent：处理未指定专项模块的对话
"""

from app.agents.base_agent import BaseAgent
from app.services.llm_service import llm_service
from app.services.prompt_service import build_system_prompt


class GeneralAgent(BaseAgent):
    """通用对话 Agent。"""

    def run(self, user_input: str, context: dict) -> str:
        messages = self._build_llm_messages(user_input, context)
        return llm_service.chat_completion(messages)
