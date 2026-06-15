"""
聊天 API：提供聊天对话接口
"""

import logging

from fastapi import APIRouter, HTTPException

from app.schemas.chat_schema import ChatRequest, ChatResponse
from app.services.router_service import route_chat

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest) -> ChatResponse:
    """
    聊天接口：接收用户消息，调用 orchestrator 处理，返回助手回复。
    """
    try:
        history = [{"role": m.role, "content": m.content} for m in request.history]

        reply = route_chat(
            module=request.module.value,
            stage=request.stage.value if request.stage else None,
            user_input=request.message,
            history=history,
        )

        return ChatResponse(reply=reply, module=request.module.value)

    except Exception as e:
        logger.exception("聊天请求处理失败: %s", e)
        raise HTTPException(status_code=500, detail=f"请求失败：{e}")
