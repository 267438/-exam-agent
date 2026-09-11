"""
资料总结专项 Agent
"""

from app.agents.base_agent import BaseAgent
from app.services.llm_service import llm_service


class MaterialAgent(BaseAgent):
    """资料总结 Agent。"""

    _module_name = "资料总结"

    def run(self, user_input: str, context: dict) -> str:
        messages = self._build_llm_messages(user_input, context)
        return llm_service.chat_completion(messages)
"""
资料总结专项 Agent
"""

from app.agents.base_agent import BaseAgent
from app.services.llm_service import llm_service
from app.services.prompt_service import build_system_prompt


class MaterialAgent(BaseAgent):
    """资料总结 Agent。"""

    def run(self, user_input: str, context: dict) -> str:
        stage = context.get("stage")
        history = context.get("history", [])

        system_prompt = build_system_prompt(module="资料总结", stage=stage)
        messages = llm_service.build_messages(system_prompt, history)
        messages.append({"role": "user", "content": user_input})

        return llm_service.chat_completion(messages)
