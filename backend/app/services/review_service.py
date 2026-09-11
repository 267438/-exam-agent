"""
错题复盘服务：调用 LLM 进行结构化错题分析，并将结果持久化
"""

import logging

from sqlalchemy.orm import Session

from app.repositories.wrong_question_repository import WrongQuestionRepository
from app.services.llm_plan_helper import call_llm_for_plan_review
from app.services.profile_service import profile_service

logger = logging.getLogger(__name__)


class ReviewService:
    """错题复盘管理服务。"""

    def analyze(
        self,
        db: Session,
        user_id: str,
        question: str,
        user_answer: str = "",
        correct_answer: str = "",
        module: str = "未知",
        user_profile: dict | None = None,
        recent_performance: dict | None = None,
    ) -> dict:
        """
        调用 LLM 对单道错题进行结构化复盘分析，并将结果保存到 DB。

        Args:
            db: 数据库会话
            question: 题目内容
            user_answer: 用户答案
            correct_answer: 正确答案
            module: 所属模块
            user_profile: 用户画像（不传则从 DB 获取）
            recent_performance: 近期表现
            user_id: 用户标识

        Returns:
            LLM 返回的 wrong_question_review 字典
        """
        # 获取画像
        if user_profile is None:
            user_profile = profile_service.get_profile_dict(db, user_id)

        # 构造错题输入
        wrong_questions = [{
            "question": question,
            "user_answer": user_answer,
            "correct_answer": correct_answer,
            "module": module,
        }]

        user_request = f"请帮我复盘这道{module}错题：{question}"

        # 调用 LLM
        llm_result = call_llm_for_plan_review(
            user_profile=user_profile,
            exam_goal={},
            recent_performance=recent_performance or {},
            wrong_questions=wrong_questions,
            user_request=user_request,
        )

        if "error" in llm_result:
            logger.error("LLM 错题分析失败: %s", llm_result["error"])
            return llm_result

        # 提取错题复盘结果
        review = llm_result.get("wrong_question_review", {})
        items = review.get("items", [])

        # 将分析结果保存到 DB
        if items:
            repo = WrongQuestionRepository(db)
            item = items[0]  # 单道题取第一个
            repo.create({
                "question": question,
                "user_answer": user_answer,
                "correct_answer": correct_answer,
                "module": item.get("module", module),
                "error_reason": item.get("error_reason", ""),
                "analysis": item.get("analysis", ""),
                "avoidance_tip": item.get("avoidance_tip", ""),
                "correct_method": item.get("correct_method", ""),
                "knowledge_point": item.get("knowledge_point", "待补充"),
                "secondary_error_reasons": item.get("secondary_error_reasons", []),
                "similar_training": item.get("similar_training", {}),
                "next_review_date": item.get("next_review_date"),
                "mastery_level": item.get("mastery_level_suggestion", 0),
                "user_id": user_id,
            })

        return review

    def get_reviews(self, db: Session, user_id: str) -> list:
        """
        获取用户的错题记录列表。

        Args:
            db: 数据库会话
            user_id: 用户标识

        Returns:
            错题记录列表
        """
        repo = WrongQuestionRepository(db)
        items, _ = repo.get_list(user_id=user_id)
        return items


review_service = ReviewService()
