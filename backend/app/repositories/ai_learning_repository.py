"""
大模型学习仓储层：封装三张表的数据访问。

分层约定：Agent 不直接操作数据库，一律经 service / repository。
"""

from __future__ import annotations

import logging
import re
from datetime import date, timedelta

from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.models.ai_learning import (
    AiLearningChunk,
    AiLearningProgress,
    AiLearningReview,
    PUBLIC_OWNER,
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


def today_iso() -> str:
    """返回今天的 YYYY-MM-DD。"""
    return date.today().isoformat()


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

    # ==================== Chunk ====================

    def list_chunks(
        self,
        day: int | None = None,
        section_type: str | None = None,
        limit: int | None = None,
    ) -> list[AiLearningChunk]:
        """按条件获取知识卡。"""
        query = self.db.query(AiLearningChunk)
        if day is not None:
            query = query.filter(AiLearningChunk.day == day)
        if section_type is not None:
            query = query.filter(AiLearningChunk.section_type == section_type)
        query = query.order_by(AiLearningChunk.day, AiLearningChunk.seq)
        if limit:
            query = query.limit(limit)
        return query.all()

    def get_chunk(self, chunk_id: int) -> AiLearningChunk | None:
        """按 ID 获取单张知识卡。"""
        return self.db.query(AiLearningChunk).filter(AiLearningChunk.id == chunk_id).first()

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
        self.db.commit()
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
        self.db.commit()
        return True

    def get_quiz_questions(self, day: int) -> list[AiLearningChunk]:
        """获取某天的全部小测题目（按题号排序）。"""
        return (
            self.db.query(AiLearningChunk)
            .filter(
                AiLearningChunk.day == day,
                AiLearningChunk.section_type == "question",
            )
            .order_by(AiLearningChunk.seq)
            .all()
        )

    def list_lesson_chunks(self, day: int) -> list[AiLearningChunk]:
        """获取某天的学习内容块（按笔记文档顺序：复习 → 知识点 → 练习目标 → 策略）。

        排除 question（小测）与 route（25 天路线表），二者各有独立入口。
        """
        return (
            self.db.query(AiLearningChunk)
            .filter(
                AiLearningChunk.day == day,
                AiLearningChunk.section_type.in_(LESSON_SECTION_TYPES),
            )
            .order_by(AiLearningChunk.seq)
            .all()
        )

    def list_lesson_days(self) -> list[int]:
        """获取「存在学习内容」的全部课程天数（升序）。"""
        rows = (
            self.db.query(AiLearningChunk.day)
            .filter(AiLearningChunk.section_type.in_(LESSON_SECTION_TYPES))
            .distinct()
            .order_by(AiLearningChunk.day)
            .all()
        )
        return [r[0] for r in rows]

    def list_question_days(self) -> list[int]:
        """获取「存在小测题目」的全部课程天数（升序）。

        用于判断某一天是否可出题——笔记只覆盖 Day 1-4，
        之后的天数虽在 25 天路线里但没有任何题目。
        """
        rows = (
            self.db.query(AiLearningChunk.day)
            .filter(AiLearningChunk.section_type == "question")
            .distinct()
            .order_by(AiLearningChunk.day)
            .all()
        )
        return [r[0] for r in rows]

    def list_passed_quiz_days(self, user_id: str) -> list[int]:
        """获取「小测满分通过」的全部天数（升序）。

        通过判据对齐笔记的学习策略：**3 题全对才进入下一 Day**，
        答对 2 题「原地复习」、≤1 题「重讲该天」，均不算通过。
        故此处要求 quiz_score >= quiz_total。
        """
        rows = (
            self.db.query(AiLearningProgress)
            .filter(
                AiLearningProgress.user_id == user_id,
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

    def get_day_route(self) -> list[dict]:
        """
        获取 25 天路线（来源：Day1 的 route 块，内含完整表格）。

        Returns:
            [{"day": 1, "stage": "基础概念", "topic": "...", "difficulty": "★☆☆"}]
        """
        chunk = (
            self.db.query(AiLearningChunk)
            .filter(AiLearningChunk.section_type == "route")
            .order_by(AiLearningChunk.day)
            .first()
        )
        if not chunk:
            return []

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

    def list_progress(self, user_id: str) -> list[AiLearningProgress]:
        """获取全部学习进度（按天数升序）。"""
        return (
            self.db.query(AiLearningProgress)
            .filter(AiLearningProgress.user_id == user_id)
            .order_by(AiLearningProgress.day)
            .all()
        )

    def get_progress(self, day: int, user_id: str) -> AiLearningProgress | None:
        """获取某天的学习进度。"""
        return (
            self.db.query(AiLearningProgress)
            .filter(
                AiLearningProgress.user_id == user_id,
                AiLearningProgress.day == day,
            )
            .first()
        )

    def latest_progress(self, user_id: str) -> AiLearningProgress | None:
        """获取最新一天的学习进度。"""
        return (
            self.db.query(AiLearningProgress)
            .filter(AiLearningProgress.user_id == user_id)
            .order_by(desc(AiLearningProgress.day))
            .first()
        )

    def save_quiz_result(
        self,
        day: int,
        score: float,
        total: int,
        user_id: str,
    ) -> AiLearningProgress | None:
        """
        记录某天的小测成绩（**upsert**）。

        ★ 修复（CHG-010 / 方案 L5）：旧实现在找不到 `(user_id, day)` 进度行时
        **静默 `return None` 而不落库**，导致新用户的第一次小测成绩直接丢失。
        现在无行则创建，保证成绩一定被记录。

        注意：这里刻意不设置 `study_date`——「答对 3 题」不等于「学完了这一天」，
        门控推进只认已通过的小测（见 `list_passed_quiz_days`）。
        """
        row = self.get_progress(day, user_id)
        if not row:
            row = AiLearningProgress(
                user_id=user_id,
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
        self.db.commit()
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
        self.db.commit()

    # ==================== Review ====================

    def list_due_reviews(
        self,
        user_id: str,
        as_of: str | None = None,
    ) -> list[tuple[AiLearningReview, AiLearningChunk]]:
        """
        获取到期未复习的知识卡（含 chunk），逾期越久越靠前，薄弱点优先。

        Returns:
            [(review, chunk)]，按 (是否薄弱点降序, 逾期天数降序) 排列
        """
        as_of = as_of or today_iso()
        rows = (
            self.db.query(AiLearningReview, AiLearningChunk)
            .join(AiLearningChunk, AiLearningReview.chunk_id == AiLearningChunk.id)
            .filter(
                AiLearningReview.user_id == user_id,
                AiLearningReview.status == "pending",
                AiLearningReview.due_date <= as_of,
            )
            .all()
        )

        def sort_key(item: tuple[AiLearningReview, AiLearningChunk]) -> tuple:
            review, chunk = item
            due = parse_iso(review.due_date)
            overdue = (parse_iso(as_of) - due).days if due else 0
            return (1 if chunk.is_weak else 0, overdue)

        return sorted(rows, key=sort_key, reverse=True)

    def complete_review(
        self,
        chunk_id: int,
        user_id: str,
        reviewed_on: str | None = None,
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

        chunk = self.get_chunk(chunk_id)
        is_weak = bool(chunk and chunk.is_weak)
        reviewed_on = reviewed_on or today_iso()

        current = review.interval_days or 1
        # 找到当前档位并前进一格
        try:
            idx = REVIEW_INTERVALS.index(current)
        except ValueError:
            idx = -1
        next_interval = REVIEW_INTERVALS[min(idx + 1, len(REVIEW_INTERVALS) - 1)]
        if is_weak:
            next_interval = min(next_interval, WEAK_INTERVAL_CAP)

        base = parse_iso(reviewed_on) or date.today()
        review.interval_days = next_interval
        review.review_count = (review.review_count or 0) + 1
        review.last_reviewed_at = reviewed_on
        review.due_date = (base + timedelta(days=next_interval)).isoformat()
        review.status = "pending"

        self.db.commit()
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
