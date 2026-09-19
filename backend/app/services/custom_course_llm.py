"""
自定义课程：结构化 LLM 调用与模板渲染。

复用 ``llm_plan_helper.parse_llm_json``（不复制解析器），
并做有限次重试：JSON 解析失败视为「有 error 键」，重试 ``retries`` 次后抛 502。

**为什么走上游 JSON Output（``response_format=json_object``）**：
模型在 JSON 字符串内部顺手写英文双引号（例如把「语义坐标系」加引号强调）是常见行为，
会让字符串提前闭合、整份 JSON 不可解析——裸 ``json.loads`` 对此毫无办法。
2026-09-15 的 Day 5 生成失败即此原因（``Expecting ',' delimiter: line 9 column 62``）。
JSON Output 由上游保证转义正确，比「在解析层猜哪里漏了转义」更可靠。
⚠️ 该模式偶发返回空内容（官方已知问题），由下面的有限次重试兜底。
"""

from __future__ import annotations

import re

from app.services.custom_course_errors import llm_failed
from app.services.llm_plan_helper import parse_llm_json
from app.services.llm_service import llm_service

# {{key}} 占位符（单次匹配，替换结果不再参与后续匹配，天然不递归）
_PLACEHOLDER_RE = re.compile(r"\{\{(\w+)\}\}")

#: 结构化 JSON 生成的输出 token 上限。
#:
#: ★ **必须显式设置**：不传 ``max_tokens`` 时由上游默认值决定，而一天课程
#: （review + 3 个知识点含 Java 代码 + 练习 + 策略 + 3 道题及解析）远超该默认值，
#: 会被**中途截断**成半截 JSON（症状：``Unterminated string starting at: ...``，
#: 2026-09-15 的 Day 5 生成首次尝试即如此）。DeepSeek 官方 JSON Output 文档
#: 也把「合理设置 max_tokens」列为使用前提。
#:
#: 取值 16384：deepseek-flash 最大输出为 384K，该值对「一天课程」有数倍余量，
#: 而 ``max_tokens`` 只是上限、不会因设大而多计费（按实际生成量计费）。
#: ⚠️ 该值放大会拉长单次生成耗时，与 ``llm_service.REQUEST_TIMEOUT.read`` 及
#: ``ai_learning_generation_constants.GENERATING_TIMEOUT_SECONDS`` 属同一套约束，
#: 调整时须按 ADR D23 一并复核三个时钟（含前端轮询与 POST 超时）。
JSON_MAX_TOKENS = 16384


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
    max_tokens: int = JSON_MAX_TOKENS,
) -> dict:
    """
    调用 LLM 并要求返回 JSON；解析失败有限次重试。

    ★ 走上游 JSON Output + 显式 ``max_tokens``（见模块 docstring 与
    ``JSON_MAX_TOKENS`` 的说明），从源头消除「字符串内未转义引号」与
    「输出被截断」两类解析失败。

    ``max_tokens`` 默认 ``JSON_MAX_TOKENS``（生成链路）。判分等短 JSON
    应传入更小上限，**不要**为此抬生成时钟（ADR D23）。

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
            max_tokens=max_tokens,
            json_mode=True,
        )
        last = parse_llm_json(raw)
        if "error" not in last:
            return last
    raise llm_failed(str(last.get("error") or "LLM JSON 解析失败"))
