"""
学习计划专项 Agent
"""

from app.agents.base_agent import BaseAgent
from app.services.llm_service import llm_service


class PlanningAgent(BaseAgent):
    """学习计划制定 Agent。"""

    _module_name = "学习计划"

    def run(self, user_input: str, context: dict) -> str:
        messages = self._build_llm_messages(user_input, context)
        return llm_service.chat_completion(messages)
"""
学习计划专项 Agent
"""

from app.agents.base_agent import BaseAgent
from app.services.llm_service import llm_service
from app.services.prompt_service import build_system_prompt


class PlanningAgent(BaseAgent):
    """学习计划制定 Agent。"""

    def run(self, user_input: str, context: dict) -> str:
        stage = context.get("stage")
        history = context.get("history", [])

        system_prompt = build_system_prompt(module="学习计划", stage=stage)
        messages = llm_service.build_messages(system_prompt, history)
        messages.append({"role": "user", "content": user_input})

        return llm_service.chat_completion(messages)
