"""
进程启动时收口孤儿 generating 行。

FastAPI ``BackgroundTasks`` 跟进程走：杀进程 / ``--reload`` / 机器重启后，
占位为 ``generating`` 的大纲、讲义、Day N+1 **不会**再有人写完。
启动时一律收成 failed（有旧大纲则回到 draft），让用户立刻能点重试，
而不必干等 ``GENERATING_TIMEOUT_SECONDS``。

★ 假定**单进程**部署（``start.bat`` / uvicorn 默认单 worker）。
多 worker 会把仍在跑的任务误杀，上多 worker 前必须改掉本模块。
"""

from __future__ import annotations

import logging

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models.ai_learning_generated_day import (
    AiLearningGeneratedDay,
    STATUS_GENERATING as DAY_GENERATING,
)
from app.models.custom_course import CustomCourse, CustomCourseLesson
from app.services.custom_course_constants import (
    LESSON_FAILED,
    LESSON_GENERATING,
    STATUS_GENERATING,
)

logger = logging.getLogger(__name__)

ORPHAN_MESSAGE = "服务重启，生成中断，请重试"


def fail_orphaned_generations(db: Session) -> dict[str, int]:
    """把库里残留的 generating 行收成可重试的失败态。返回各类处理条数。"""
    stats = {"outline": 0, "lesson": 0, "day": 0}

    courses = (
        db.query(CustomCourse).filter(or_(CustomCourse.status == STATUS_GENERATING,
                                         CustomCourse.execution_token.isnot(None))).all()
    )
    for course in courses:
        course.generation_version += 1
        course.execution_token = None
        if course.status == STATUS_GENERATING:
            course.status = "draft" if (course.outline or {}).get("days") else "failed"
            course.error_message = ORPHAN_MESSAGE
            course.generating_started_at = None
        stats["outline"] += 1

    lessons = (
        db.query(CustomCourseLesson)
        .filter(or_(CustomCourseLesson.status == LESSON_GENERATING,
                    CustomCourseLesson.execution_token.isnot(None)))
        .all()
    )
    for row in lessons:
        row.generation_version += 1
        row.execution_token = None
        if row.status == LESSON_GENERATING:
            row.status = LESSON_FAILED
            row.error_message = ORPHAN_MESSAGE
            row.lesson_markdown = ""
            row.knowledge_points = []
            row.quiz = []
            row.quiz_spares = []
            row.raw_llm_output = ""
            row.ai_review = {}
            row.ai_reviewed_at = None
            row.ai_review_model = ""
        row.generating_started_at = None
        db.add(row)
        stats["lesson"] += 1

    days = (
        db.query(AiLearningGeneratedDay)
        .filter(or_(AiLearningGeneratedDay.status == DAY_GENERATING,
                    AiLearningGeneratedDay.execution_token.isnot(None)))
        .all()
    )
    for row in days:
        row.generation_version += 1
        row.execution_token = None
        if row.status == DAY_GENERATING:
            row.status = "failed"
            row.error_message = ORPHAN_MESSAGE
            row.content_json = {}
            row.quiz = []
            row.raw_llm_output = ""
            row.ai_review = {}
            row.ai_reviewed_at = None
            row.ai_review_model = ""
        row.generating_started_at = None
        stats["day"] += 1

    db.commit()

    if any(stats.values()):
        logger.info("启动时收口孤儿生成：%s", stats)
    return stats
