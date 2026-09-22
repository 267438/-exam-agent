"""
Prompt 组装服务：根据模块与阶段构建最终系统提示词
"""

from app.prompts.common_prompt import get_common_prompt
from app.prompts.practice_prompt import PRACTICE_PROMPT, PRACTICE_MODULE_INSTRUCTION
from app.prompts.essay_prompt import ESSAY_PROMPT, ESSAY_MODULE_INSTRUCTION
from app.prompts.planning_prompt import PLANNING_PROMPT, PLANNING_MODULE_INSTRUCTION
from app.prompts.review_prompt import REVIEW_PROMPT, REVIEW_MODULE_INSTRUCTION
from app.prompts.material_prompt import MATERIAL_PROMPT, MATERIAL_MODULE_INSTRUCTION
from app.prompts.ai_learning_prompt import (
    AI_LEARNING_PROMPT,
    AI_LEARNING_MODULE_INSTRUCTION,
)

# 模块到 Prompt 内容的映射
_MODULE_PROMPTS: dict[str, tuple[str, str]] = {
    "行测": (PRACTICE_PROMPT, PRACTICE_MODULE_INSTRUCTION),
    "申论": (ESSAY_PROMPT, ESSAY_MODULE_INSTRUCTION),
    "学习计划": (PLANNING_PROMPT, PLANNING_MODULE_INSTRUCTION),
    "错题复盘": (REVIEW_PROMPT, REVIEW_MODULE_INSTRUCTION),
    "资料总结": (MATERIAL_PROMPT, MATERIAL_MODULE_INSTRUCTION),
    "大模型学习": (AI_LEARNING_PROMPT, AI_LEARNING_MODULE_INSTRUCTION),
}


def _safe_display_name(display_name: str | None) -> str:
    """把展示名收敛为可注入 prompt 的纯文本：去空白、去换行、最长 50。"""
    if not display_name:
        return ""
    return " ".join(str(display_name).split())[:50]


def build_system_prompt(
    module: str = "通用",
    stage: str | None = None,
    knowledge_block: str | None = None,
    display_name: str | None = None,
) -> str:
    """
    根据模块与阶段构建最终系统提示词。

    Args:
        module: 对话模块名称，如 "通用"、"行测"、"申论" 等
        stage: 备考阶段，如 "基础学习"、"强化刷题" 等（可选）
        knowledge_block: 检索增强的知识块（可选）。**必须追加在最后**——
            靠近末尾的指令权重更高，需要覆盖模块 prompt 的通用话术。
            默认 None，因此不影响任何既有调用方的行为。
        display_name: 当前用户展示名（纯字符串）。有值时只追加一句称呼；
            无值时沿用「你 / 学习者」，不得退回固定姓名。

    Returns:
        完整的系统提示词
    """
    parts = [get_common_prompt()]

    name = _safe_display_name(display_name)
    if name:
        parts.append(f"【当前学习者】请称呼当前用户为「{name}」。")

    # 添加模块专项 Prompt
    if module in _MODULE_PROMPTS:
        module_prompt, module_instruction = _MODULE_PROMPTS[module]
        parts.append(module_prompt)
        parts.append(f"【当前模块指令】\n{module_instruction}")

    # 添加阶段指令（预留扩展）
    if stage:
        stage_hint = '【当前备考阶段】\n学习者当前处于"' + stage + '"阶段，请据此调整回答侧重点。'
        parts.append(stage_hint)

    # 知识注入块（必须最后追加）
    if knowledge_block:
        parts.append(knowledge_block)

    return "\n\n".join(parts)
