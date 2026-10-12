"""
聊天 API：提供聊天对话接口（非流式 + SSE 流式）

★ CHG-010：
- 两个端点均要求登录，`user_id` 来自已认证会话；
- 打通 `user_id` 透传链（旧实现的 `context` 里没有 user_id，
  导致「大模型学习」问答永远注入 default 用户的进度与薄弱点）；
- 流式端点遵循方案 L7：**查库在端点内完成，生成器内不接触 DB**。
"""

import json
import logging

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError

from app.agents.orchestrator_agent import orchestrator
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.usage_context import QuotaExceededError, UsageAccountingError, iter_with_usage_scope, usage_scope
from app.models.user import User
from app.schemas.chat_schema import ChatRequest, ChatResponse
from app.services.router_service import prepare_context, route_chat
from app.services.usage_service import usage_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChatResponse:
    """
    聊天接口（非流式）：接收用户消息，调用 orchestrator 处理，返回助手回复。

    知识检索按**当前用户**的可见范围执行（公共课程 ∪ 本人私有资料）。
    """
    try:
        history = [{"role": m.role, "content": m.content} for m in request.history]

        user_id = user.id
        display_name = user.display_name if isinstance(user.display_name, str) else ""
        with usage_scope(user_id, "chat"):
            reply = route_chat(
                module=request.module.value,
                stage=request.stage.value if request.stage else None,
                user_input=request.message,
                history=history,
                db=db,
                user_id=user_id,
                display_name=display_name,
            )

        return ChatResponse(reply=reply, module=request.module.value)

    except QuotaExceededError as e:
        raise HTTPException(status_code=429, detail=str(e)) from e
    except UsageAccountingError as e:
        raise HTTPException(status_code=503, detail=str(e)) from None
    except SQLAlchemyError:
        db.rollback()
        logger.error("聊天数据库访问失败")
        raise HTTPException(status_code=503, detail="数据库暂时不可用，请稍后重试") from None
    except Exception as e:  # noqa: BLE001
        logger.exception("聊天请求处理失败: %s", e)
        raise HTTPException(status_code=500, detail="请求失败，请稍后重试")


@router.post("/chat/stream")
def chat_stream(
    request: ChatRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """
    聊天接口（SSE 流式）：逐块返回助手回复，前端可通过 EventSource 或 fetch stream 消费。

    SSE 数据格式：
    - 每个 chunk 为 `data: {"text": "片段"}\\n\\n`
    - 结束标志为 `data: [DONE]\\n\\n`

    ★ 实现约束（方案 L7）：
    1. **同步 `def`**：Starlette 会把同步端点放入 threadpool 执行，不占用事件循环。
       旧实现是 `async def` 且内部全是阻塞式 LLM 调用。
    2. **查库在端点内完成**：`prepare_context()` 在返回 StreamingResponse 之前执行完毕，
       DB 会话随请求生命周期正常关闭。
    3. **生成器内不接触任何 DB / ORM 对象**：`context` 已是纯数据（含预先构建好的
       knowledge_block），生成器只做 LLM 流式输出。

    这样既避免「Session 被在 threadpool 中迭代的生成器使用、却由事件循环创建与关闭」
    这类不受支持的跨线程用法，也保证 DB 会话不会跨越整个流式响应期。
    """
    history = [{"role": m.role, "content": m.content} for m in request.history]
    module = request.module.value
    stage = request.stage.value if request.stage else None
    user_id = user.id
    display_name = user.display_name if isinstance(user.display_name, str) else ""

    try:
        with usage_scope(user_id, "chat"):
            usage_service.assert_quota(user_id)
            context = prepare_context(
                module=module,
                stage=stage,
                history=history,
                db=db,
                user_id=user_id,
                user_input=request.message,
                display_name=display_name,
            )
        db.close()
    except QuotaExceededError as e:
        raise HTTPException(status_code=429, detail=str(e)) from e
    except SQLAlchemyError:
        db.rollback()
        logger.error("流式聊天数据库访问失败")
        raise HTTPException(status_code=503, detail="数据库暂时不可用，请稍后重试") from None

    def event_generator():
        """生成器内不引用 db / ORM 对象，只做 LLM 流式输出。"""
        try:
            chunks = orchestrator.dispatch_stream(module, request.message, context)
            for chunk in iter_with_usage_scope(chunks, user_id, "chat"):
                payload = json.dumps({"text": chunk}, ensure_ascii=False)
                yield f"data: {payload}\n\n"
            yield "data: [DONE]\n\n"
        except QuotaExceededError as e:
            error_payload = json.dumps({"error": str(e)}, ensure_ascii=False)
            yield f"data: {error_payload}\n\n"
        except UsageAccountingError as e:
            error_payload = json.dumps({"error": str(e)}, ensure_ascii=False)
            yield f"data: {error_payload}\n\n"
        except Exception as e:  # noqa: BLE001
            logger.exception("流式聊天处理失败: %s", e)
            error_payload = json.dumps({"error": "生成失败，请稍后重试"}, ensure_ascii=False)
            yield f"data: {error_payload}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
