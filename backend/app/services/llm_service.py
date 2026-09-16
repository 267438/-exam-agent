"""
LLM 服务模块：封装大模型 API 调用
"""

from typing import Generator

from openai import NOT_GIVEN, OpenAI
from httpx import Timeout

from app.core.config import settings

# 请求超时设置（单位：秒）
REQUEST_TIMEOUT = Timeout(connect=10.0, read=120.0, write=10.0, pool=10.0)


class LLMService:
    """大模型调用服务。"""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        model_name: str | None = None,
        timeout: Timeout | None = None,
        max_retries: int | None = None,
    ) -> None:
        """
        构造 LLM 客户端；各参数均可选，缺省时回落全局配置。

        ★ 判断**必须**用 ``is None`` 而不是 ``or``：空字符串是 falsy，
        用 ``or`` 会把「显式传入的空串」静默替换成主模型配置——
        而审查服务正是靠「显式传入独立厂商配置」来避免主模型自评，
        回落一旦发生，用户会以为在做异源交叉验证，实际是自评。
        同理 ``timeout`` 也用 ``is None``，允许显式传入 0 之类"非默认"值。

        Args:
            api_key: 覆盖 API 密钥；None 时用 ``settings.llm_api_key``。
            base_url: 覆盖接口基地址；None 时用 ``settings.llm_base_url``。
            model_name: 覆盖模型名；None 时用 ``settings.llm_model_name``。
            timeout: 覆盖 httpx 超时；None 时用模块级 ``REQUEST_TIMEOUT``。
            max_retries: 覆盖 SDK 的自动重试次数。None 时**不传**该参数，
                保持 openai SDK 默认（当前版本为 2）——既有调用链行为零变化；
                显式传 0 可关掉「超时/5xx 后静默重发整次请求」的行为，
                让重试策略完全由调用方掌控（审查链路就是这么做）。
        """
        client_kwargs: dict = {
            "api_key": settings.llm_api_key if api_key is None else api_key,
            "base_url": settings.llm_base_url if base_url is None else base_url,
            "timeout": REQUEST_TIMEOUT if timeout is None else timeout,
        }
        if max_retries is not None:
            client_kwargs["max_retries"] = max_retries
        self._client = OpenAI(**client_kwargs)
        self._model = settings.llm_model_name if model_name is None else model_name

    def chat_completion(
        self,
        messages: list[dict],
        stream: bool = False,
        temperature: float = 0.7,
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> str:
        """
        执行对话补全请求（非流式）。

        Args:
            messages: 包含系统提示词、用户消息、助手消息的完整消息列表
            stream: 是否使用流式输出（预留，第一阶段仅支持非流式）
            temperature: 采样温度。⚠️ deepseek-flash 默认开启思考模式，
                该模式下 `temperature` 会被上游静默忽略（不报错也不生效）
            max_tokens: 输出 token 上限。为 None 时**不透传**该参数，
                由上游默认值决定——内容较长时会被中途截断（JSON 截断后无法解析）。
                需要长结构化输出（如整天的课程 JSON）时必须显式给足
            json_mode: 是否启用上游 JSON Output（`response_format=json_object`）。
                启用后由上游保证返回合法 JSON（无需自行转义），
                但要求 prompt 中出现 "json" 字样并给出格式示例，否则行为未定义

        Returns:
            助手回复文本
        """
        # 两个新参数默认 NOT_GIVEN：不传时请求体与本方法改造前**完全一致**，
        # 从而保证其余既有调用点（对话/行测/申论/判分等）行为零变化。
        response = self._client.chat.completions.create(
            model=self._model,
            messages=messages,
            stream=False,
            temperature=temperature,
            max_tokens=max_tokens if max_tokens is not None else NOT_GIVEN,
            response_format={"type": "json_object"} if json_mode else NOT_GIVEN,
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
