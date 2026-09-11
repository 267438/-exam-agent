"""LLM 服务模块：封装大模型 API 调用。

两项修复（对应学习日 Day 5）：

1. **按任务类型路由采样温度**（``TASK_TEMPERATURE``）。修复前全局 ``0.7``，
   行测解析这类"要稳定"的任务被随机性污染。
2. **最小错误分类**：认证失败 → 401、限流/超时/上游 5xx → 503、其它 → 500。
   API 层据此返回可预期的 HTTP 状态码，不再把 SDK 内部异常原样拼进 ``detail``。
"""

from __future__ import annotations

import logging

import openai
from httpx import Timeout
from openai import OpenAI

from app.core.config import settings

logger = logging.getLogger(__name__)

# 请求超时设置（单位：秒）
REQUEST_TIMEOUT = Timeout(connect=10.0, read=120.0, write=10.0, pool=10.0)

# 按任务类型路由的默认温度：
# 解析/分析类要可复现，压到 0.1~0.3；只有开放对话才允许发散。
TASK_TEMPERATURE: dict[str, float] = {
    "通用": 0.4,
    "行测": 0.2,
    "申论": 0.3,
    "学习计划": 0.2,
    "错题复盘": 0.2,
    "资料总结": 0.1,
    "自定义课程": 0.2,
}

# 模块未登记时的兜底温度
DEFAULT_TEMPERATURE = 0.4


class LLMError(Exception):
    """LLM 调用失败（可预期），由 API 层转成对应 HTTP 状态码。"""

    status_code = 500

    def __init__(self, message: str, *, detail: str = "") -> None:
        super().__init__(message)
        self.public_message = message  # 可以返回给调用方
        self.detail = detail  # 只进日志，不外泄


class LLMAuthError(LLMError):
    """认证失败（key 缺失或无效）。"""

    status_code = 401

    def __init__(self, detail: str = "") -> None:
        super().__init__("模型认证失败，请检查后端 LLM_API_KEY 配置。", detail=detail)


class LLMUnavailableError(LLMError):
    """限流 / 超时 / 上游 5xx —— 稍后重试可能成功。"""

    status_code = 503

    def __init__(self, detail: str = "") -> None:
        super().__init__(
            "模型服务暂时不可用（限流/超时/上游故障），请稍后重试。", detail=detail
        )


def resolve_temperature(module: str | None, temperature: float | None = None) -> float:
    """决定本次调用的温度：显式传入 > 按模块查表 > 兜底。"""
    if temperature is not None:
        return float(temperature)
    if module and module in TASK_TEMPERATURE:
        return TASK_TEMPERATURE[module]
    return DEFAULT_TEMPERATURE


class LLMService:
    """大模型调用服务。"""

    def __init__(self) -> None:
        self._client = OpenAI(
            api_key=settings.llm_api_key,
            base_url=settings.llm_base_url,
            timeout=REQUEST_TIMEOUT,
        )
        self._model = settings.llm_model_name

    def _invoke(
        self,
        messages: list[dict],
        *,
        temperature: float,
        tools: list[dict] | None = None,
    ):
        """调用上游 chat.completions，把 SDK 异常收成 LLMError。"""
        kwargs: dict = {
            "model": self._model,
            "messages": messages,
            "stream": False,
            "temperature": temperature,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        try:
            return self._client.chat.completions.create(**kwargs)
        except openai.AuthenticationError as exc:
            logger.error("LLM 认证失败：%s", exc)
            raise LLMAuthError(str(exc)) from exc
        except (
            openai.RateLimitError,
            openai.APITimeoutError,
            openai.APIConnectionError,
            openai.InternalServerError,
        ) as exc:
            logger.warning("LLM 暂时不可用（%s）：%s", type(exc).__name__, exc)
            raise LLMUnavailableError(str(exc)) from exc
        except openai.APIStatusError as exc:
            status = getattr(exc, "status_code", 0)
            if status in (401, 403):
                logger.error("LLM 认证失败（HTTP %s）：%s", status, exc)
                raise LLMAuthError(str(exc)) from exc
            if status == 429 or status >= 500:
                logger.warning("LLM 暂时不可用（HTTP %s）：%s", status, exc)
                raise LLMUnavailableError(str(exc)) from exc
            logger.exception("LLM 调用失败（HTTP %s）", status)
            raise LLMError("模型调用失败，请查看后端日志。", detail=str(exc)) from exc
        except Exception as exc:  # noqa: BLE001 - 兜底，避免裸异常外泄
            logger.exception("LLM 调用出现未预期错误")
            raise LLMError(
                "模型调用失败，请查看后端日志。",
                detail=f"{type(exc).__name__}: {exc}",
            ) from exc

    def chat_completion(
        self,
        messages: list[dict],
        stream: bool = False,
        temperature: float | None = None,
        module: str | None = None,
    ) -> str:
        """执行对话补全请求（非流式）。

        Args:
            messages: 包含系统提示词、用户消息、助手消息的完整消息列表
            stream: 是否使用流式输出（预留，当前仅支持非流式）
            temperature: 显式采样温度；为 ``None`` 时按 ``module`` 取值
            module: 模块名称，用于查询 ``TASK_TEMPERATURE``

        Returns:
            助手回复文本

        Raises:
            LLMAuthError: 认证失败（对应 HTTP 401）
            LLMUnavailableError: 限流/超时/上游故障（对应 HTTP 503）
            LLMError: 其它调用失败（对应 HTTP 500）
        """
        resolved = resolve_temperature(module, temperature)
        response = self._invoke(messages, temperature=resolved)
        if stream:  # 预留：流式未实现时明确说明，避免静默返回半截结果
            logger.warning("chat_completion 收到 stream=True，但流式输出尚未实现，已按非流式返回")
        return response.choices[0].message.content or ""

    def chat_turn(
        self,
        messages: list[dict],
        *,
        temperature: float | None = None,
        module: str | None = None,
        tools: list[dict] | None = None,
    ) -> dict:
        """一轮对话，可选带 tools。返回可再塞进 messages 的 assistant dict。"""
        resolved = resolve_temperature(module, temperature)
        response = self._invoke(messages, temperature=resolved, tools=tools)
        msg = response.choices[0].message
        payload: dict = {"role": "assistant", "content": msg.content}
        tool_calls = getattr(msg, "tool_calls", None) or []
        if tool_calls:
            if not payload.get("content"):
                payload["content"] = None
            payload["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.function.name,
                        "arguments": tc.function.arguments or "{}",
                    },
                }
                for tc in tool_calls
            ]
        return payload

    def build_messages(
        self,
        system_prompt: str,
        chat_history: list[dict],
    ) -> list[dict]:
        """构建发送给 LLM 的完整消息列表。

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
