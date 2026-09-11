"""自定义课程仓储层：真实读写 SQLite。

与 ``study_plan_repository`` 同风格：持有会话、只做数据访问，不做业务判定。
所有方法都要求传入 ``db``（构造时或调用时），缺会话直接抛错，
避免「静默返回空」把线上问题藏起来。
"""

from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.learning import (
    STATUS_COMPLETED,
    STATUS_IN_PROGRESS,
    CustomCurriculumDayModel,
    CustomCurriculumModel,
)


class CustomCurriculumRepository:
    """自定义课程 / 课程天数据访问。"""

    def __init__(self, db: Session | None = None):
        self.db = db

    def _session(self) -> Session:
        if self.db is None:
            raise RuntimeError("CustomCurriculumRepository 需要传入 db 会话")
        return self.db

    # ------------------------------------------------------------------ #
    # 课程
    # ------------------------------------------------------------------ #
    def create_with_days(
        self,
        user_id: str,
        fields: dict,
        days: list[dict],
    ) -> CustomCurriculumModel:
        """新建课表：先把该用户其它课 ``is_active=0``，再插入新课与各天大纲。"""
        db = self._session()
        for row in db.scalars(
            select(CustomCurriculumModel).where(CustomCurriculumModel.user_id == user_id)
        ):
            row.is_active = 0

        curriculum = CustomCurriculumModel(
            user_id=user_id,
            topic=str(fields.get("topic") or ""),
            title=str(fields.get("title") or ""),
            level=str(fields.get("level") or "零基础"),
            total_days=int(fields.get("total_days") or len(days)),
            daily_hours=float(fields.get("daily_hours") or 0),
            user_request=str(fields.get("user_request") or ""),
            status=STATUS_IN_PROGRESS,
            current_day=1,
            quiz_submitted=0,
            practice_submitted=0,
            completed_days_json="[]",
            is_active=1,
        )
        db.add(curriculum)
        db.flush()  # 拿到自增 id

        for item in days:
            db.add(
                CustomCurriculumDayModel(
                    curriculum_id=curriculum.id,
                    day=int(item.get("day")),
                    title=str(item.get("title") or ""),
                    focus=str(item.get("focus") or ""),
                    gate=str(item.get("gate") or ""),
                    objectives_json=json.dumps(
                        [str(o) for o in (item.get("objectives") or [])], ensure_ascii=False
                    ),
                    quiz_json=json.dumps(item.get("quiz") or [], ensure_ascii=False),
                    practice_prompt=str(item.get("practice") or ""),
                    lesson_markdown="",
                    quiz_answers="",
                    practice_answers="",
                )
            )
        db.commit()
        db.refresh(curriculum)
        return curriculum

    def get_active(self, user_id: str) -> CustomCurriculumModel | None:
        """取当前激活课程；没有则返回 ``None``。"""
        db = self._session()
        stmt = (
            select(CustomCurriculumModel)
            .where(
                CustomCurriculumModel.user_id == user_id,
                CustomCurriculumModel.is_active == 1,
            )
            .order_by(CustomCurriculumModel.id.desc())
            .limit(1)
        )
        return db.scalars(stmt).first()

    def get_by_id(self, user_id: str, curriculum_id: int) -> CustomCurriculumModel | None:
        """按主键取课程，**必须带属主条件**（他人课程一律当不存在）。"""
        db = self._session()
        stmt = select(CustomCurriculumModel).where(
            CustomCurriculumModel.user_id == user_id,
            CustomCurriculumModel.id == curriculum_id,
        )
        return db.scalars(stmt).first()

    def list_by_user(self, user_id: str) -> list[CustomCurriculumModel]:
        """按用户列出全部课程，最新的在前。"""
        db = self._session()
        stmt = (
            select(CustomCurriculumModel)
            .where(CustomCurriculumModel.user_id == user_id)
            .order_by(CustomCurriculumModel.id.desc())
        )
        return list(db.scalars(stmt))

    def activate(self, user_id: str, curriculum_id: int) -> CustomCurriculumModel | None:
        """切换激活课程：该用户其它课 ``is_active=0``，目标课 ``is_active=1``。"""
        db = self._session()
        target = self.get_by_id(user_id, curriculum_id)
        if target is None:
            return None
        for row in db.scalars(
            select(CustomCurriculumModel).where(CustomCurriculumModel.user_id == user_id)
        ):
            row.is_active = 1 if row.id == target.id else 0
        target.updated_at = datetime.now()
        db.commit()
        db.refresh(target)
        return target

    def update_progress(self, curriculum_id: int, **fields) -> CustomCurriculumModel | None:
        """更新进度字段（``current_day`` / 两关标志 / ``completed_days`` / ``status``）。"""
        db = self._session()
        row = db.get(CustomCurriculumModel, curriculum_id)
        if row is None:
            return None
        if "completed_days" in fields:
            days = fields.pop("completed_days")
            row.set_completed_days([int(d) for d in (days or [])])
        for key, value in fields.items():
            if value is None:
                continue
            if key in {"quiz_submitted", "practice_submitted", "is_active"}:
                setattr(row, key, 1 if value else 0)
            else:
                setattr(row, key, value)
        if row.status not in (STATUS_IN_PROGRESS, STATUS_COMPLETED):
            row.status = STATUS_IN_PROGRESS
        row.updated_at = datetime.now()
        db.commit()
        db.refresh(row)
        return row

    # ------------------------------------------------------------------ #
    # 课程天
    # ------------------------------------------------------------------ #
    def get_day(self, curriculum_id: int, day: int) -> CustomCurriculumDayModel | None:
        """取某一天的记录。"""
        db = self._session()
        stmt = select(CustomCurriculumDayModel).where(
            CustomCurriculumDayModel.curriculum_id == curriculum_id,
            CustomCurriculumDayModel.day == day,
        )
        return db.scalars(stmt).first()

    def list_days(self, curriculum_id: int) -> list[CustomCurriculumDayModel]:
        """按天序列出课程全部天。"""
        db = self._session()
        stmt = (
            select(CustomCurriculumDayModel)
            .where(CustomCurriculumDayModel.curriculum_id == curriculum_id)
            .order_by(CustomCurriculumDayModel.day.asc())
        )
        return list(db.scalars(stmt))

    def save_day_lesson(
        self, curriculum_id: int, day: int, lesson_markdown: str
    ) -> CustomCurriculumDayModel | None:
        """写入当天的课文正文（懒生成后落库）。"""
        db = self._session()
        row = self.get_day(curriculum_id, day)
        if row is None:
            return None
        row.lesson_markdown = lesson_markdown or ""
        db.commit()
        db.refresh(row)
        return row

    def save_quiz(self, curriculum_id: int, day: int, answers: str) -> None:
        """写入当天小测作答留痕。"""
        db = self._session()
        row = self.get_day(curriculum_id, day)
        if row is None:
            return
        row.quiz_answers = answers or ""
        db.commit()

    def save_practice(self, curriculum_id: int, day: int, answers: str) -> None:
        """写入当天练习作答留痕。"""
        db = self._session()
        row = self.get_day(curriculum_id, day)
        if row is None:
            return
        row.practice_answers = answers or ""
        db.commit()
