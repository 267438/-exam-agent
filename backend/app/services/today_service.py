"""
首页「今日待办」只读聚合服务（CHG-037）

职责：
- 把「今天该做什么」所需的**跨域事实**聚合成一次响应；
- 「什么算今日待办」的业务规则集中在本文件的 ``_build_todos`` 一处。

★ 硬约束：
1. **严格只读**——本模块不含任何 ``db.add`` / ``db.commit``，也不调 LLM、
   不触发生成。端点因此必须用裸 ``get_current_user``，不得挂 ``ensure_seeded``。
2. **依赖方向单向**——``today_service`` → {``ai_learning_service``,
   ``custom_course_service``}；反向禁止这两个 service 导入本模块（避免循环依赖）。
3. **不越层**——只调 service，不 import repository（讲义状态经
   ``custom_course_service.get_lesson_status`` 这个只读方法获取）。
"""

from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from app.services.ai_learning_service import TOTAL_DAYS, ai_learning_service
from app.services.custom_course_constants import STATUS_ACTIVE, STATUS_COMPLETED
from app.services.custom_course_service import custom_course_service
from app.services.review_service import review_service
from app.services.exam_learning_service import exam_learning_service

logger = logging.getLogger(__name__)

# 待办排序权重：数字越小越靠前。
# 继续学习（已开始的公开课 + 进行中自建课）从 10 起按最近活动排序；
# 到期错题 30；自建课到期已掌握点 35；公开课到期知识卡 40。
PRIORITY_CONTINUE_BASE = 10
PRIORITY_WRONG_DUE = 30
PRIORITY_RECALL_DUE = 35
PRIORITY_REVIEW_DUE = 40


class TodayService:
    """首页今日待办聚合服务。"""

    def get_today(self, db: Session, user_id: str) -> dict:
        """
        聚合「今天该做什么」（★ 纯只读）。

        Args:
            db: 数据库会话。
            user_id: 当前登录用户（必填，无默认值）。

        Returns:
            与 ``TodayResponse`` 对应的字典。
        """
        # 到期复习：as_of 取自这里，作为本响应唯一的日期来源
        due = ai_learning_service.list_due_reviews(db, user_id)
        slugs = {item.get("course_slug") or "" for item in due["items"]}
        reviews = {
            "count": due["count"],
            "max_overdue_days": due["max_overdue_days"],
            # ★ 沿用 list_due_reviews 的口径（chunk.is_weak，课程结构属性），
            # 刻意**不**改用 review.is_weak——待办里的数字必须与用户点进去看到的
            # 复习列表一致，换成另一套判据会让两处对不上。
            "weak_count": sum(1 for item in due["items"] if item["is_weak"]),
            "course_slug": next(iter(slugs)) if len(slugs) == 1 else "",
        }

        platform = self._build_platform(db, user_id)
        courses = self._build_courses(db, user_id)
        public_courses = ai_learning_service.list_started_public_courses(db, user_id)
        wrong_due_count = review_service.count_due_wrong(db, user_id, due["as_of"])
        # 只取条数。题目快照走本课 GET .../recalls，不进今日待办响应。
        recall_groups = custom_course_service.list_due_recalls(
            db, user_id, due["as_of"]
        )["courses"]

        # 只为会进待办的课程预取「今日这一讲」摘要事实（★ 只读，不触发生成）
        public_briefs = {
            course["course_slug"]: ai_learning_service.get_day_brief(
                db, user_id, course["current_day"], course_slug=course["course_slug"]
            )
            for course in public_courses
            if not course["completed"]
        }
        course_briefs = {
            course["course_id"]: custom_course_service.get_day_brief(
                db, user_id, course["course_id"], course["current_day"]
            )
            for course in courses
            if course["status"] == STATUS_ACTIVE and not course["completed"]
        }

        todos = self._build_todos(
            reviews, courses, public_courses, wrong_due_count, recall_groups,
            public_briefs, course_briefs,
        )
        exam = exam_learning_service.get_today(db, user_id, due["as_of"])
        if exam["status"] == "active" and (exam["expired"] or any(t["status"] != "completed" for t in exam["tasks"]) or exam["overdue_count"]):
            todos.append({"kind": "exam_session", "priority": 25, "course_title": "河南省考 · 资料分析专项",
                          "status": "awaiting_confirmation" if exam["expired"] else "active",
                          "count": len([t for t in exam["tasks"] if t["status"] != "completed"]),
                          "estimated_minutes": exam["budget"], "plan_id": exam["plan"]["id"]})
            todos.sort(key=lambda item: item["priority"])

        return {
            "as_of": due["as_of"],
            "platform": platform,
            "reviews": reviews,
            "courses": courses,
            "public_courses": public_courses,
            "todos": todos,
        }

    @staticmethod
    def _build_platform(db: Session, user_id: str) -> dict:
        """
        平台课（大模型学习）今日事实。

        ★ 完成判据用 ``max_unlocked_day >= TOTAL_DAYS``，**不能**用
        ``current_day >= total_days``——``derive_unlock`` 在「已过第 24 天、
        当前第 25 天待通过」时同样给出 ``current_day == 25``，会被误判成已完成。
        """
        max_unlocked_day, current_day = ai_learning_service.derive_unlock(db, user_id)
        completed = max_unlocked_day >= TOTAL_DAYS
        return {
            "current_day": current_day,
            "max_unlocked_day": max_unlocked_day,
            "total_days": TOTAL_DAYS,
            "completed": completed,
            # 已完成时无内容可查；未完成时走只读方法，绝不触发生成
            "generation_status": (
                ""
                if completed
                else ai_learning_service.get_generation_status(db, user_id, current_day)
            ),
        }

    @staticmethod
    def _build_courses(db: Session, user_id: str) -> list[dict]:
        """
        自定义课程今日事实（含进行中课程的讲义状态）。

        ★ 讲义状态必须走 ``custom_course_service.get_lesson_status``，
        **禁止**改用 ``get_lesson``——后者在讲义 ready 时会写 ``studied_at``，
        等于「看一眼首页」就把课程标记成已学。

        仅对 ``status == active`` 的课程查讲义状态：草稿/生成中/失败/已完成的课程
        要么还没有讲义行，要么不该出现在今日待办里，查询无意义。
        """
        items: list[dict] = []
        touched = custom_course_service.course_touched_at_map(db, user_id)
        for course in custom_course_service.list_courses(db, user_id):
            total_days = int(course["total_days"] or 0)
            passed_days = int(course["passed_days"] or 0)
            status = course["status"]
            # 完成判据：不能用 current_day >= total_days（total=5 且只过了 1~4 时同样成立）；
            # total_days == 0（大纲为空）时必须为 False，否则 0 >= 0 会误判完成。
            completed = status == STATUS_COMPLETED or (
                total_days > 0 and passed_days >= total_days
            )
            lesson_status = ""
            if not completed and status == STATUS_ACTIVE:
                lesson_status = custom_course_service.get_lesson_status(
                    db, user_id, course["id"], course["current_day"]
                )
            items.append(
                {
                    "course_id": course["id"],
                    "title": course["title"],
                    "status": status,
                    "current_day": course["current_day"],
                    "total_days": total_days,
                    "passed_days": passed_days,
                    "completed": completed,
                    "lesson_status": lesson_status,
                    "touched_at": touched.get(course["id"], ""),
                }
            )
        return items

    @staticmethod
    def _build_todos(
        reviews: dict,
        courses: list[dict],
        public_courses: list[dict],
        wrong_due_count: int,
        recall_groups: list[dict],
        public_briefs: dict[str, dict],
        course_briefs: dict[int, dict],
    ) -> list[dict]:
        """
        生成今日待办清单（本次唯一的业务规则落点）。

        继续学习：已开始且未学完的公开课，以及进行中且未完成的自建课，
        按 ``touched_at`` 从新到旧，priority 从 10 递增。
        未打开过的公开课不产出 ``learn_day``。
        其后是到期错题（30）、自建课到期已掌握点（35，含已完成的课）、
        再是到期知识卡（40）。
        ``href`` 与展示文案由前端按 ``kind`` 映射，后端不感知前端路由。

        Args:
            reviews: 到期复习汇总事实。
            courses: 自定义课程今日事实。
            public_courses: 已开始的公开课今日事实。
            wrong_due_count: 到期错题条数。
            recall_groups: 自建课到期回忆分组。
            public_briefs: 公开课 slug → ``get_day_brief`` 结果（只读预取）。
            course_briefs: 自建课 course_id → ``get_day_brief`` 结果（只读预取）。

        Returns:
            已按 priority 排序的待办项列表。
        """
        continue_items: list[tuple[str, dict]] = []

        for course in public_courses:
            if course["completed"]:
                continue
            brief = public_briefs.get(course["course_slug"], {})
            continue_items.append(
                (
                    course.get("touched_at") or "",
                    {
                        "kind": "learn_day",
                        "course_slug": course["course_slug"],
                        "course_title": course["title"],
                        "day": course["current_day"],
                        "total_days": course["total_days"],
                        "status": course["status"],
                        # 今日这一讲摘要事实：主题 / 练习目标 / 小测题量（只读预取）
                        "lesson_title": brief.get("topic", ""),
                        "lesson_summary": brief.get("summary", ""),
                        "quiz_question_count": brief.get("quiz_total", 0),
                    },
                )
            )

        # 只有进行中且未完成的课程进待办；草稿/生成中/失败/已完成属课程管理页职责。
        # ★ 必须同时判 completed：已通过的课程 status 仍是 active，
        # 若只看 status 会给出「继续学第 N 讲」这种指向已完成天数的假待办。
        for course in courses:
            if course["status"] != STATUS_ACTIVE or course["completed"]:
                continue
            brief = course_briefs.get(course["course_id"], {})
            continue_items.append(
                (
                    course.get("touched_at") or "",
                    {
                        "kind": "course_lesson",
                        "course_id": course["course_id"],
                        "course_title": course["title"],
                        "day": course["current_day"],
                        "total_days": course["total_days"],
                        "status": course["lesson_status"],
                        # 今日这一讲摘要事实：大纲当日标题 / 首条目标 / 小测题量（只读预取）
                        "lesson_title": brief.get("title", ""),
                        "lesson_summary": brief.get("summary", ""),
                        "quiz_question_count": brief.get("quiz_total", 0),
                    },
                )
            )

        continue_items.sort(key=lambda item: item[0], reverse=True)
        todos: list[dict] = []
        for index, (_, item) in enumerate(continue_items):
            item["priority"] = PRIORITY_CONTINUE_BASE + index
            todos.append(item)

        if wrong_due_count > 0:
            todos.append(
                {
                    "kind": "wrong_due",
                    "priority": PRIORITY_WRONG_DUE,
                    "count": wrong_due_count,
                }
            )

        titles = {c["course_id"]: c["title"] for c in courses}
        for group in sorted(recall_groups, key=lambda item: item["course_id"]):
            count = int(group.get("count") or 0)
            if count <= 0:
                continue
            course_id = group["course_id"]
            todos.append(
                {
                    "kind": "recall_due",
                    "priority": PRIORITY_RECALL_DUE,
                    "count": count,
                    "course_id": course_id,
                    "course_title": titles.get(course_id, ""),
                }
            )

        if reviews["count"] > 0:
            todos.append(
                {
                    "kind": "review_due",
                    "priority": PRIORITY_REVIEW_DUE,
                    "count": reviews["count"],
                    "max_overdue_days": reviews["max_overdue_days"],
                    "weak_count": reviews["weak_count"],
                    "course_slug": reviews.get("course_slug") or "",
                }
            )

        return todos


# 全局服务单例
today_service = TodayService()
