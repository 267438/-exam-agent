"""
资料总结专项 Agent（空壳：与 /api/material 对齐，不调用 LLM）
"""

from typing import Generator

from app.agents.base_agent import BaseAgent

_STUB = "资料总结功能开发中，敬请期待。"


class MaterialAgent(BaseAgent):
    """资料总结 Agent。API 与对话入口均返回空壳文案，避免名实不符。"""

    _module_name = "资料总结"

    def run(self, user_input: str, context: dict) -> str:
        return _STUB

    def run_stream(self, user_input: str, context: dict) -> Generator[str, None, None]:
        yield _STUB
