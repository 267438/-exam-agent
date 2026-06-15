"""
行测专项 Agent
"""

from app.agents.base_agent import BaseAgent
from app.services.llm_service import llm_service
from app.services.prompt_service import build_system_prompt


class PracticeAgent(BaseAgent):
    """行测题目解析 Agent。"""

    def run(self, user_input: str, context: dict) -> str:
        stage = context.get("stage")
        history = context.get("history", [])

        system_prompt = build_system_prompt(module="行测", stage=stage)
        messages = llm_service.build_messages(system_prompt, history)
        messages.append({"role": "user", "content": user_input})

        return llm_service.chat_completion(messages)
