"""
Prompt 组装服务：根据模块与阶段构建最终系统提示词
"""

from app.prompts.common_prompt import get_common_prompt
from app.prompts.practice_prompt import PRACTICE_PROMPT, PRACTICE_MODULE_INSTRUCTION
from app.prompts.essay_prompt import ESSAY_PROMPT, ESSAY_MODULE_INSTRUCTION
from app.prompts.planning_prompt import PLANNING_PROMPT, PLANNING_MODULE_INSTRUCTION
from app.prompts.review_prompt import REVIEW_PROMPT, REVIEW_MODULE_INSTRUCTION
from app.prompts.material_prompt import MATERIAL_PROMPT, MATERIAL_MODULE_INSTRUCTION

# 模块到 Prompt 内容的映射
_MODULE_PROMPTS: dict[str, tuple[str, str]] = {
    "行测": (PRACTICE_PROMPT, PRACTICE_MODULE_INSTRUCTION),
    "申论": (ESSAY_PROMPT, ESSAY_MODULE_INSTRUCTION),
    "学习计划": (PLANNING_PROMPT, PLANNING_MODULE_INSTRUCTION),
    "错题复盘": (REVIEW_PROMPT, REVIEW_MODULE_INSTRUCTION),
    "资料总结": (MATERIAL_PROMPT, MATERIAL_MODULE_INSTRUCTION),
}


def build_system_prompt(module: str = "通用", stage: str | None = None) -> str:
    """
    根据模块与阶段构建最终系统提示词。

    Args:
        module: 对话模块名称，如 "通用"、"行测"、"申论" 等
        stage: 备考阶段，如 "基础学习"、"强化刷题" 等（可选）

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

    return "\n\n".join(parts)
