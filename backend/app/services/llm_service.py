"""
LLM 服务模块：封装大模型 API 调用
"""

from typing import Generator

from openai import OpenAI
from httpx import Timeout

from app.core.config import settings

# 请求超时设置（单位：秒）
REQUEST_TIMEOUT = Timeout(connect=10.0, read=120.0, write=10.0, pool=10.0)


class LLMService:
    """大模型调用服务。"""

    def __init__(self) -> None:
        self._client = OpenAI(
            api_key=settings.llm_api_key,
            base_url=settings.llm_base_url,
            timeout=REQUEST_TIMEOUT,
        )
        self._model = settings.llm_model_name

    def chat_completion(
        self,
        messages: list[dict],
        stream: bool = False,
        temperature: float = 0.7,
    ) -> str:
        """
        执行对话补全请求（非流式）。

        Args:
            messages: 包含系统提示词、用户消息、助手消息的完整消息列表
            stream: 是否使用流式输出（预留，第一阶段仅支持非流式）
            temperature: 采样温度

        Returns:
            助手回复文本
        """
        response = self._client.chat.completions.create(
            model=self._model,
            messages=messages,
            stream=False,
            temperature=temperature,
        )
        return response.choices[0].message.content or ""

    def chat_completion_stream(
        self,
        messages: list[dict],
        temperature: float = 0.7,
    ) -> Generator[str, None, None]:
        """
        执行对话补全请求（流式），逐块返回文本片段。

        Args:
            messages: 包含系统提示词、用户消息、助手消息的完整消息列表
            temperature: 采样温度

        Yields:
            文本片段字符串
        """
        stream = self._client.chat.completions.create(
            model=self._model,
            messages=messages,
            stream=True,
            temperature=temperature,
        )
        for chunk in stream:
            delta = chunk.choices[0].delta.content
            if delta:
                yield delta

    def build_messages(
        self,
        system_prompt: str,
        chat_history: list[dict],
    ) -> list[dict]:
        """
        构建发送给 LLM 的完整消息列表。

        Args:
            system_prompt: 系统提示词
            chat_history: 当前会话的聊天历史

        Returns:
            完整的消息列表
        """
        messages: list[dict] = [{"role": "system", "content": system_prompt}]
        for msg in chat_history:
            if msg.get("role") != "system":
                messages.append({"role": msg["role"], "content": msg["content"]})
        return messages


# 全局 LLM 服务单例
llm_service = LLMService()
