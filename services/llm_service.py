"""
LLM 服务模块：封装 LLM API 调用，避免页面层直接调用模型
"""

from openai import OpenAI
from httpx import Timeout
from utils.config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL_NAME
from memory.session_memory import Message


# 请求超时设置（单位：秒）
REQUEST_TIMEOUT = Timeout(connect=10.0, read=120.0, write=10.0, pool=10.0)


def _get_client() -> OpenAI:
    """创建 OpenAI 客户端实例"""
    return OpenAI(
        api_key=LLM_API_KEY,
        base_url=LLM_BASE_URL,
        timeout=REQUEST_TIMEOUT,
    )


def chat_completion(
    messages: list[Message],
    stream: bool = True,
) -> any:
    """
    调用 LLM 完成对话。

    Args:
        messages: 包含系统提示词、用户消息、助手消息的完整消息列表
        stream: 是否使用流式输出（默认 True，适配 Streamlit）

    Returns:
        如果 stream=True，返回生成器；否则返回完整响应字符串
    """
    client = _get_client()

    if stream:
        return client.chat.completions.create(
            model=LLM_MODEL_NAME,
            messages=messages,
            stream=True,
            temperature=0.7,
        )
    else:
        response = client.chat.completions.create(
            model=LLM_MODEL_NAME,
            messages=messages,
            stream=False,
            temperature=0.7,
        )
        return response.choices[0].message.content


def build_messages(
    system_prompt: str,
    chat_history: list[Message],
) -> list[Message]:
    """
    构建发送给 LLM 的完整消息列表。

    Args:
        system_prompt: 系统提示词
        chat_history: 当前会话的聊天历史

    Returns:
        完整的消息列表
    """
    messages: list[Message] = [{"role": "system", "content": system_prompt}]
    # 过滤掉之前的 system 消息，避免重复
    for msg in chat_history:
        if msg.get("role") != "system":
            messages.append({"role": msg["role"], "content": msg["content"]})
    return messages
