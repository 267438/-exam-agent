"""
学习计划服务（骨架）
"""


class PlanService:
    """学习计划管理服务。"""

    def generate_plan(self, request: dict) -> str:
        """生成学习计划（待实现）。"""
        return "学习计划生成功能开发中。"

    def get_plans(self, user_id: str = "default") -> list[dict]:
        """获取用户的学习计划列表（待实现）。"""
        return []


plan_service = PlanService()
