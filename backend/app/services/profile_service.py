"""
用户档案服务（骨架）
"""


class ProfileService:
    """用户档案管理服务。"""

    def get_profile(self, user_id: str = "default") -> dict:
        """获取用户档案（待实现）。"""
        return {}

    def save_profile(self, user_id: str, profile: dict) -> None:
        """保存用户档案（待实现）。"""
        pass


profile_service = ProfileService()
