"""
错题复盘服务：调用 LLM 进行结构化错题分析，并将结果持久化
"""

import logging
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.repositories.ai_learning_repository import today_iso
from app.repositories.wrong_question_repository import WrongQuestionRepository
from app.services.llm_plan_helper import call_llm_for_plan_review
from app.services.profile_service import profile_service
from app.services.string_field_validation import StringFieldValidationError, validate_string_fields

logger = logging.getLogger(__name__)


def learning_wrong_modules() -> list[str]:
    """会进入今日错题待办的模块：自建课、大模型学习，以及目录里每门课的标题。"""
    from app.services.ai_learning_service import MODULE_NAME
    from app.services.custom_course_constants import WRONG_QUESTION_MODULE
    from app.services.public_course_catalog import list_courses

    names = {WRONG_QUESTION_MODULE, MODULE_NAME}
    for spec in list_courses():
        if spec.title:
            names.add(spec.title)
    return sorted(names)


def next_learning_review_date() -> str:
    """小测错题的复习日：本地明天。与到期复习使用同一个 today_iso。"""
    return (date.fromisoformat(today_iso()) + timedelta(days=1)).isoformat()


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
        if db is not None:
            db.close()

        # 调用 LLM
        llm_result = call_llm_for_plan_review(
            user_profile=user_profile,
            exam_goal={},
            recent_performance=recent_performance or {},
            wrong_questions=wrong_questions,
            user_request=user_request,
        )

        if not isinstance(llm_result, dict):
            raise StringFieldValidationError("错题分析结果必须为对象")
        if "error" in llm_result:
            logger.error("LLM 错题分析失败: %s", llm_result["error"])
            return llm_result

        # 提取错题复盘结果
        review = llm_result.get("wrong_question_review", {})
        if not isinstance(review, dict):
            raise StringFieldValidationError("wrong_question_review 必须为对象")
        items = review.get("items", [])
        if not isinstance(items, list):
            raise StringFieldValidationError("错题分析 items 必须为数组")
        for item in items:
            validate_string_fields(item, {"module": 50, "error_reason": 50,
                                         "knowledge_point": 200, "next_review_date": 10},
                                   nullable={"next_review_date"})
        if items and "module" not in items[0]:
            validate_string_fields({"module": module}, {"module": 50})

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

    def count_due_wrong(self, db: Session, user_id: str, as_of: str) -> int:
        """已到复习日、尚未掌握、且属于学习模块的错题条数。只读。"""
        _, total = self.list_due_wrong(db, user_id, as_of, page=1, page_size=1)
        return total

    def list_due_wrong(
        self,
        db: Session,
        user_id: str,
        as_of: str,
        page: int = 1,
        page_size: int = 20,
        module: str | None = None,
        mastery_level: int | None = None,
    ) -> tuple[list, int]:
        """
        到期学习错题。日期以服务端 ``as_of`` 为准。

        空的 ``next_review_date`` 不计入。行测 / 申论等不在允许模块里的题不计入。
        """
        return WrongQuestionRepository(db).get_list(
            user_id=user_id,
            module=module,
            mastery_level=mastery_level,
            page=page,
            page_size=page_size,
            due_as_of=as_of,
            due_modules=learning_wrong_modules(),
        )


review_service = ReviewService()
