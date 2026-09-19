"""
自定义课程仓储层：封装五张表的数据访问。

分层约定：Agent 不直接操作数据库，一律经 service / repository。

★ 隔离约束（CHG-010）：所有方法 ``user_id`` **必填、无默认值**；
按主键取资源必须带属主条件，否则就是水平越权。
"""

from __future__ import annotations

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.custom_course import (
    CustomCourse,
    CustomCourseChunk,
    CustomCourseLesson,
    CustomCourseMaterial,
    CustomCourseProgress,
)


class CustomCourseRepository:
    """自定义课程数据访问。"""

    def __init__(self, db: Session) -> None:
        self.db = db

    # ==================== 课程 ====================

    def create_course(self, row: CustomCourse) -> CustomCourse:
        """插入课程行并提交。"""
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row

    def get_course(self, user_id: str, course_id: int) -> CustomCourse | None:
        """按主键 + 属主取课程；非属主返回 None（由 service 转 404）。"""
        return (
            self.db.query(CustomCourse)
            .filter(CustomCourse.id == course_id, CustomCourse.user_id == user_id)
            .one_or_none()
        )

    def list_courses(self, user_id: str) -> list[CustomCourse]:
        """列出某用户的课程（新建在前）。"""
        return (
            self.db.query(CustomCourse)
            .filter(CustomCourse.user_id == user_id)
            .order_by(CustomCourse.created_at.desc())
            .all()
        )

    def save_course(self, row: CustomCourse) -> None:
        """持久化课程行的字段改动。"""
        self.db.add(row)
        self.db.commit()

    def delete_course(self, user_id: str, course_id: int) -> bool:
        """
        显式级联删除本课全部行。

        顺序：progress → lesson → chunk → material → course。
        每步都带 ``user_id + course_id``，避免误删他人数据。
        SQLite 默认不开 ``PRAGMA foreign_keys``，不能依赖 FK 级联。

        Returns:
            课程不存在（或非属主）时返回 False。
        """
        course = self.get_course(user_id, course_id)
        if course is None:
            return False

        for model in (
            CustomCourseProgress,
            CustomCourseLesson,
            CustomCourseChunk,
            CustomCourseMaterial,
        ):
            (
                self.db.query(model)
                .filter(model.course_id == course_id, model.user_id == user_id)
                .delete(synchronize_session=False)
            )
        self.db.delete(course)
        self.db.commit()
        return True

    # ==================== 资料 ====================

    def add_materials(self, rows: list[CustomCourseMaterial]) -> list[CustomCourseMaterial]:
        """批量插入资料并提交，刷新出主键 id（供锚点使用）。"""
        self.db.add_all(rows)
        self.db.commit()
        for row in rows:
            self.db.refresh(row)
        return rows

    def list_materials(self, user_id: str, course_id: int) -> list[CustomCourseMaterial]:
        """列出某课程的全部资料（按 id 升序）。"""
        return (
            self.db.query(CustomCourseMaterial)
            .filter(
                CustomCourseMaterial.course_id == course_id,
                CustomCourseMaterial.user_id == user_id,
            )
            .order_by(CustomCourseMaterial.id)
            .all()
        )

    # ==================== 检索单元 ====================

    def upsert_chunks(
        self,
        user_id: str,
        course_id: int,
        rows: list[CustomCourseChunk],
    ) -> None:
        """
        按 ``(course_id, anchor)`` upsert 本课 chunk。

        已存在则更新 content / title / section_type / day / char_count，
        保证同级讲义重新生成时不会产生重复卡。
        """
        existing = {
            c.anchor: c
            for c in self.list_chunks(user_id, course_id, section_types=None)
        }
        for row in rows:
            current = existing.get(row.anchor)
            if current is None:
                self.db.add(row)
                continue
            current.content = row.content
            current.title = row.title
            current.section_type = row.section_type
            current.day = row.day
            current.char_count = row.char_count
        self.db.commit()

    def list_chunks(
        self,
        user_id: str,
        course_id: int,
        section_types: tuple[str, ...] | None = None,
    ) -> list[CustomCourseChunk]:
        """列出某课程的 chunk；可按 section_type 过滤。"""
        query = self.db.query(CustomCourseChunk).filter(
            CustomCourseChunk.course_id == course_id,
            CustomCourseChunk.user_id == user_id,
        )
        if section_types is not None:
            query = query.filter(CustomCourseChunk.section_type.in_(section_types))
        return query.order_by(CustomCourseChunk.id).all()

    def get_chunks_by_anchors(
        self,
        user_id: str,
        course_id: int,
        anchors: list[str],
    ) -> list[CustomCourseChunk]:
        """
        按 anchor 精确取本课 chunk（讲义「按图索骥」，见资料地图规格 §3.4）。

        ★ 属主条件必须同时带 ``course_id`` + ``user_id``；返回顺序不保证，
        调用方需按自己的 refs 顺序重排。
        """
        if not anchors:
            return []
        return (
            self.db.query(CustomCourseChunk)
            .filter(
                CustomCourseChunk.course_id == course_id,
                CustomCourseChunk.user_id == user_id,
                CustomCourseChunk.anchor.in_(anchors),
            )
            .all()
        )

    def chunk_signature(self, user_id: str, course_id: int) -> tuple:
        """
        本课 chunk 的版本签名 ``(行数, 最大 id, 最大 created_at)``。

        检索器据此判断缓存桶是否需要重建；**仅统计该课**，不涉及全表。
        """
        rows = self.list_chunks(user_id, course_id, section_types=None)
        if not rows:
            return (0, 0, None)
        max_id = max(r.id for r in rows)
        max_created = max((r.created_at for r in rows), default=None)
        return (len(rows), max_id, max_created)

    # ==================== 讲义 ====================

    def get_lesson(
        self, user_id: str, course_id: int, day: int
    ) -> CustomCourseLesson | None:
        """取某课程某天的讲义行。"""
        return (
            self.db.query(CustomCourseLesson)
            .filter(
                CustomCourseLesson.course_id == course_id,
                CustomCourseLesson.user_id == user_id,
                CustomCourseLesson.day == day,
            )
            .one_or_none()
        )

    def add_lesson(self, row: CustomCourseLesson) -> CustomCourseLesson:
        """插入讲义行；唯一约束冲突时抛 ``IntegrityError``（由 service 兜底重读）。"""
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row

    def save_lesson(self, row: CustomCourseLesson) -> None:
        """持久化讲义行字段改动。"""
        self.db.add(row)
        self.db.commit()

    # ==================== 进度 ====================

    def list_progress(self, user_id: str, course_id: int) -> list[CustomCourseProgress]:
        """列出某课程的全部进度行（按天升序）。"""
        return (
            self.db.query(CustomCourseProgress)
            .filter(
                CustomCourseProgress.course_id == course_id,
                CustomCourseProgress.user_id == user_id,
            )
            .order_by(CustomCourseProgress.day)
            .all()
        )

    def get_progress_day(
        self, user_id: str, course_id: int, day: int
    ) -> CustomCourseProgress | None:
        """取某课程某天的进度行。"""
        return (
            self.db.query(CustomCourseProgress)
            .filter(
                CustomCourseProgress.course_id == course_id,
                CustomCourseProgress.user_id == user_id,
                CustomCourseProgress.day == day,
            )
            .one_or_none()
        )

    def upsert_progress(self, row_fields: dict) -> CustomCourseProgress:
        """
        按 ``(user_id, course_id, day)`` upsert 进度行。

        ``row_fields`` 必须含 user_id / course_id / day，其余为待写入字段。

        并发 GET 讲义（前端 Strict Mode 双发、409 轮询撞上生成收尾）时，
        两个请求可能同时判定「无进度行」再插入，后提交者会撞
        ``uq_custom_course_progress_day``。撞唯一键时回滚、按唯一键重读，
        再走更新分支——与 ``add_lesson`` 的兜底同构。
        """
        user_id = row_fields["user_id"]
        course_id = row_fields["course_id"]
        day = row_fields["day"]
        row = self.get_progress_day(user_id, course_id, day)
        if row is None:
            row = CustomCourseProgress(**row_fields)
            self.db.add(row)
            try:
                self.db.commit()
            except IntegrityError:
                self.db.rollback()
                row = self.get_progress_day(user_id, course_id, day)
                if row is None:
                    raise
                self._apply_progress_fields(row, row_fields)
                self.db.commit()
        else:
            self._apply_progress_fields(row, row_fields)
            self.db.commit()
        self.db.refresh(row)
        return row

    @staticmethod
    def _apply_progress_fields(row: CustomCourseProgress, row_fields: dict) -> None:
        """把 upsert 载荷写到已有进度行（部分字段更新）。"""
        for key, value in row_fields.items():
            setattr(row, key, value)
