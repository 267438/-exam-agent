"""
自定义课程：结构化 LLM 调用与模板渲染。

复用 ``llm_plan_helper.parse_llm_json``（不复制解析器），
并做有限次重试：JSON 解析失败视为「有 error 键」，重试 ``retries`` 次后抛 502。
"""

from __future__ import annotations

import re

from app.services.custom_course_errors import llm_failed
from app.services.llm_plan_helper import parse_llm_json
from app.services.llm_service import llm_service

# {{key}} 占位符（单次匹配，替换结果不再参与后续匹配，天然不递归）
_PLACEHOLDER_RE = re.compile(r"\{\{(\w+)\}\}")


def render(template: str, mapping: dict[str, object]) -> str:
    """
    渲染 ``{{key}}`` 占位符。

    单次正则替换：插入值中若含 ``{{...}}`` **不会**被再次展开（不递归）。
    未提供映射的占位符原样保留，便于排查漏填。
    """
    return _PLACEHOLDER_RE.sub(
        lambda m: str(mapping.get(m.group(1), m.group(0))), template
    )


def complete_json(
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.3,
    retries: int = 1,
) -> dict:
    """
    调用 LLM 并要求返回 JSON；解析失败有限次重试。

    Raises:
        ``CustomCourseError``（502）：重试后仍无法解析出合法 JSON。
    """
    last: dict = {}
    for _ in range(retries + 1):
        raw = llm_service.chat_completion(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=temperature,
        )
        last = parse_llm_json(raw)
        if "error" not in last:
            return last
    raise llm_failed(str(last.get("error") or "LLM JSON 解析失败"))
