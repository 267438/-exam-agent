"""
LLM 调用工具：封装 Prompt 模板渲染和 JSON 响应解析
"""

import json
import logging
import re
from datetime import date

from app.prompts.profile_plan_review_prompt import PROFILE_PLAN_REVIEW_PROMPT_TEMPLATE
from app.services.llm_service import llm_service

logger = logging.getLogger(__name__)


def render_prompt(
    user_profile: dict,
    exam_goal: dict,
    recent_performance: dict,
    wrong_questions: list[dict],
    user_request: str,
    current_date: str = "",
) -> str:
    """
    将输入数据填充到 PROFILE_PLAN_REVIEW_PROMPT_TEMPLATE 中，返回完整提示词。

    Args:
        user_profile: 已有用户画像字典
        exam_goal: 备考目标
        recent_performance: 近期学习表现
        wrong_questions: 错题列表
        user_request: 用户本次自然语言请求
        current_date: 当前日期字符串，默认今天

    Returns:
        填充变量后的完整系统提示词
    """
    if not current_date:
        current_date = date.today().isoformat()

    prompt = PROFILE_PLAN_REVIEW_PROMPT_TEMPLATE
    prompt = prompt.replace("{{current_date}}", current_date)
    prompt = prompt.replace("{{user_profile}}", json.dumps(user_profile, ensure_ascii=False, default=str))
    prompt = prompt.replace("{{exam_goal}}", json.dumps(exam_goal, ensure_ascii=False, default=str))
    prompt = prompt.replace("{{recent_performance}}", json.dumps(recent_performance, ensure_ascii=False, default=str))
    prompt = prompt.replace("{{wrong_questions}}", json.dumps(wrong_questions, ensure_ascii=False, default=str))
    prompt = prompt.replace("{{user_request}}", user_request)

    return prompt


def call_llm_for_plan_review(
    user_profile: dict,
    exam_goal: dict,
    recent_performance: dict,
    wrong_questions: list[dict],
    user_request: str,
    current_date: str = "",
) -> dict:
    """
    调用 LLM 获取画像+计划+复盘的完整 JSON 输出。

    Args:
        user_profile: 已有用户画像
        exam_goal: 备考目标
        recent_performance: 近期表现
        wrong_questions: 错题列表
        user_request: 用户请求
        current_date: 当前日期

    Returns:
        LLM 输出的 JSON 字典；解析失败时返回包含 error 字段的字典
    """
    system_prompt = render_prompt(
        user_profile=user_profile,
        exam_goal=exam_goal,
        recent_performance=recent_performance,
        wrong_questions=wrong_questions,
        user_request=user_request,
        current_date=current_date,
    )

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_request},
    ]

    raw_text = llm_service.chat_completion(messages, temperature=0.4)
    return parse_llm_json(raw_text)


def parse_llm_json(raw_text: str) -> dict:
    """
    解析 LLM 返回的 JSON 文本，容错处理 Markdown 代码块等噪声。

    Args:
        raw_text: LLM 原始返回文本

    Returns:
        解析后的字典；解析失败时返回 {"error": "描述", "raw": "原始文本"}
    """
    if not raw_text or not raw_text.strip():
        return {"error": "LLM 返回为空", "raw": ""}

    text = raw_text.strip()

    # 去除 Markdown 代码块包裹（```json ... ``` 或 ``` ... ```）
    code_block_match = re.search(r"```(?:json)?\s*\n?([\s\S]*?)\n?```", text)
    if code_block_match:
        text = code_block_match.group(1).strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        logger.warning("LLM 返回的 JSON 解析失败: %s，原始内容: %s", e, text[:500])
        return {"error": f"JSON 解析失败: {e}", "raw": text}
