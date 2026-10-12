"""
结构化 JSON 生成的请求体契约单测（纯单测，不联网、不碰数据库）。

背景：2026-09-15 「生成 Day 5」失败有两个根因——
① 模型在 JSON 字符串内部写了未转义的英文双引号（``Expecting ',' delimiter``）；
② 未显式传 ``max_tokens``，长内容被中途截断（``Unterminated string``）。
修复是让 ``custom_course_llm.complete_json`` 走上游 JSON Output 并显式设输出上限。

本测试用 ``httpx.MockTransport`` 接管 HTTP 层，断言**真实序列化后的请求体**：
1. ``complete_json`` 发出的请求**必须**带 ``response_format=json_object`` 与 ``max_tokens``；
2. 普通 ``chat_completion``（对话等调用点）发出的请求**必须不带**这两个字段——
   否则就是把 JSON 模式/输出上限泄漏给无关链路。
   （断言的是网线上的报文，而非 SDK 入参对象，因此不依赖 ``NOT_GIVEN`` 的实现细节。）
   判分已改走 ``complete_json``，不再属于「普通 chat_completion」。

运行：
    cd backend && python tests/test_llm_json_mode.py
"""

from __future__ import annotations

import json
import os
import sys

import httpx

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_DIR)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

from openai import OpenAI  # noqa: E402

from app.services.custom_course_llm import (  # noqa: E402
    JSON_MAX_TOKENS,
    complete_json,
)
from app.services.llm_service import llm_service  # noqa: E402

failures: list[str] = []


def check(name: str, condition, expected=None, actual=None) -> None:
    """记录一条断言结果。"""
    if condition:
        print(f"  [PASS] {name}")
    else:
        detail = "" if expected is None else f" 期望={expected!r} 实际={actual!r}"
        print(f"  [FAIL] {name}{detail}")
        failures.append(name)


def install_capture_client(content: str) -> list[dict]:
    """把 llm_service 的客户端换成「记录请求体 + 返回固定回复」的假客户端。

    用 MockTransport 拦在 HTTP 层，因此捕获到的是真正会被发出去的报文。
    非流式响应体结构对齐 OpenAI Chat Completions。

    Args:
        content: 假响应里 ``choices[0].message.content`` 的文本。

    Returns:
        捕获列表，每次请求追加一个已反序列化的请求体字典。
    """
    bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-test",
                "object": "chat.completion",
                "created": 0,
                "model": "deepseek-flash",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": content},
                        "finish_reason": "stop",
                    }
                ],
            },
        )

    llm_service._client = OpenAI(  # type: ignore[assignment]
        api_key="test-key",
        base_url="https://api.deepseek.com",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    return bodies


def main() -> int:
    original_client = llm_service._client
    try:
        print("1) complete_json 必须带上游 JSON Output 与显式 max_tokens")
        bodies = install_capture_client('{"ok": true}')
        parsed = complete_json("系统 prompt（要求输出 JSON）", "请生成第 5 天")
        body = bodies[-1]
        check("解析结果正确", parsed == {"ok": True}, {"ok": True}, parsed)
        check(
            "response_format=json_object",
            body.get("response_format") == {"type": "json_object"},
            {"type": "json_object"},
            body.get("response_format"),
        )
        check(
            "max_tokens=JSON_MAX_TOKENS",
            body.get("max_tokens") == JSON_MAX_TOKENS,
            JSON_MAX_TOKENS,
            body.get("max_tokens"),
        )
        check("temperature 仍然透传", body.get("temperature") == 0.3, 0.3, body.get("temperature"))
        check("仍为非流式", body.get("stream") is False, False, body.get("stream"))

        print("1b) complete_json 可覆盖 max_tokens（判分用更小上限）")
        bodies = install_capture_client('{"ok": true}')
        complete_json("系统 prompt", "判分", max_tokens=4096, temperature=0.1)
        body = bodies[-1]
        check("覆盖后的 max_tokens", body.get("max_tokens") == 4096, 4096, body.get("max_tokens"))
        check(
            "覆盖后仍是 json_object",
            body.get("response_format") == {"type": "json_object"},
        )

        print("2) 普通 chat_completion 不得被 JSON 模式/输出上限污染")
        bodies = install_capture_client("普通回复")
        reply = llm_service.chat_completion(
            [{"role": "user", "content": "你好"}], temperature=0.7
        )
        body = bodies[-1]
        check("返回文本正确", reply == "普通回复", "普通回复", reply)
        check("请求体不含 response_format", "response_format" not in body)
        check("请求体不含 max_tokens", "max_tokens" not in body)

        print("3) 显式传参时可单独启用（回退路径可用）")
        bodies = install_capture_client('{"ok": true}')
        llm_service.chat_completion(
            [{"role": "user", "content": "hi"}], max_tokens=4096, json_mode=True
        )
        body = bodies[-1]
        check("max_tokens 透传", body.get("max_tokens") == 4096, 4096, body.get("max_tokens"))
        check(
            "response_format 透传",
            body.get("response_format") == {"type": "json_object"},
            {"type": "json_object"},
            body.get("response_format"),
        )

        print("4) 流式请求必须带 include_usage（CHG-033）")
        bodies = []

        def stream_handler(request: httpx.Request) -> httpx.Response:
            bodies.append(json.loads(request.content.decode("utf-8")))
            payload = json.dumps(
                {
                    "id": "chatcmpl-stream",
                    "object": "chat.completion.chunk",
                    "created": 0,
                    "model": "deepseek-flash",
                    "choices": [
                        {"index": 0, "delta": {"content": "hi"}, "finish_reason": None}
                    ],
                }
            )
            usage_payload = json.dumps(
                {
                    "id": "chatcmpl-stream",
                    "object": "chat.completion.chunk",
                    "created": 0,
                    "model": "deepseek-flash",
                    "choices": [],
                    "usage": {
                        "prompt_tokens": 1,
                        "completion_tokens": 1,
                        "total_tokens": 2,
                    },
                }
            )
            body = f"data: {payload}\n\ndata: {usage_payload}\n\ndata: [DONE]\n\n"
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                content=body.encode("utf-8"),
            )

        llm_service._client = OpenAI(  # type: ignore[assignment]
            api_key="test-key",
            base_url="https://api.deepseek.com",
            http_client=httpx.Client(transport=httpx.MockTransport(stream_handler)),
        )
        pieces = list(llm_service.chat_completion_stream([{"role": "user", "content": "hi"}]))
        body = bodies[-1]
        check("流式仍能吐出文本", pieces == ["hi"], ["hi"], pieces)
        check("stream=True", body.get("stream") is True, True, body.get("stream"))
        check(
            "stream_options.include_usage",
            body.get("stream_options") == {"include_usage": True},
            {"include_usage": True},
            body.get("stream_options"),
        )
    finally:
        llm_service._client = original_client  # type: ignore[assignment]

    print()
    if failures:
        print(f"失败 {len(failures)} 项：{failures}")
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
