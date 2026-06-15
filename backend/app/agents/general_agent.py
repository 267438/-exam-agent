"""
通用 Agent：处理未指定专项模块的对话
"""

from app.agents.base_agent import BaseAgent
from app.services.llm_service import llm_service
from app.services.prompt_service import build_system_prompt


class GeneralAgent(BaseAgent):
    """通用对话 Agent。"""

    def run(self, user_input: str, context: dict) -> str:
        module = context.get("module", "通用")
        stage = context.get("stage")
        history = context.get("history", [])

        system_prompt = build_system_prompt(module=module, stage=stage)
        messages = llm_service.build_messages(system_prompt, history)
        messages.append({"role": "user", "content": user_input})

        return llm_service.chat_completion(messages)
