"""Prompt 组装服务：根据模块、阶段与学习者档案构建最终系统提示词。

拼装顺序（刻意固定）：

    公共 prompt → 模块 prompt → 模块指令 → 阶段指令 → 【学习者档案】 → 注入笔记

越靠后的内容对模型的影响越强，所以**档案与历史记录放在最后** ——
它们需要覆盖模块 prompt 里的通用话术（例如模块 prompt 让模型「只问最关键的一个问题」，
但档案里已经有答案时就不该再问）。
"""

from __future__ import annotations

from app.prompts.common_prompt import get_common_prompt
from app.prompts.practice_prompt import PRACTICE_PROMPT, PRACTICE_MODULE_INSTRUCTION
from app.prompts.essay_prompt import ESSAY_PROMPT, ESSAY_MODULE_INSTRUCTION
from app.prompts.planning_prompt import PLANNING_PROMPT, PLANNING_MODULE_INSTRUCTION
from app.prompts.review_prompt import REVIEW_PROMPT, REVIEW_MODULE_INSTRUCTION
from app.prompts.material_prompt import MATERIAL_PROMPT, MATERIAL_MODULE_INSTRUCTION
from app.prompts.custom_learning_prompt import (
    CUSTOM_LEARNING_PROMPT,
    CUSTOM_LEARNING_MODULE_INSTRUCTION,
)

# 模块到 Prompt 内容的映射
_MODULE_PROMPTS: dict[str, tuple[str, str]] = {
    "行测": (PRACTICE_PROMPT, PRACTICE_MODULE_INSTRUCTION),
    "申论": (ESSAY_PROMPT, ESSAY_MODULE_INSTRUCTION),
    "学习计划": (PLANNING_PROMPT, PLANNING_MODULE_INSTRUCTION),
    "错题复盘": (REVIEW_PROMPT, REVIEW_MODULE_INSTRUCTION),
    "资料总结": (MATERIAL_PROMPT, MATERIAL_MODULE_INSTRUCTION),
    "自定义课程": (CUSTOM_LEARNING_PROMPT, CUSTOM_LEARNING_MODULE_INSTRUCTION),
}

# 没有档案时必须说清楚「不知道」，禁止假装记得历史备考信息
NO_PROFILE_BLOCK = """【学习者档案】
当前没有持久化档案。只能根据本轮对话回答，**不要假装记得**历史备考信息
（如目标考试、目标地区、薄弱模块、已完成任务）。需要这些信息时，只问最关键的一个问题。"""

# 档案字段 → 中文标签（顺序即展示顺序）
_PROFILE_LABELS: list[tuple[str, str]] = [
    ("name", "姓名"),
    ("target_exam", "目标考试"),
    ("target_region", "目标地区/岗位方向"),
    ("current_stage", "当前阶段"),
    ("daily_study_hours", "每日可学习时长"),
    ("exam_countdown_days", "距考试"),
    ("weak_modules", "薄弱模块"),
]


def _as_dict(profile) -> dict:
    """把 schema / dict / ORM 对象统一成 dict；无法识别时返回空 dict。"""
    if profile is None:
        return {}
    if isinstance(profile, dict):
        return dict(profile)
    if hasattr(profile, "model_dump"):
        return profile.model_dump()
    if hasattr(profile, "to_dict"):
        return profile.to_dict()
    return {}


def build_profile_block(profile) -> str:
    """渲染【学习者档案】段；无有效字段时返回「没有持久化档案」提示。"""
    data = _as_dict(profile)
    lines: list[str] = []
    for key, label in _PROFILE_LABELS:
        value = data.get(key)
        if value in (None, "", []):
            continue
        if key == "weak_modules":
            value = "、".join(str(i) for i in value)
        elif key == "daily_study_hours":
            value = f"{value} 小时"
        elif key == "exam_countdown_days":
            value = f"{value} 天"
        lines.append(f"- {label}：{value}")

    if not lines:
        return NO_PROFILE_BLOCK

    lines.append("以上是已持久化的档案事实，直接使用，不要重复询问；档案未提供的字段不要臆测。")
    return "【学习者档案】\n" + "\n".join(lines)


def build_system_prompt(
    module: str = "通用",
    stage: str | None = None,
    profile=None,
    injected_notes: list[str] | None = None,
) -> str:
    """
    根据模块、阶段、档案构建最终系统提示词。

    Args:
        module: 对话模块名称，如 "通用"、"行测"、"申论" 等
        stage: 备考阶段，如 "基础学习"、"强化刷题" 等（可选）
        profile: 学习者档案（schema / dict 均可，可选）
        injected_notes: 额外注入的段落（如最近计划摘要、近期错因），追加在最后

    Returns:
        完整的系统提示词
    """
    parts = [get_common_prompt()]

    # 添加模块专项 Prompt
    if module in _MODULE_PROMPTS:
        module_prompt, module_instruction = _MODULE_PROMPTS[module]
        parts.append(module_prompt)
        parts.append(f"【当前模块指令】\n{module_instruction}")

    # 添加阶段指令（预留扩展）
    if stage:
        stage_hint = '【当前备考阶段】\n胡小冬当前处于"' + stage + '"阶段，请据此调整回答侧重点。'
        parts.append(stage_hint)

    # 学习者档案：放在模块 prompt 之后，且**始终**追加（无档案时也要声明不知道）
    parts.append(build_profile_block(profile))

    # 历史记录类注入（最近计划 / 近期错因），放在最末
    for note in injected_notes or []:
        if note and note.strip():
            parts.append(note.strip())

    return "\n\n".join(parts)
