"""
路由服务：封装模块到 Agent 的映射，避免 API 层写大量 if/else

除了裁剪历史，本层还负责**把持久化事实取出来放进 context**：
学习者档案、最近的计划摘要、近期错因。Agent 与 Prompt 只消费 context，不碰数据库。
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.agents.orchestrator_agent import orchestrator
from app.core.config import settings
from app.services.custom_curriculum_service import custom_day_note
from app.services.learning_progress_service import current_day_note
from app.services.plan_service import plan_service
from app.services.profile_service import profile_service
from app.services.review_service import review_service

# 注入上限：计划 3 条 + 错因 5 条，总附加文本控制在 1000 字左右，防止把窗口塞满
RECENT_PLAN_LIMIT = 3
RECENT_WRONG_LIMIT = 5
SNIPPET_CHARS = 60


def _snippet(text: str, limit: int = SNIPPET_CHARS) -> str:
    """压成单行摘要。"""
    clean = " ".join((text or "").split())
    return clean if len(clean) <= limit else clean[:limit] + "…"


def _render_recent_plans(rows: list[dict]) -> str:
    """最近计划摘要段落。"""
    lines = [f"【历史学习计划（最近 {len(rows)} 条，仅摘要）】"]
    for index, row in enumerate(rows, 1):
        meta = "/".join(
            part
            for part in (
                (row.get("created_at") or "")[:10],
                row.get("target_exam") or "",
                row.get("current_stage") or "",
            )
            if part
        )
        lines.append(f"{index}. [{meta}] {_snippet(row.get('plan_text', ''))}")
    lines.append(
        "这些是已确认的历史事实，不要重复询问其中已写明的信息；与本轮要求冲突时，以学习者本轮要求为准。"
    )
    return "\n".join(lines)


def _render_recent_wrong(rows: list[dict]) -> str:
    """近期错因段落。"""
    lines = [f"【近期错因（最近 {len(rows)} 条）】"]
    for row in rows:
        lines.append(
            f"- {row.get('module') or '通用'} · {row.get('error_type') or '未分类'}："
            f"{_snippet(row.get('analysis', ''))}"
        )
    lines.append("优先确认这些错因是否已经纠正，不要原样复述一遍。")
    return "\n".join(lines)


def _build_injected_notes(module: str, db: Session, user_id: str) -> tuple[list[str], bool]:
    """按模块决定注入哪些历史记录。

    两个课指针（仓库 Agent 课 / 自定义课程）对**所有模块**都注入 —— 文案前缀不同
    （【当前 Agent 学习课】/【当前自定义课程】），避免模型把两套课表搞混。

    Returns:
        ``(注入笔记列表, 是否存在激活的自定义课程)``
    """
    notes: list[str] = []
    has_custom = False
    learning_note = current_day_note()
    if learning_note:
        notes.append(learning_note)
    custom_note = custom_day_note(db, user_id)
    if custom_note:
        notes.append(custom_note)
        has_custom = True
    if module == "学习计划":
        rows = plan_service.get_recent_plans(db, user_id, limit=RECENT_PLAN_LIMIT)
        if rows:
            notes.append(_render_recent_plans(rows))
    elif module == "错题复盘":
        rows = review_service.get_recent_reviews(db, user_id, limit=RECENT_WRONG_LIMIT)
        if rows:
            notes.append(_render_recent_wrong(rows))
    return notes, has_custom


def route_chat(
    module: str,
    stage: str | None,
    user_input: str,
    history: list[dict],
    db: Session | None = None,
    user_id: str = "default",
) -> str:
    """
    将聊天请求路由到对应的 Agent 处理。

    Args:
        module: 模块名称
        stage: 备考阶段
        user_input: 用户输入
        history: 历史消息列表
        db: 数据库会话；为 ``None`` 时跳过持久化注入（保持纯对话能力）
        user_id: 用户标识

    Returns:
        助手回复文本
    """
    # 裁剪历史消息，不超过最大轮次
    max_messages = settings.max_history_turns * 2
    trimmed_history = history[-max_messages:] if len(history) > max_messages else history

    context: dict = {
        "module": module,
        "stage": stage,
        "history": trimmed_history,
        "user_id": user_id,
        "enable_learning_tools": True,
    }

    if db is not None:
        profile = profile_service.get_profile_dict(db, user_id)
        if profile:
            context["profile"] = profile
        notes, has_custom = _build_injected_notes(module, db, user_id)
        if notes:
            context["injected_notes"] = notes
        # 有激活的自定义课程才暴露翻页工具，避免空课时模型空转调用
        context["enable_custom_learning_tools"] = has_custom

    return orchestrator.dispatch(module, user_input, context)
