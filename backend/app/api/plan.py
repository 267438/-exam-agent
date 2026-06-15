"""
学习计划 API：提供学习计划相关接口（骨架）
"""

from fastapi import APIRouter

router = APIRouter(prefix="/api/plan", tags=["plan"])


@router.post("/generate")
async def generate_plan():
    """生成学习计划（骨架，待实现）。"""
    return {"message": "学习计划生成功能开发中，敬请期待。"}
