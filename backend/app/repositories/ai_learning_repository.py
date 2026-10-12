"""
大模型学习仓储层：封装三张表的数据访问。

分层约定：Agent 不直接操作数据库，一律经 service / repository。
"""

from __future__ import annotations

import logging
import re
from app.core.business_clock import business_today
from datetime import date, datetime, timedelta

from sqlalchemy import and_, desc, or_, select
from sqlalchemy.orm import Session
from app.repositories.transaction import commit as repository_commit
from app.services.generation_concurrency import start_batch

from app.models.ai_learning import (
    AiLearningChunk,
    AiLearningProgress,
    AiLearningReview,
    AiLearningSeed,
    DEFAULT_COURSE_SLUG,
    PUBLIC_OWNER,
)
from app.models.ai_learning_generated_day import (
    STATUS_ACTIVE,
    STATUS_FAILED,
    STATUS_GENERATING,
    STATUS_PENDING_REVIEW,
    STATUS_REJECTED,
    AiLearningGeneratedDay,
    generated_anchor,
    generated_anchor_like,
)

logger = logging.getLogger(__name__)

# 基础间隔序列（SM-2 简化版）：答对前进一格，薄弱点压到上限
REVIEW_INTERVALS = (1, 2, 4, 7, 15, 30)
WEAK_INTERVAL_CAP = 7

# 路线表格里的天数单元格，如「Day 1」「Day 4-7」「Day 20-22」
DAY_RANGE = re.compile(r"Day\s*(\d+)(?:\s*[-\u2013~]\s*(\d+))?")

# 学习内容块的类型（按 seq 排序即为笔记的文档阅读顺序）：
# review（复习/速查卡）→ knowledge（知识点）→ exercise（练习目标）→ strategy（学习策略）
# 不含 question（小测题目，走 /quiz）与 route（25 天路线表，走 /outline）
LESSON_SECTION_TYPES = ("review", "knowledge", "exercise", "strategy")

# 各内容块在前端的展示元信息（标签 + 配色语义）
SECTION_LABELS = {
    "review": "复习衔接",
    "knowledge": "知识点",
    "exercise": "动手练习",
    "strategy": "学习策略",
}


def current_course_content_filter(course_slug: str):
    """公共讲义覆盖后停用同日 gen: 卡；保留原记录和用户自建资料。"""
    public_days = (
        select(AiLearningChunk.day)
        .where(
            AiLearningChunk.course_slug == course_slug,
            AiLearningChunk.owner_user_id == PUBLIC_OWNER,
            AiLearningChunk.section_type == "knowledge",
        )
        .correlate(None)
    )
    return or_(
        ~AiLearningChunk.anchor.like("gen:%"),
        and_(AiLearningChunk.day.not_in(public_days), AiLearningChunk.content != ""),
    )


def _clear_ai_review(row: AiLearningGeneratedDay) -> None:
    """清空 AI 审查三列（CHG-026）。

    内容一旦被重写（重新生成 / 写入新稿 / 标记失败），旧结论必须失效——
    「上一版的审查意见配新内容」比没有审查更误导。

    ★ 刻意**不碰** ``reviewed_at``：那是**人工**审核（approve / reject）的轨迹，
    与 AI 审查是两件事，清掉会让「已审核时刻」丢失。
    """
    row.ai_review = {}
    row.ai_reviewed_at = None
    row.ai_review_model = ""


def today_iso() -> str:
    """返回今天的 YYYY-MM-DD。"""
    return business_today().isoformat()


def parse_iso(value: str | None) -> date | None:
    """宽松解析 YYYY-MM-DD，失败返回 None（数据来自笔记，需容忍脏值）。"""
    if not value:
        return None
    try:
        y, m, d = (int(x) for x in value.strip().split("-"))
        return date(y, m, d)
    except (ValueError, AttributeError):
        return None


class AiLearningRepository:
    """大模型学习数据访问。"""

    def __init__(self, db: Session):
        """初始化仓储，注入数据库会话。"""
        self.db = db

    def _visible_owners(self, user_id: str) -> list[str]:
        """构造「可见所有者」列表：平台公共卡 ∪ 该用户私有卡。

        ★ 这是取课、取题、门控、检索的**唯一可见性判据**
        （AGENTS.md 第 11 条）。不要改成「公共桶 + 私有桶」两套检索再合并——
        两套 BM25 的 ``idf`` 相对各自语料计算,分数不可比,
        会让公共/私有卡系统性偏斜。

        Args:
            user_id: 调用者身份（必填,见 AGENTS.md 第 7/8 条）。

        Returns:
            ``[PUBLIC_OWNER, user_id]``,供 ``owner_user_id.in_(...)`` 使用。
        """
        return [PUBLIC_OWNER, user_id]

    @staticmethod
    def _slug(course_slug: str | None) -> str:
        return (course_slug or "").strip() or DEFAULT_COURSE_SLUG

    # ==================== Chunk ====================

    def list_chunks(
        self,
        user_id: str,
        day: int | None = None,
        section_type: str | None = None,
        limit: int | None = None,
        course_slug: str = DEFAULT_COURSE_SLUG,
    ) -> list[AiLearningChunk]:
        """按条件获取**该用户可见**的知识卡（公共课程卡 ∪ 本人私有卡）。

        Args:
            user_id: 调用者身份,用于可见性过滤。
            day: 限定课程天数。
            section_type: 限定块类型。
            limit: 结果条数上限。

        Returns:
            按 (day, seq) 升序排列的知识卡列表。
        """
        query = self.db.query(AiLearningChunk).filter(
            AiLearningChunk.owner_user_id.in_(self._visible_owners(user_id)),
            AiLearningChunk.course_slug == self._slug(course_slug),
            current_course_content_filter(self._slug(course_slug)),
        )
        if day is not None:
            query = query.filter(AiLearningChunk.day == day)
        if section_type is not None:
            query = query.filter(AiLearningChunk.section_type == section_type)
        query = query.order_by(AiLearningChunk.day, AiLearningChunk.seq)
        if limit:
            query = query.limit(limit)
        return query.all()

    def get_chunk(self, chunk_id: int, user_id: str) -> AiLearningChunk | None:
        """按 ID 获取**该用户可见**的单张知识卡。

        ★ 必须带可见性条件:仅按数字主键直取就是水平越权
        （与 wrong_questions、get_user_material 同类问题）。
        他人的私有卡与不存在的 ID 一律返回 ``None``,由调用点转 **404**——
        不用 403,避免泄漏 ID 是否存在。

        Args:
            chunk_id: 知识卡主键。
            user_id: 调用者身份。

        Returns:
            可见的知识卡；不可见或不存在返回 ``None``。
        """
        return (
            self.db.query(AiLearningChunk)
            .filter(
                AiLearningChunk.id == chunk_id,
                AiLearningChunk.owner_user_id.in_(self._visible_owners(user_id)),
            )
            .first()
        )

    # ---------- 用户私有资料（CHG-010） ----------

    def list_user_materials(self, user_id: str) -> list[AiLearningChunk]:
        """列出某用户的私有资料卡（不含平台课程卡）。"""
        return (
            self.db.query(AiLearningChunk)
            .filter(AiLearningChunk.owner_user_id == user_id)
            .order_by(AiLearningChunk.day, AiLearningChunk.seq)
            .all()
        )

    def get_user_material(self, chunk_id: int, user_id: str) -> AiLearningChunk | None:
        """
        按 ID 获取**某用户自己**的私有资料卡。

        ★ 必须带 owner_user_id 条件：私有资料按主键直取就是水平越权，
        与 wrong_questions 的 L8 同类问题。
        """
        return (
            self.db.query(AiLearningChunk)
            .filter(
                AiLearningChunk.id == chunk_id,
                AiLearningChunk.owner_user_id == user_id,
            )
            .first()
        )

    def create_user_material(
        self,
        user_id: str,
        day: int,
        section_type: str,
        title: str,
        content: str,
        tags: list[str] | None = None,
    ) -> AiLearningChunk:
        """
        创建一条用户私有资料卡。

        `owner_user_id` 由调用方（service）以已认证会话为准传入，
        请求体不参与该字段——防止越权写入他人空间。
        `anchor` 自动生成且带用户前缀，保证与课程卡、其它用户的卡互不冲突。
        """
        next_seq = (
            self.db.query(AiLearningChunk)
            .filter(
                AiLearningChunk.owner_user_id == user_id,
                AiLearningChunk.day == day,
                AiLearningChunk.section_type == section_type,
            )
            .count()
        )
        row = AiLearningChunk(
            owner_user_id=user_id,
            origin="user",
            course_slug=DEFAULT_COURSE_SLUG,
            day=day,
            section_type=section_type,
            sub_types=[],
            seq=next_seq,
            title=title,
            content=content,
            options=[],
            java_code="",
            tags=list(tags or []),
            is_weak=False,
            source_file="",
            anchor=f"user:{user_id}:{day}:{section_type}:{next_seq}",
            char_count=len(content),
        )
        self.db.add(row)
        repository_commit(self.db)
        self.db.refresh(row)
        return row

    def delete_user_material(self, chunk_id: int, user_id: str) -> bool:
        """删除某用户自己的私有资料卡。课程卡与他人的卡一律删不掉。"""
        row = self.get_user_material(chunk_id, user_id)
        if not row:
            return False
        # 只允许删除私有资料（origin=user），课程卡即便 owner 匹配也不删
        if row.origin != "user":
            return False
        self.db.delete(row)
        repository_commit(self.db)
        return True

    def get_quiz_questions(
        self, day: int, user_id: str, course_slug: str = DEFAULT_COURSE_SLUG,
    ) -> list[AiLearningChunk]:
        """获取某天的全部小测题目（按题号排序）。

        ★ 必须按可见性过滤:否则会把他人「按需生成的私有题」也出给当前用户。

        Args:
            day: 课程天数。
            user_id: 调用者身份。

        Returns:
            该用户可见的题目块列表。
        """
        return (
            self.db.query(AiLearningChunk)
            .filter(
                AiLearningChunk.day == day,
                AiLearningChunk.section_type == "question",
                AiLearningChunk.owner_user_id.in_(self._visible_owners(user_id)),
                AiLearningChunk.course_slug == self._slug(course_slug),
                current_course_content_filter(self._slug(course_slug)),
            )
            .order_by(AiLearningChunk.seq)
            .all()
        )

    def list_lesson_chunks(
        self, day: int, user_id: str, course_slug: str = DEFAULT_COURSE_SLUG,
    ) -> list[AiLearningChunk]:
        """获取某天的学习内容块（按笔记文档顺序：复习 → 知识点 → 练习目标 → 策略）。

        排除 question（小测）与 route（25 天路线表），二者各有独立入口。

        ★ 必须按可见性过滤:否则用户自建的私有资料卡（默认 day=1）会出现在
        所有用户的 Day 1 课程里——这是本次一并修掉的既有越权缺口。

        Args:
            day: 课程天数。
            user_id: 调用者身份。

        Returns:
            该用户可见的内容块列表。
        """
        return (
            self.db.query(AiLearningChunk)
            .filter(
                AiLearningChunk.day == day,
                AiLearningChunk.section_type.in_(LESSON_SECTION_TYPES),
                AiLearningChunk.owner_user_id.in_(self._visible_owners(user_id)),
                AiLearningChunk.course_slug == self._slug(course_slug),
                current_course_content_filter(self._slug(course_slug)),
            )
            .order_by(AiLearningChunk.seq)
            .all()
        )

    def list_lesson_days(
        self, user_id: str, course_slug: str = DEFAULT_COURSE_SLUG,
    ) -> list[int]:
        """获取「该用户可见且有学习内容」的全部课程天数（升序）。

        Args:
            user_id: 调用者身份。

        Returns:
            升序天数列表（公共课程天数 ∪ 本人私有天数）。
        """
        rows = (
            self.db.query(AiLearningChunk.day)
            .filter(
                AiLearningChunk.section_type.in_(LESSON_SECTION_TYPES),
                AiLearningChunk.owner_user_id.in_(self._visible_owners(user_id)),
                AiLearningChunk.course_slug == self._slug(course_slug),
            )
            .distinct()
            .order_by(AiLearningChunk.day)
            .all()
        )
        return [r[0] for r in rows]

    def list_question_days(
        self, user_id: str, course_slug: str = DEFAULT_COURSE_SLUG,
    ) -> list[int]:
        """获取「该用户可见且有题目」的全部课程天数（升序）。

        用于判断某一天是否可出题；公共讲义优先，未覆盖时可使用本人已生效生成内容。

        Args:
            user_id: 调用者身份。

        Returns:
            升序天数列表（公共课程天数 ∪ 本人已生效的生成天数）。
        """
        rows = (
            self.db.query(AiLearningChunk.day)
            .filter(
                AiLearningChunk.section_type == "question",
                AiLearningChunk.owner_user_id.in_(self._visible_owners(user_id)),
                AiLearningChunk.course_slug == self._slug(course_slug),
            )
            .distinct()
            .order_by(AiLearningChunk.day)
            .all()
        )
        return [r[0] for r in rows]

    def has_public_day(self, day: int, course_slug: str = DEFAULT_COURSE_SLUG) -> bool:
        """只读判断 CLI 是否已发布该日公共讲义。"""
        return self.db.query(AiLearningChunk.id).filter(
            AiLearningChunk.day == day,
            AiLearningChunk.course_slug == self._slug(course_slug),
            AiLearningChunk.owner_user_id == PUBLIC_OWNER,
            AiLearningChunk.section_type == "knowledge",
        ).first() is not None

    def list_passed_quiz_days(
        self, user_id: str, course_slug: str = DEFAULT_COURSE_SLUG,
    ) -> list[int]:
        """获取「小测满分通过」的全部天数（升序）。

        通过判据：**3 题全对才进入下一 Day**。未满分留在当天，不算通过。
        故此处要求 quiz_score >= quiz_total。
        """
        rows = (
            self.db.query(AiLearningProgress)
            .filter(
                AiLearningProgress.user_id == user_id,
                AiLearningProgress.course_slug == self._slug(course_slug),
                AiLearningProgress.quiz_taken.is_(True),
                AiLearningProgress.quiz_total.isnot(None),
                AiLearningProgress.quiz_score.isnot(None),
            )
            .order_by(AiLearningProgress.day)
            .all()
        )
        return [
            r.day
            for r in rows
            if r.quiz_total and r.quiz_score is not None and r.quiz_score >= r.quiz_total
        ]

    def get_day_route(self, course_slug: str = DEFAULT_COURSE_SLUG) -> list[dict]:
        """
        获取路线表（来源：该课的 route 块）。无路线块时按已入库的公共课天数合成。

        Returns:
            [{"day": 1, "stage": "基础概念", "topic": "...", "difficulty": "★☆☆"}]
        """
        slug = self._slug(course_slug)
        chunk = (
            self.db.query(AiLearningChunk)
            .filter(
                AiLearningChunk.section_type == "route",
                # 路线表只应来自平台课程卡:用户私有资料不允许写入 route,
                # 固定按 PUBLIC_OWNER 过滤,避免任何私有块影响全局路线。
                AiLearningChunk.owner_user_id == PUBLIC_OWNER,
                AiLearningChunk.course_slug == slug,
            )
            .order_by(AiLearningChunk.day)
            .first()
        )
        if not chunk:
            days = (
                self.db.query(AiLearningChunk.day)
                .filter(
                    AiLearningChunk.owner_user_id == PUBLIC_OWNER,
                    AiLearningChunk.course_slug == slug,
                    AiLearningChunk.section_type.in_(LESSON_SECTION_TYPES),
                )
                .distinct()
                .order_by(AiLearningChunk.day)
                .all()
            )
            return [
                {"day": d[0], "stage": "", "topic": "", "difficulty": ""}
                for d in days
            ]

        rows: list[dict] = []
        stage = ""
        for line in (chunk.content or "").splitlines():
            line = line.strip()
            if not line.startswith("|"):
                continue
            cells = [c.strip() for c in line.strip("|").split("|")]
            if len(cells) < 4 or set(cells[0]) <= {"-", ":", " "}:
                continue
            if cells[0] in ("阶段", "天数"):  # 表头
                continue
            if cells[0]:
                stage = cells[0].replace("**", "")
            day_text = cells[1].replace("**", "")
            m = DAY_RANGE.search(day_text)
            if not m:
                continue
            start = int(m.group(1))
            end = int(m.group(2)) if m.group(2) else start
            for d in range(start, end + 1):
                rows.append(
                    {
                        "day": d,
                        "stage": stage,
                        "topic": cells[2].replace("**", ""),
                        "difficulty": cells[3].replace("**", "") if len(cells) > 3 else "",
                    }
                )

        # 同一 Day 可能被多个区间命中，保留首次出现
        seen: set[int] = set()
        unique: list[dict] = []
        for row in sorted(rows, key=lambda r: r["day"]):
            if row["day"] in seen:
                continue
            seen.add(row["day"])
            unique.append(row)
        return unique

    # ==================== Progress ====================

    def list_progress(
        self, user_id: str, course_slug: str = DEFAULT_COURSE_SLUG,
    ) -> list[AiLearningProgress]:
        """获取全部学习进度（按天数升序）。"""
        return (
            self.db.query(AiLearningProgress)
            .filter(
                AiLearningProgress.user_id == user_id,
                AiLearningProgress.course_slug == self._slug(course_slug),
            )
            .order_by(AiLearningProgress.day)
            .all()
        )

    def get_progress(
        self, day: int, user_id: str, course_slug: str = DEFAULT_COURSE_SLUG,
    ) -> AiLearningProgress | None:
        """获取某天的学习进度。"""
        return (
            self.db.query(AiLearningProgress)
            .filter(
                AiLearningProgress.user_id == user_id,
                AiLearningProgress.course_slug == self._slug(course_slug),
                AiLearningProgress.day == day,
            )
            .first()
        )

    def latest_progress(
        self, user_id: str, course_slug: str = DEFAULT_COURSE_SLUG,
    ) -> AiLearningProgress | None:
        """获取最新一天的学习进度。"""
        return (
            self.db.query(AiLearningProgress)
            .filter(
                AiLearningProgress.user_id == user_id,
                AiLearningProgress.course_slug == self._slug(course_slug),
            )
            .order_by(desc(AiLearningProgress.day))
            .first()
        )

    def save_quiz_result(
        self,
        day: int,
        score: float,
        total: int,
        user_id: str,
        course_slug: str = DEFAULT_COURSE_SLUG,
    ) -> AiLearningProgress | None:
        """
        记录某天的小测成绩（**upsert**）。

        ★ 修复（CHG-010 / 方案 L5）：旧实现在找不到 `(user_id, day)` 进度行时
        **静默 `return None` 而不落库**，导致新用户的第一次小测成绩直接丢失。
        现在无行则创建，保证成绩一定被记录。

        注意：这里刻意不设置 `study_date`——「答对 3 题」不等于「学完了这一天」，
        门控推进只认已通过的小测（见 `list_passed_quiz_days`）。
        """
        slug = self._slug(course_slug)
        row = self.get_progress(day, user_id, course_slug=slug)
        if not row:
            row = AiLearningProgress(
                user_id=user_id,
                course_slug=slug,
                day=day,
                study_date="",
                mastery_status="待评估",
                learned_points=[],
                pending_route=[],
                weak_points=[],
                source_file="",
            )
            self.db.add(row)

        row.quiz_score = score
        row.quiz_total = total
        row.quiz_taken = True
        repository_commit(self.db)
        self.db.refresh(row)
        return row

    def set_review_weak(self, chunk_id: int, user_id: str, is_weak: bool) -> None:
        """
        标记/取消「该用户在此卡上薄弱」（方案 L2 的权威字段）。

        与 chunk.is_weak 的区别：chunk 上的标记是**课程结构属性**（教练预设的
        复习块），本字段才是**用户态**的薄弱点。
        """
        review = self.get_review(chunk_id, user_id=user_id)
        if not review:
            return
        review.is_weak = is_weak
        repository_commit(self.db)

    def save_practice_evidence(
        self, day: int, user_id: str, course_slug: str, evidence: dict,
    ) -> AiLearningProgress:
        row = self.get_progress(day, user_id, course_slug=course_slug)
        if row is None:
            row = AiLearningProgress(user_id=user_id, course_slug=course_slug, day=day)
            self.db.add(row)
        row.practice_evidence = evidence
        repository_commit(self.db)
        self.db.refresh(row)
        return row

    def list_weak_review_titles(self, user_id: str, course_slug: str) -> list[str]:
        rows = self.db.query(AiLearningChunk.title).join(
            AiLearningReview, AiLearningReview.chunk_id == AiLearningChunk.id,
        ).filter(
            AiLearningReview.user_id == user_id,
            AiLearningReview.is_weak.is_(True),
            AiLearningChunk.course_slug == self._slug(course_slug),
            AiLearningChunk.owner_user_id.in_(self._visible_owners(user_id)),
        ).all()
        return sorted({title for (title,) in rows if title})

    # ==================== Review ====================

    def list_due_reviews(
        self,
        user_id: str,
        as_of: str | None = None,
        course_slug: str | None = None,
    ) -> list[tuple[AiLearningReview, AiLearningChunk]]:
        """
        获取到期未复习的知识卡（含 chunk），逾期越久越靠前，薄弱点优先。

        ★ 额外带可见性条件（纵深防御）：复习记录虽按 user_id 过滤,
        但仍要确认所指向的 chunk 对该用户可见,避免历史数据/晋升变更后
        把他人私有卡带出来。

        Args:
            user_id: 调用者身份。
            as_of: 截止日期（YYYY-MM-DD），缺省取今天。
            course_slug: 限定公开课；缺省返回该用户全部课的到期卡。

        Returns:
            [(review, chunk)]，按 (是否薄弱点降序, 逾期天数降序) 排列
        """
        as_of = as_of or today_iso()
        filters = [
            AiLearningReview.user_id == user_id,
            AiLearningReview.status == "pending",
            AiLearningReview.due_date <= as_of,
            AiLearningChunk.owner_user_id.in_(self._visible_owners(user_id)),
        ]
        if course_slug is not None:
            filters.append(AiLearningChunk.course_slug == self._slug(course_slug))
        rows = (
            self.db.query(AiLearningReview, AiLearningChunk)
            .join(AiLearningChunk, AiLearningReview.chunk_id == AiLearningChunk.id)
            .filter(*filters)
            .all()
        )

        def sort_key(item: tuple[AiLearningReview, AiLearningChunk]) -> tuple:
            review, chunk = item
            due = parse_iso(review.due_date)
            overdue = (parse_iso(as_of) - due).days if due else 0
            return (1 if chunk.is_weak or review.is_weak else 0, overdue)

        return sorted(rows, key=sort_key, reverse=True)

    def complete_review(
        self,
        chunk_id: int,
        user_id: str,
        reviewed_on: str | None = None,
        outcome: str = "remembered",
    ) -> AiLearningReview | None:
        """
        标记复习完成并推进间隔。

        推进规则：间隔前进一格；薄弱点卡的间隔上限为 WEAK_INTERVAL_CAP 天。
        """
        review = (
            self.db.query(AiLearningReview)
            .filter(
                AiLearningReview.user_id == user_id,
                AiLearningReview.chunk_id == chunk_id,
            )
            .first()
        )
        if not review:
            return None

        chunk = self.get_chunk(chunk_id, user_id=user_id)
        if chunk is None:
            return None
        if outcome not in ("remembered", "partial", "forgot"):
            raise ValueError("复习结果必须为 remembered / partial / forgot。")
        is_weak = bool(chunk.is_weak)
        reviewed_on = reviewed_on or today_iso()
        if review.last_reviewed_at == reviewed_on:
            return review  # 同日重试幂等，不因重复点击或网络重发延长间隔。
        if review.due_date > reviewed_on:
            raise ValueError("这张卡尚未到期，请在到期后提交回忆结果。")

        current = review.interval_days or 1
        # 找到当前档位并前进一格
        try:
            idx = REVIEW_INTERVALS.index(current)
        except ValueError:
            idx = -1
        next_interval = REVIEW_INTERVALS[min(idx + 1, len(REVIEW_INTERVALS) - 1)]
        if is_weak:
            next_interval = min(next_interval, WEAK_INTERVAL_CAP)
        if outcome == "partial":
            next_interval = min(current, 2)
        elif outcome == "forgot":
            next_interval = 1

        base = parse_iso(reviewed_on) or business_today()
        # 比较到期日和计数，保证两个会话提交同一次到期任务时只有一个推进。
        self.db.query(AiLearningReview).filter(
            AiLearningReview.id == review.id,
            AiLearningReview.user_id == user_id,
            AiLearningReview.due_date == review.due_date,
            AiLearningReview.review_count == review.review_count,
        ).update({
            "interval_days": next_interval,
            "review_count": (review.review_count or 0) + 1,
            "last_reviewed_at": reviewed_on,
            "due_date": (base + timedelta(days=next_interval)).isoformat(),
            "status": "pending",
            "is_weak": outcome != "remembered",
        }, synchronize_session=False)

        repository_commit(self.db)
        self.db.refresh(review)
        return review

    def get_review(self, chunk_id: int, user_id: str) -> AiLearningReview | None:
        """获取某张卡的复习调度记录。"""
        return (
            self.db.query(AiLearningReview)
            .filter(
                AiLearningReview.user_id == user_id,
                AiLearningReview.chunk_id == chunk_id,
            )
            .first()
        )

    def count_reviews(self, user_id: str) -> dict[str, int]:
        """统计复习项数量。"""
        total = (
            self.db.query(AiLearningReview)
            .filter(AiLearningReview.user_id == user_id)
            .count()
        )
        due = len(self.list_due_reviews(user_id=user_id))
        return {"total": total, "due": due, "pending": total - due}

    # ==================== 按需生成的 Day 课程 ====================
    #
    # 本段只负责「生成态记录」与「生成物的物化/清除」两块数据访问。
    # 状态流转、并发分流、LLM 调用一律在 service 层编排（分层不越界）。

    def get_generated_day(
        self,
        user_id: str,
        day: int,
        course_slug: str = DEFAULT_COURSE_SLUG,
    ) -> AiLearningGeneratedDay | None:
        """获取某用户某天的生成记录。

        ★ 必须同时带 user_id 与 day 条件:生成物**永远是私有的**,
        只按 day 查会把他人生成的课程串出来。

        Args:
            user_id: 归属用户。
            day: 课程天数。

        Returns:
            生成记录；不存在返回 ``None``。
        """
        return (
            self.db.query(AiLearningGeneratedDay)
            .filter(
                AiLearningGeneratedDay.user_id == user_id,
                AiLearningGeneratedDay.course_slug == self._slug(course_slug),
                AiLearningGeneratedDay.day == day,
            )
            .first()
        )

    def create_generated_day(
        self,
        user_id: str,
        day: int,
        topic: str = "",
        stage: str = "",
        difficulty: str = "",
        started_at: datetime | None = None,
        course_slug: str = DEFAULT_COURSE_SLUG,
    ) -> AiLearningGeneratedDay:
        """插入一条 ``generating`` 占位记录并**立即提交**。

        ★ 先落库再调 LLM 是并发保护的关键:并发请求会撞
        ``(user_id, day)`` 唯一约束,由调用方捕获 ``IntegrityError`` 分流,
        从而避免对同一天重复付费调用大模型。

        Args:
            user_id: 归属用户。
            day: 课程天数。
            topic: 学习主题（取自 25 天路线表）。
            stage: 所属阶段。
            difficulty: 难度。
            started_at: 开始生成的时刻；缺省取当前 UTC 时间。

        Returns:
            新建的生成记录。

        Raises:
            IntegrityError: 该 ``(user_id, day)`` 已有记录（并发或已生成过）。
        """
        row = AiLearningGeneratedDay(
            user_id=user_id,
            course_slug=self._slug(course_slug),
            day=day,
            status=STATUS_GENERATING,
            generation_version=1,
            topic=topic,
            stage=stage,
            difficulty=difficulty,
            content_json={},
            quiz=[],
            raw_llm_output="",
            error_message="",
            generating_started_at=started_at or datetime.utcnow(),
        )
        self.db.add(row)
        repository_commit(self.db)
        self.db.refresh(row)
        return row

    def restart_generated(
        self, user_id: str, day: int, course_slug: str = DEFAULT_COURSE_SLUG,
        *, expected_status: str | None = None, expected_version: int | None = None,
    ) -> int | None:
        """把记录重置回 ``generating``,用于超时接管、失败重试与手动重新生成。

        ★ 会**清空** ``content_json`` / ``quiz`` / ``raw_llm_output``：
        重新生成意味着旧稿作废。若不清空,「已生效 → 重新生成失败」之后
        旧稿仍留在库里,``approve`` 就可能把上一版内容再物化一遍。

        ★ 同时清空 ``ai_review`` 三列（CHG-026）:内容一被重写,旧结论必须失效。
        **不要动** ``reviewed_at``——那是**人工**审核（approve / reject）的轨迹,
        与 AI 审查是两件事。

        Args:
            user_id: 归属用户。
            day: 课程天数。

        Returns:
            本次 CAS 授权的版本整数；不存在或状态/版本变化返回 ``None``。
        """
        row = self.get_generated_day(user_id, day, course_slug=course_slug)
        if row is None:
            return None
        version = start_batch(self.db, row, {
            "status": STATUS_GENERATING, "generating_started_at": datetime.utcnow(),
            "error_message": "", "content_json": {}, "quiz": [], "raw_llm_output": "",
            "ai_review": {}, "ai_reviewed_at": None, "ai_review_model": "",
        }, expected_status=expected_status, expected_version=expected_version)
        if version is None:
            return None
        repository_commit(self.db)
        return version

    def save_generated_content(
        self,
        user_id: str,
        day: int,
        content_json: dict,
        quiz: list,
        raw_llm_output: str,
        course_slug: str = DEFAULT_COURSE_SLUG,
    ) -> AiLearningGeneratedDay | None:
        """写入生成结果并把状态推进到 ``pending_review``（待人工审核）。

        ★ 此步**不写 chunk 表**:在审核通过前,内容对取课/取题/门控完全不可见。

        ★ 同时清空 ``ai_review`` 三列（CHG-026）:新稿尚未被审查过,
        上一稿的结论写在新稿上比没有结论更误导。

        Args:
            user_id: 归属用户。
            day: 课程天数。
            content_json: 结构化正文。
            quiz: 小测题目（含答案与解析）。
            raw_llm_output: LLM 原始输出。

        Returns:
            更新后的记录；不存在返回 ``None``。
        """
        row = self.get_generated_day(user_id, day, course_slug=course_slug)
        if row is None:
            return None
        row.status = STATUS_PENDING_REVIEW
        row.content_json = content_json
        row.quiz = quiz
        row.raw_llm_output = raw_llm_output
        row.error_message = ""
        _clear_ai_review(row)
        repository_commit(self.db)
        self.db.refresh(row)
        return row

    def set_generated_failed(
        self,
        user_id: str,
        day: int,
        error_message: str,
        course_slug: str = DEFAULT_COURSE_SLUG,
    ) -> AiLearningGeneratedDay | None:
        """标记生成失败（LLM 调用或校验失败）。下次请求可显式重试。

        ★ 同时**清空** ``content_json`` / ``quiz`` / ``raw_llm_output``:
        失败意味着本次没有可用产物,必须杜绝「失败后把更早的旧稿当成这次的结果
        去 approve」。与 ``restart_generated`` 保持同一口径。

        ★ 同时清空 ``ai_review`` 三列（CHG-026）:失败态不得展示上一版的审查结论。

        Args:
            user_id: 归属用户。
            day: 课程天数。
            error_message: 失败原因,用于前端提示与排查。

        Returns:
            更新后的记录；不存在返回 ``None``。
        """
        row = self.get_generated_day(user_id, day, course_slug=course_slug)
        if row is None:
            return None
        row.status = STATUS_FAILED
        row.error_message = (error_message or "")[:2000]
        row.content_json = {}
        row.quiz = []
        row.raw_llm_output = ""
        _clear_ai_review(row)
        repository_commit(self.db)
        self.db.refresh(row)
        return row

    def set_generated_active(
        self,
        user_id: str,
        day: int,
        reviewed_at: datetime | None = None,
        course_slug: str = DEFAULT_COURSE_SLUG,
    ) -> AiLearningGeneratedDay | None:
        """把状态推进到 ``active``（审核通过且已物化）。

        Args:
            user_id: 归属用户。
            day: 课程天数。
            reviewed_at: 审核时刻；缺省取当前 UTC 时间。

        Returns:
            更新后的记录；不存在返回 ``None``。
        """
        row = self.get_generated_day(user_id, day, course_slug=course_slug)
        if row is None:
            return None
        row.status = STATUS_ACTIVE
        row.reviewed_at = reviewed_at or datetime.utcnow()
        repository_commit(self.db)
        self.db.refresh(row)
        return row

    def set_generated_rejected(
        self,
        user_id: str,
        day: int,
        reviewed_at: datetime | None = None,
        course_slug: str = DEFAULT_COURSE_SLUG,
    ) -> AiLearningGeneratedDay | None:
        """把状态置为 ``rejected``（人工弃用,不自动重生）。

        Args:
            user_id: 归属用户。
            day: 课程天数。
            reviewed_at: 审核时刻；缺省取当前 UTC 时间。

        Returns:
            更新后的记录；不存在返回 ``None``。
        """
        row = self.get_generated_day(user_id, day, course_slug=course_slug)
        if row is None:
            return None
        row.status = STATUS_REJECTED
        row.reviewed_at = reviewed_at or datetime.utcnow()
        repository_commit(self.db)
        self.db.refresh(row)
        return row

    def set_generated_review(
        self,
        user_id: str,
        day: int,
        review: dict,
        model: str,
        reviewed_at: datetime | None = None,
        course_slug: str = DEFAULT_COURSE_SLUG,
    ) -> AiLearningGeneratedDay | None:
        """写入 AI 审查结论（CHG-026）。

        ★ 只写 ``ai_review`` 三列，**不改** ``status`` 与 ``reviewed_at``：
        AI 审查只出建议，不门控、不影响人工审核轨迹。

        Args:
            user_id: 归属用户。
            day: 课程天数。
            review: 归一化后的审查结论（``normalize_review`` 的输出）。
            model: 执行审查的模型名。
            reviewed_at: 审查时刻；缺省取当前 UTC 时间。

        Returns:
            更新后的记录；不存在返回 ``None``。
        """
        row = self.get_generated_day(user_id, day, course_slug=course_slug)
        if row is None:
            return None
        row.ai_review = review or {}
        row.ai_reviewed_at = reviewed_at or datetime.utcnow()
        row.ai_review_model = model or ""
        repository_commit(self.db)
        self.db.refresh(row)
        return row

    def replace_generated_chunks(
        self,
        user_id: str,
        day: int,
        chunks: list[dict],
        course_slug: str = DEFAULT_COURSE_SLUG,
    ) -> int:
        """把某天的生成物**整体替换**为该用户的私有 chunk,返回写入条数。

        先按 anchor 前缀删除旧的生成物,再插入新的,最后一次性提交——
        这样 approve 可被重复调用（幂等）而不会产生重复卡片,
        「重新生成」也不会让新旧两份内容同时生效。

        ★ 只动 ``anchor`` 以 ``gen:<uid>:<day>:`` 开头的行:
        平台课程卡 owner 为 ``__public__``、用户自建资料用 ``user:`` 前缀,
        两者都不会被误删。

        Args:
            user_id: 归属用户。
            day: 课程天数。
            chunks: 每项含 ``section_type`` / ``seq`` / ``title`` / ``content``,
                可选 ``options`` / ``tags`` / ``sub_types``。

        Returns:
            实际写入的 chunk 条数。
        """
        slug = self._slug(course_slug)
        existing = {c.anchor: c for c in self.list_generated_chunks(user_id, day, course_slug=slug, include_archived=True)}
        retained = set()
        for item in chunks:
            section_type = item["section_type"]
            seq = int(item.get("seq") or 0)
            anchor = generated_anchor(user_id, day, section_type, seq)
            retained.add(anchor)
            row = existing.get(anchor)
            if row is None:
                row = AiLearningChunk(owner_user_id=user_id, origin="user", course_slug=slug,
                    day=day, section_type=section_type, seq=seq, anchor=anchor)
                self.db.add(row)
            row.title = item.get("title") or ""
            row.content = item.get("content") or ""
            row.sub_types = list(item.get("sub_types") or [])
            row.options = list(item.get("options") or [])
            row.tags = list(item.get("tags") or [])
            row.java_code = ""
            row.is_weak = section_type == "review"
            row.source_file = ""
            row.char_count = len(row.content)
        for anchor, row in existing.items():
            if anchor not in retained:
                # Historical review FKs must keep their card identity.
                if self.db.query(AiLearningReview.id).filter(AiLearningReview.chunk_id == row.id).first():
                    row.content = ""
                    row.char_count = 0
                else:
                    self.db.delete(row)
        repository_commit(self.db)
        return len(chunks)

    def delete_generated_chunks(
        self,
        user_id: str,
        day: int,
        commit: bool = True,
        course_slug: str = DEFAULT_COURSE_SLUG,
    ) -> int:
        """删除某用户某天的全部生成物 chunk,返回删除条数。

        Args:
            user_id: 归属用户。
            day: 课程天数。
            commit: 是否立即提交；批量替换场景传 ``False`` 由调用方统一提交。

        Returns:
            实际删除的 chunk 条数。
        """
        rows = self.list_generated_chunks(user_id, day, course_slug=course_slug, include_archived=True)
        deleted = 0
        for row in rows:
            if self.db.query(AiLearningReview.id).filter(AiLearningReview.chunk_id == row.id).first():
                row.content = ""
                row.char_count = 0
            else:
                self.db.delete(row)
            deleted += 1
        if commit:
            repository_commit(self.db)
        return int(deleted or 0)

    def list_generated_chunks(
        self, user_id: str, day: int, course_slug: str = DEFAULT_COURSE_SLUG, *, include_archived: bool = False,
    ) -> list[AiLearningChunk]:
        """列出某用户某天**由生成物化而来**的 chunk（按 ``gen:`` 前缀识别）。

        与 ``list_lesson_chunks`` 的区别：后者返回「该天可见的全部内容」
        （可能含平台课程卡和他人的），本方法只返回本人生成的那一份,
        用于物化后的后置处理（例如补复习调度）。

        Args:
            user_id: 归属用户。
            day: 课程天数。

        Returns:
            该用户该天生成的 chunk 列表（按 seq 升序）。
        """
        rows = (
            self.db.query(AiLearningChunk)
            .filter(
                AiLearningChunk.owner_user_id == user_id,
                AiLearningChunk.course_slug == self._slug(course_slug),
                AiLearningChunk.anchor.like(generated_anchor_like(user_id, day)),
            )
            .order_by(AiLearningChunk.seq)
            .all()
        )

        return rows if include_archived else [r for r in rows if r.content]

    def ensure_review(
        self,
        user_id: str,
        chunk_id: int,
        due_date: str,
        interval_days: int = 1,
        is_weak: bool = False,
    ) -> bool:
        """为某张卡补一条复习调度（幂等：已存在则原样保留,不覆盖用户进度）。

        生成的 Day 内容同样应当进入间隔复习,否则「学过就忘」而系统不会提醒。

        Args:
            user_id: 归属用户。
            chunk_id: 知识卡 ID。
            due_date: 首次到期日（YYYY-MM-DD）。
            interval_days: 初始间隔天数。
            is_weak: 是否标记为该用户的薄弱点。

        Returns:
            本次是否新建了复习行（``False`` 表示已存在）。
        """
        if self.get_review(chunk_id, user_id=user_id) is not None:
            return False
        self.db.add(
            AiLearningReview(
                user_id=user_id,
                chunk_id=chunk_id,
                due_date=due_date,
                interval_days=interval_days,
                status="pending",
                is_weak=is_weak,
            )
        )
        repository_commit(self.db)
        return True

    # ==================== 按课播种 ====================

    def get_seed(self, user_id: str, course_slug: str = DEFAULT_COURSE_SLUG) -> AiLearningSeed | None:
        """该用户该课是否已播种。判据是本表，不是 users.seeded_at。"""
        return (
            self.db.query(AiLearningSeed)
            .filter(
                AiLearningSeed.user_id == user_id,
                AiLearningSeed.course_slug == self._slug(course_slug),
            )
            .first()
        )

    def mark_seeded(self, user_id: str, course_slug: str = DEFAULT_COURSE_SLUG) -> AiLearningSeed:
        """写入播种行（调用方保证尚未存在）。"""
        row = AiLearningSeed(user_id=user_id, course_slug=self._slug(course_slug))
        self.db.add(row)
        self.db.flush()
        return row
