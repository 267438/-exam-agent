"""
资料总结服务（骨架）
"""


class MaterialService:
    """资料总结管理服务。"""

    def summarize(self, content: str) -> str:
        """总结资料（待实现）。"""
        return "资料总结功能开发中。"

    def get_materials(self, user_id: str) -> list[dict]:
        """获取用户的资料列表（待实现）。"""
        return []


material_service = MaterialService()
