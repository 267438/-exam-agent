"""
路由服务：封装模块到 Agent 的映射，避免 API 层写大量 if/else

★ CHG-010：新增 `prepare_context()`，把「查库构建知识块」这一步
从 Agent 内部上提到 API 层（方案 L7）。Agent 因此不再接触数据库。
"""

from typing import Generator

from sqlalchemy.orm import Session

from app.agents.orchestrator_agent import orchestrator
from app.core.config import settings

# 需要注入检索知识的模块
KNOWLEDGE_MODULE = "大模型学习"


def _trim_history(history: list[dict]) -> list[dict]:
    """裁剪历史消息，不超过最大轮次。"""
    max_messages = settings.max_history_turns * 2
    return history[-max_messages:] if len(history) > max_messages else history


def prepare_context(
    module: str,
    stage: str | None,
    history: list[dict],
    db: Session | None = None,
    user_id: str | None = None,
    user_input: str = "",
    display_name: str = "",
) -> dict:
    """
    构建 Agent 调用上下文，**在此处完成全部数据库访问**。

    Args:
        module: 模块名称
        stage: 备考阶段
        history: 历史消息
        db: 数据库会话（调用方注入，随请求生命周期关闭）
        user_id: ★ 已认证的当前用户，决定检索可见范围
        user_input: 用户输入（作为检索 query）
        display_name: 当前用户展示名（纯字符串，禁止传入 ORM 对象）

    Returns:
        Agent 上下文；`knowledge_block` 已构建完毕，生成器内无需再查库。
    """
    context: dict = {
        "module": module,
        "stage": stage,
        "history": _trim_history(history),
        "display_name": display_name if isinstance(display_name, str) else "",
    }

    # 大模型学习模块需要注入检索知识（仅当拿到 db 与 user_id 时）
    if module == KNOWLEDGE_MODULE and db is not None and user_id:
        from app.services.ai_learning_service import ai_learning_service

        try:
            knowledge_block, _chunks = ai_learning_service.build_knowledge_block(
                db=db,
                query=user_input,
                user_id=user_id,
            )
            context["knowledge_block"] = knowledge_block
        except Exception as e:  # noqa: BLE001
            # 检索失败不应让整个对话失败——退化为无知识注入的普通对话
            import logging

            logging.getLogger(__name__).exception("知识块构建失败（降级为普通对话）: %s", e)

    return context


def route_chat(
    module: str,
    stage: str | None,
    user_input: str,
    history: list[dict],
    db: Session | None = None,
    user_id: str | None = None,
    display_name: str = "",
) -> str:
    """
    将聊天请求路由到对应的 Agent 处理。

    Args:
        module: 模块名称
        stage: 备考阶段
        user_input: 用户输入
        history: 历史消息列表
        db: 数据库会话（用于构建知识块）
        user_id: 已认证的当前用户
        display_name: 当前用户展示名（纯字符串）

    Returns:
        助手回复文本
    """
    context = prepare_context(
        module=module,
        stage=stage,
        history=history,
        db=db,
        user_id=user_id,
        user_input=user_input,
        display_name=display_name,
    )
    return orchestrator.dispatch(module, user_input, context)


def route_chat_stream(
    module: str,
    stage: str | None,
    user_input: str,
    history: list[dict],
    db: Session | None = None,
    user_id: str | None = None,
    display_name: str = "",
) -> Generator[str, None, None]:
    """
    将聊天请求路由到对应的 Agent 处理（流式）。

    ⚠️ 调用方必须注意：本函数返回的是**惰性生成器**。
    为了让「查库」不落入生成器的迭代阶段，`context` 必须在**调用本函数之前**
    就已构建完毕（`prepare_context`），或者在生成器内不访问数据库。
    当前实现下，`prepare_context` 在生成器体外的第一行执行——
    但 `route_chat_stream` 本身是生成器函数，函数体直到首次 `next()` 才运行。

    因此 **API 层请使用 `prepare_context()` + `orchestrator.dispatch_stream()`**，
    而不要直接依赖本函数的惰性行为（见 api/chat.py 的实现）。
    """
    context = prepare_context(
        module=module,
        stage=stage,
        history=history,
        db=db,
        user_id=user_id,
        user_input=user_input,
        display_name=display_name,
    )
    yield from orchestrator.dispatch_stream(module, user_input, context)
