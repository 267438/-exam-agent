"""
聊天 API：提供聊天对话接口
"""

import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.chat_schema import ChatRequest, ChatResponse
from app.services.llm_service import LLMError
from app.services.router_service import route_chat

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    db: Session = Depends(get_db),
) -> ChatResponse:
    """
    聊天接口：接收用户消息，读取持久化档案后交给 orchestrator 处理。

    错误约定：模型侧的可预期失败按 401 / 503 / 500 返回，不泄露 SDK 内部信息。
    """
    try:
        history = [{"role": m.role, "content": m.content} for m in request.history]

        reply = route_chat(
            module=request.module.value,
            stage=request.stage.value if request.stage else None,
            user_input=request.message,
            history=history,
            db=db,
            user_id=request.user_id,
        )

        return ChatResponse(reply=reply, module=request.module.value)

    except LLMError as exc:
        logger.error("模型调用失败（%s）：%s", exc.status_code, exc.detail or exc.public_message)
        raise HTTPException(status_code=exc.status_code, detail=exc.public_message) from exc
    except Exception as e:
        logger.exception("聊天请求处理失败: %s", e)
        raise HTTPException(status_code=500, detail="请求处理失败，请查看后端日志。")
