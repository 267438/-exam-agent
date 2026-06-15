"""
错题复盘 API：提供错题分析相关接口（骨架）
"""

from fastapi import APIRouter

router = APIRouter(prefix="/api/review", tags=["review"])


@router.post("/analyze")
async def analyze_review():
    """错题分析（骨架，待实现）。"""
    return {"message": "错题分析功能开发中，敬请期待。"}
