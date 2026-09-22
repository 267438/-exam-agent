"""
大模型学习专项 Agent：检索增强问答

与其它 Agent 的唯一区别是覆盖 `_build_llm_messages`，在 system prompt 末尾
注入「检索到的笔记段落 + 学习者进度」。注入位置必须最后，见 prompt_service 注释。

★ CHG-010（方案 L7）——数据库访问已从本 Agent 中移除
--------------------------------------------------------
旧实现由 Agent 自己 `SessionLocal()` 开库（或从 `context["db"]` 取），
带来两个问题：
1. 「没有 db」会静默退化成「用一个无身份的会话」，掩盖越权（所有用户都查 default）；
2. 流式场景下，查库发生在**生成器第一次迭代时**，而生成器被 Starlette 的
   `iterate_in_threadpool` 包裹——执行线程与端点/事件循环不一致，
   而 SQLAlchemy `Session` 不保证跨线程安全。

现在：**查库一律由 API 层在端点内完成**，本 Agent 只接收已构建好的 messages。
"""

from typing import Generator

from app.agents.base_agent import BaseAgent
from app.services.llm_service import llm_service


class AiLearningAgent(BaseAgent):
    """大模型学习教练 Agent。

    知识注入通过 `context["knowledge_block"]` 传入（由 API 层查库构建）。
    若未提供知识块，则退化为无检索的普通对话（仍然可用，只是不注入笔记）。
    """

    _module_name = "大模型学习"

    def run(self, user_input: str, context: dict) -> str:
        """非流式执行。"""
        messages = self.build_with_knowledge(user_input, context)
        return llm_service.chat_completion(messages)

    def run_stream(self, user_input: str, context: dict) -> Generator[str, None, None]:
        """
        流式执行。

        ⚠️ 本方法在生成器被迭代时才会构建 messages。由于 messages 完全来自
        `context`（无 DB 访问），这不会触及数据库，因此是安全的。
        """
        messages = self.build_with_knowledge(user_input, context)
        yield from llm_service.chat_completion_stream(messages)

    # ==================== 内部 ====================

    def build_with_knowledge(self, user_input: str, context: dict) -> list[dict]:
        """
        构造带知识注入的消息列表（**纯内存操作，不访问数据库**）。

        Returns:
            发送给 LLM 的完整消息列表
        """
        module = context.get("module", self._module_name)
        stage = context.get("stage")
        history = context.get("history", [])
        knowledge_block = context.get("knowledge_block", "")
        display_name = context.get("display_name") if isinstance(context.get("display_name"), str) else ""

        system_prompt = self._build_prompt(module, stage, knowledge_block, display_name)
        messages = llm_service.build_messages(system_prompt, history)
        messages.append({"role": "user", "content": user_input})
        return messages

    @staticmethod
    def _build_prompt(
        module: str,
        stage: str | None,
        knowledge_block: str,
        display_name: str = "",
    ) -> str:
        """组装 system prompt（知识块最后追加）。"""
        from app.services.prompt_service import build_system_prompt

        return build_system_prompt(
            module=module,
            stage=stage,
            knowledge_block=knowledge_block,
            display_name=display_name,
        )
