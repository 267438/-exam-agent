"""
资料总结 API：提供资料总结相关接口（骨架）
"""

from fastapi import APIRouter

router = APIRouter(prefix="/api/material", tags=["material"])


@router.post("/summarize")
async def summarize_material():
    """资料总结（骨架，待实现）。"""
    return {"message": "资料总结功能开发中，敬请期待。"}
