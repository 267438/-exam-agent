"""
错题复盘服务（骨架）
"""


class ReviewService:
    """错题复盘管理服务。"""

    def analyze(self, request: dict) -> str:
        """分析错题（待实现）。"""
        return "错题分析功能开发中。"

    def get_reviews(self, user_id: str = "default") -> list[dict]:
        """获取用户的错题记录（待实现）。"""
        return []


review_service = ReviewService()
