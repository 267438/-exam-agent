"""
大模型学习服务：编排检索、进度、问答上下文、小测判分与间隔复习。

职责边界：
- 不直接调用 LLM 之外的 IO；所有落库经 repository。
- 判分结果写 wrong_questions（复用既有错题本），module="大模型学习"。
"""

from __future__ import annotations

import logging
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.core.config import settings
from app.prompts.ai_learning_prompt import (
    QUIZ_GRADING_PROMPT,
    build_knowledge_block,
)
from app.repositories.ai_learning_repository import (
    REVIEW_INTERVALS,
    SECTION_LABELS,
    WEAK_INTERVAL_CAP,
    AiLearningRepository,
    parse_iso,
    today_iso,
)
from app.repositories.wrong_question_repository import WrongQuestionRepository
from app.models.ai_learning import AiLearningProgress, AiLearningReview
from app.services.llm_plan_helper import parse_llm_json
from app.services.llm_service import llm_service
from app.services.retriever import RetrievedChunk, retriever

logger = logging.getLogger(__name__)

MODULE_NAME = "大模型学习"


class AiLearningService:
    """大模型学习教练服务。"""

    # ==================== 用户基线播种 ====================

    def ensure_user_seeded(self, db: Session, user_id: str) -> bool:
        """
        为新用户播种学习基线（幂等）。

        幂等依据是 `users.seeded_at` 而非「查 progress 是否为空」——
        后者会让用户主动清空进度后被反复重置。

        播种两类数据（缺一不可）：
        1. `ai_learning_progress` Day 1 行 —— 否则 `save_quiz_result` 找不到行，
           会静默丢弃小测成绩（方案 L5）。
        2. `ai_learning_review` 行 —— 否则「到期复习」列表长期为空，
           直到第一次小测才建出 review 行（方案 L12）。

        ★ 刻意不播种任何 `quiz_score`：新用户必须从 Day 1 开始，
        绝不能继承原学习者的成绩。

        Returns:
            本次是否执行了播种（False 表示此前已播种过或用户不存在）。
        """
        from app.repositories.user_repository import UserRepository

        user_repo = UserRepository(db)
        user = user_repo.get_by_id(user_id)
        if not user or user.seeded_at is not None:
            return False

        repo = AiLearningRepository(db)

        # ① Day 1 的进度行（study_date 留空表示「尚未开始」，
        #    这样 get_progress_summary 的 max_unlocked_day 为 0 → Day 1 解锁）
        if repo.get_progress(1, user_id) is None:
            db.add(
                AiLearningProgress(
                    user_id=user_id,
                    day=1,
                    study_date="",
                    mastery_status="待评估",
                    learned_points=[],
                    pending_route=[],
                    weak_points=[],
                    source_file="",
                )
            )

        # ② 复习调度：只播种 **Day 1** 的公共 knowledge / 课程 review 卡。
        #
        # ★ 为什么限定 Day 1：课程有「教学节奏门控」约定（不提前推进到下一 Day，
        # 见 CHANGELOG 第四节）。若一次性把 Day 1-4 的卡全播种，新用户刚注册就会
        # 看到 16 条跨 4 天的到期复习，与「Day 1 才解锁」的进度自相矛盾，
        # 也会在注入 prompt 的进度摘要里谎报「有 16 项到期」。
        # 后续各天的复习行由小测判分（_reschedule_after_quiz）与学习推进自然产生。
        #
        # 到期日 = 明天，而非今天：新用户不应一注册就看到一堆「已逾期」项。
        base = (date.today() + timedelta(days=1)).isoformat()
        cards = repo.list_chunks(day=1, section_type="knowledge") + repo.list_chunks(
            day=1, section_type="review"
        )
        for card in cards:
            if repo.get_review(card.id, user_id=user_id) is not None:
                continue
            db.add(
                AiLearningReview(
                    user_id=user_id,
                    chunk_id=card.id,
                    due_date=base,
                    interval_days=1,
                    status="pending",
                    # 课程「复习块」本身就是教练预设的高遗忘风险点 → 一并对该用户生效
                    is_weak=bool(card.is_weak),
                )
            )

        db.flush()
        user_repo.mark_seeded(user)
        logger.info("已为用户 %s 播种学习基线（Day 1 共 %d 张复习卡）", user_id, len(cards))
        return True

    # ==================== 检索与问答 ====================

    def search(
        self,
        db: Session,
        query: str,
        user_id: str,
        top_k: int | None = None,
    ) -> list[RetrievedChunk]:
        """检索知识卡（仅限该用户可见范围：公共课程 ∪ 本人私有资料）。"""
        return retriever.search(db=db, query=query, user_id=user_id, top_k=top_k)

    def build_progress_context(self, db: Session, user_id: str) -> dict:
        """
        汇总学习者进度，供知识块渲染。

        包含 max_unlocked_day —— 教学节奏门控的依据：
        取「已学习完成的最大天数」，即禁止讲授该天之后的内容。
        """
        repo = AiLearningRepository(db)
        rows = repo.list_progress(user_id=user_id)

        learned_days = sorted({r.day for r in rows if r.study_date})
        weak_points = _dedupe_weak_points(rows)

        last_study_date = ""
        dates = [r.study_date for r in rows if r.study_date]
        if dates:
            last_study_date = max(dates)

        days_since_last = None
        parsed = parse_iso(last_study_date)
        if parsed:
            days_since_last = (date.today() - parsed).days

        # 最新的非空「间隔说明」（Day 3 有、Day 4 为空，需向前回溯）
        progress_notes = []
        for r in sorted(rows, key=lambda x: x.day, reverse=True):
            if r.interval_note:
                progress_notes.append(r.interval_note)
                break

        max_unlocked_day = max(learned_days) if learned_days else 0
        review_stats = repo.count_reviews(user_id=user_id)

        return {
            "learned_days": learned_days,
            "last_study_date": last_study_date,
            "days_since_last": days_since_last,
            "weak_points": weak_points,
            "progress_notes": progress_notes,
            "max_unlocked_day": max_unlocked_day,
            "review_due": review_stats["due"],
            "review_total": review_stats["total"],
        }

    def build_knowledge_block(
        self,
        db: Session,
        query: str,
        user_id: str,
        top_k: int | None = None,
        with_progress: bool = True,
    ) -> tuple[str, list[RetrievedChunk]]:
        """
        构造注入 system prompt 的知识块。

        Returns:
            (知识块文本, 命中的知识卡列表)
        """
        chunks = self.search(db, query, user_id=user_id, top_k=top_k)
        progress = self.build_progress_context(db, user_id) if with_progress else None
        block = build_knowledge_block(
            chunks=chunks,
            progress=progress,
            max_context_chars=settings.ai_learning_max_context_chars,
        )
        return block, chunks

    @staticmethod
    def extract_sources(chunks: list[RetrievedChunk]) -> list[dict]:
        """把命中的知识卡转换为 API 响应里的 sources 结构。"""
        return [
            {
                "chunk_id": c.chunk_id,
                "day": c.day,
                "title": c.title,
                "section_type": c.section_type,
                "sub_types": c.sub_types,
                "score": c.score,
                "is_weak": c.is_weak,
                "truncated": c.truncated,
                "citation": c.citation,
            }
            for c in chunks
        ]

    # ==================== 进度与路线 ====================

    def get_progress_summary(self, db: Session, user_id: str) -> dict:
        """进度总览，含 25 天路线与各 Day 状态。"""
        repo = AiLearningRepository(db)
        ctx = self.build_progress_context(db, user_id)
        rows = {r.day: r for r in repo.list_progress(user_id=user_id)}
        route = repo.get_day_route()
        max_unlocked = ctx["max_unlocked_day"]

        days: list[dict] = []
        for item in route:
            day = item["day"]
            row = rows.get(day)
            if row and row.study_date:
                status = "done"
            elif day <= max_unlocked:
                status = "done"
            elif day == max_unlocked + 1:
                status = "unlocked"
            else:
                status = "locked"
            days.append(
                {
                    **item,
                    "status": status,
                    "study_date": row.study_date if row else "",
                    "quiz_score": row.quiz_score if row else None,
                    "quiz_total": row.quiz_total if row else None,
                    "learned_count": len(row.learned_points or []) if row else 0,
                }
            )

        # 路线表可能未覆盖全部天（笔记只到 Day 25），补齐缺失天数
        known = {d["day"] for d in days}
        for day in range(1, 26):
            if day not in known:
                days.append(
                    {
                        "day": day,
                        "stage": "",
                        "topic": "",
                        "difficulty": "",
                        "status": "done" if day <= max_unlocked else "locked",
                        "study_date": "",
                        "quiz_score": None,
                        "quiz_total": None,
                        "learned_count": 0,
                    }
                )
        days.sort(key=lambda d: d["day"])

        return {
            "current_day": max_unlocked,
            "max_unlocked_day": max_unlocked,
            "total_days": 25,
            "last_study_date": ctx["last_study_date"],
            "days_since_last": ctx["days_since_last"],
            "learned_count": len(ctx["learned_days"]),
            "weak_points": ctx["weak_points"],
            "progress_notes": ctx["progress_notes"],
            "review_due": ctx["review_due"],
            "review_total": ctx["review_total"],
            "days": days,
        }

    # ==================== 出题与判分 ====================

    def get_current_quiz_day(
        self,
        db: Session,
        user_id: str,
    ) -> tuple[int, bool]:
        """
        计算「当前应练习的 Day」，取代原先「按到期复习选天」的规则。

        规则（对齐笔记《学习策略说明》：3 题全对才能进入下一 Day）：
        1. 已通过（满分）过小测的天 → 下一日 = max(已通过天数) + 1；
        2. 从未通过任何小测 → 取已解锁的最大天数（即正在学的那一天），
           无进度则从第一天开始；
        3. 算出的天若没有题目（笔记只到 Day N），说明已练完所有已生成内容，
           回退到「最后一天有题目的 Day」并置 all_done=True。

        Returns:
            (天数, 是否已练完全部已生成内容)
        """
        repo = AiLearningRepository(db)
        question_days = repo.list_question_days()
        if not question_days:
            return 1, False

        question_set = set(question_days)
        passed_days = repo.list_passed_quiz_days(user_id=user_id)

        if passed_days:
            next_day = max(passed_days) + 1
        else:
            rows = repo.list_progress(user_id=user_id)
            unlocked = [r.day for r in rows if r.study_date]
            candidate = max(unlocked) if unlocked else 0
            next_day = candidate if candidate in question_set else question_days[0]

        if next_day in question_set:
            return next_day, False
        # 下一日没有题目：内容未生成，停在最后一天可练习的 Day
        return question_days[-1], True

    def get_quiz(
        self,
        db: Session,
        user_id: str,
        day: int | None = None,
    ) -> dict:
        """
        取某天的小测题目。

        未指定 day 时取「当前应练习的 Day」（进度驱动），而**不是**到期复习最多的那天：
        复习有独立的 /review/due 列表与「标记完成」入口，混进取题会让小测被
        长期卡在存在薄弱点的旧 Day 上，永远无法前进（本次 bug 的成因）。

        Returns:
            {"day": int, "questions": [...], "answer_exposed": False, "all_done": bool}
        """
        repo = AiLearningRepository(db)

        all_done = False
        if day is None:
            day, all_done = self.get_current_quiz_day(db, user_id)

        questions = repo.get_quiz_questions(day)
        if all_done:
            note = (
                f"🎉 已通过全部已生成的课程（截至 Day {day}）。"
                "下一日的内容尚未生成，可先做到期复习，或自行选择其它 Day 重练。"
            )
        else:
            note = "笔记原文不含标准答案，提交后由 LLM 对照对应 Day 的知识点判分。"

        return {
            "day": day,
            "questions": [
                {
                    "chunk_id": q.id,
                    "index": i,
                    "content": q.content,
                    "options": q.options or [],
                    "has_options": bool(q.options),
                }
                for i, q in enumerate(questions, start=1)
            ],
            # 笔记正文不含答案，判分由 LLM 对照知识点执行
            "answer_exposed": False,
            "note": note,
            "all_done": all_done,
        }

    def grade_quiz(
        self,
        db: Session,
        day: int,
        answers: list[dict],
        user_id: str,
    ) -> dict:
        """
        判分：检索该 Day 的知识点原文作为判据，调用 LLM 逐题判定，并落库。

        Args:
            answers: [{"question_index": 1, "answer": "B"}]

        Returns:
            {"score": float, "total": int, "items": [...], "next_action": str,
             "next_day": int | None}
            资料不足时 items 内 judgement="无法判定"，且**不写错题本**（避免脏数据）。
            next_day 仅在满分通过且下一日有题目时给出，供前端一键推进。
        """
        repo = AiLearningRepository(db)
        questions = repo.get_quiz_questions(day)
        total = len(questions)

        if not questions:
            return {
                "day": day,
                "score": 0.0,
                "total": 0,
                "items": [],
                "next_action": "该 Day 暂无小测题目。",
                "persisted": False,
            }

        # 判据：该 Day 的知识点原文
        knowledge_chunks = repo.list_chunks(day=day, section_type="knowledge")
        strategy_chunks = repo.list_chunks(day=day, section_type="strategy")
        knowledge_text = "\n\n".join(
            f"[{c.title}]\n{c.content}" for c in knowledge_chunks
        )
        strategy_text = "\n\n".join(c.content for c in strategy_chunks)

        answer_lines = []
        for i, q in enumerate(questions, start=1):
            given = next(
                (
                    (a.get("answer") or "").strip()
                    for a in answers
                    if a.get("question_index") == i
                ),
                "",
            )
            block = [f"### 第 {i} 题（题库原文）", q.content.strip()]
            if q.options:
                block.append("选项：")
                for opt in q.options:
                    block.append(f"  {opt.get('key')}. {opt.get('text')}")
            block.append(f"学习者作答：{given or '（未作答）'}")
            answer_lines.append("\n".join(block))
        answers_text = "\n\n".join(answer_lines) or "（学习者未提交任何作答）"

        prompt = (
            QUIZ_GRADING_PROMPT.replace("{{ANSWERS}}", answers_text)
            .replace("{{KNOWLEDGE}}", knowledge_text[:20000])
            .replace("{{STRATEGY}}", strategy_text[:3000])
        )

        raw = llm_service.chat_completion(
            [
                {"role": "system", "content": prompt},
                {"role": "user", "content": answers_text},
            ],
            temperature=0.1,
        )
        parsed = _parse_json(raw)

        if "error" in parsed:
            logger.error("小测判分 JSON 解析失败: %s", parsed.get("error"))
            return {
                "day": day,
                "score": 0.0,
                "total": total,
                "items": [],
                "next_action": "判分失败，请重试。",
                "persisted": False,
                "error": parsed.get("error"),
            }

        items = parsed.get("items") or []
        judged = [i for i in items if i.get("judgement") in ("正确", "部分正确", "错误")]
        correct = sum(1 for i in items if i.get("judgement") == "正确")
        partial = sum(1 for i in items if i.get("judgement") == "部分正确")
        score = round(correct + partial * 0.5, 2)

        # 记录成绩
        repo.save_quiz_result(day=day, score=score, total=total, user_id=user_id)

        # 错题落库（复用既有错题本；仅在明确判错时写，避免脏数据）
        # 落库失败不应吞掉判分结果——判分是有价值的输出，写库是可重试的副作用。
        try:
            persisted = self._persist_wrong_answers(
                db=db,
                day=day,
                questions=questions,
                answers=answers,
                items=items,
                user_id=user_id,
            )
        except Exception as e:  # noqa: BLE001
            db.rollback()
            logger.exception("错题落库失败（判分结果仍返回）: %s", e)
            persisted = 0
            persist_error = str(e)
        else:
            persist_error = None

        # 复习调度推进：按得分调整该 Day 知识卡的间隔
        try:
            self._reschedule_after_quiz(db, day=day, score=score, total=total, user_id=user_id)
        except Exception as e:  # noqa: BLE001
            db.rollback()
            logger.exception("复习调度推进失败（判分结果仍返回）: %s", e)

        result = {
            "day": day,
            "score": score,
            "total": total,
            "judged": len(judged),
            "items": items,
            "next_action": self._next_action(score, total, strategy_text),
            "persisted": persisted,
            "next_day": self._resolve_next_day(db, day=day, score=score, total=total, user_id=user_id),
        }
        if persist_error:
            result["persist_error"] = persist_error
        return result

    def _resolve_next_day(
        self,
        db: Session,
        day: int,
        score: float,
        total: int,
        user_id: str,
    ) -> int | None:
        """
        判分后给出「可进入的下一 Day」，用于前端一键推进。

        只有满分通过（对齐笔记「3 题全对 → 进入下一 Day」）才返回下一日；
        未通过或下一日尚未生成内容时返回 None。
        注意：本方法须在 save_quiz_result 之后调用，否则成绩尚未落库、算不出下一日。
        """
        if not total or score < total:
            return None
        next_day, all_done = self.get_current_quiz_day(db, user_id)
        if all_done or next_day <= day:
            return None
        return next_day

    def _persist_wrong_answers(
        self,
        db: Session,
        day: int,
        questions: list,
        answers: list[dict],
        items: list[dict],
        user_id: str,
    ) -> int:
        """把判错的小测题写入错题本。返回写入条数。"""
        by_index = {a.get("question_index"): (a.get("answer") or "") for a in answers}
        q_by_index = {i: q for i, q in enumerate(questions, start=1)}
        repo = WrongQuestionRepository(db)
        written = 0

        for item in items:
            if item.get("judgement") not in ("错误", "部分正确"):
                continue
            idx = item.get("question_index")
            question = q_by_index.get(idx)
            if not question:
                continue
            repo.create(
                {
                    "question": question.content,
                    "user_answer": by_index.get(idx, ""),
                    "correct_answer": item.get("correct_conclusion", ""),
                    "module": MODULE_NAME,
                    "error_reason": item.get("reason_type", "") or "知识点不熟",
                    "analysis": item.get("basis", ""),
                    "avoidance_tip": item.get("correct_conclusion", ""),
                    "correct_method": item.get("correct_conclusion", ""),
                    "knowledge_point": question.title,
                    "secondary_error_reasons": [],
                    "similar_training": {"day": day, "source": "大模型学习小测"},
                    "next_review_date": None,
                    "mastery_level": 0,
                    "user_id": user_id,
                }
            )
            written += 1
        return written

    def _reschedule_after_quiz(
        self,
        db: Session,
        day: int,
        score: float,
        total: int,
        user_id: str,
    ) -> None:
        """
        按小测成绩调整该 Day 知识卡的复习间隔。

        规则对齐笔记既有教学策略：
        - 满分（3/3）→ 前进一格
        - 中等（2/3） → 原地重复一次
        - 较差（≤1/3）→ 回退到第一档
        """
        if not total:
            return
        ratio = score / total
        repo = AiLearningRepository(db)
        chunks = repo.list_chunks(day=day, section_type="knowledge")
        today = today_iso()

        # ★ 方案 L2：薄弱点的权威来源是「该用户的 review.is_weak」。
        # 成绩未满分说明该 Day 仍有未掌握的点 → 把该 Day 的知识卡对本用户标为薄弱；
        # 满分则解除标记。注意课程自带的复习块标记（chunk.is_weak）不受影响，
        # 它是课程结构属性，由下方 weak 判定统一取并集。
        mark_weak = ratio < 1.0

        for chunk in chunks:
            review = repo.get_review(chunk.id, user_id=user_id)
            if not review:
                continue

            # 课程预设的高遗忘风险点 + 本用户本次未掌握 → 该用户视角下的薄弱点
            review.is_weak = mark_weak or bool(chunk.is_weak)

            current = review.interval_days or 1
            try:
                idx = REVIEW_INTERVALS.index(current)
            except ValueError:
                idx = 0

            if ratio >= 1.0:
                next_idx = min(idx + 1, len(REVIEW_INTERVALS) - 1)
            elif ratio >= 0.6:
                next_idx = idx
            else:
                next_idx = 0

            interval = REVIEW_INTERVALS[next_idx]
            # 薄弱点卡的间隔上限压缩（用该用户视角的薄弱标记，而非全局 chunk 列）
            if review.is_weak:
                interval = min(interval, WEAK_INTERVAL_CAP)

            review.interval_days = interval
            review.due_date = (date.today() + timedelta(days=interval)).isoformat()
            review.status = "pending"

        db.commit()

    @staticmethod
    def _next_action(score: float, total: int, strategy_text: str) -> str:
        """依据笔记的「学习策略说明」给出下一步建议。"""
        if not total:
            return "暂无题目。"
        ratio = score / total
        if ratio >= 1.0:
            fallback = "已掌握，可进入下一 Day。"
        elif ratio >= 0.6:
            fallback = "基本掌握，下次会穿插一个复习点后继续。"
        else:
            fallback = "需要复习，将用不同角度重讲该 Day 内容并安排针对性练习。"

        # 优先复用笔记里该 Day 自己的策略文案
        if strategy_text:
            for line in strategy_text.splitlines():
                stripped = line.strip()
                if not stripped.startswith("-"):
                    continue
                if ratio >= 1.0 and "全对" in stripped:
                    return stripped.lstrip("- ").strip()
                if ratio >= 0.6 and ("答对 2" in stripped or "2 题" in stripped):
                    return stripped.lstrip("- ").strip()
                if ratio < 0.6 and ("1 题" in stripped or "更少" in stripped):
                    return stripped.lstrip("- ").strip()
        return fallback

    # ==================== 学习内容 ====================

    def get_lesson(
        self,
        db: Session,
        user_id: str,
        day: int | None = None,
    ) -> dict | None:
        """
        取某一天的学习内容（复习衔接 → 知识点 → 练习目标 → 学习策略）。

        未指定 day 时取「当前应练习的 Day」，与 /quiz 的缺省口径一致，
        保证「学」和「练」默认落在同一天。

        Returns:
            None 表示该天没有学习内容（笔记未覆盖 / 仅有小测）。
        """
        repo = AiLearningRepository(db)
        if day is None:
            day, _ = self.get_current_quiz_day(db, user_id)

        chunks = repo.list_lesson_chunks(day)
        if not chunks:
            return None

        content_days = repo.list_lesson_days()
        prev_day = max((d for d in content_days if d < day), default=None)
        next_day = min((d for d in content_days if d > day), default=None)

        # 路线表补主题/难度；缺失时退回进度记录里的 topic
        route = {r["day"]: r for r in repo.get_day_route()}
        meta = route.get(day, {})
        row = repo.get_progress(day, user_id)
        max_unlocked = self.build_progress_context(db, user_id)["max_unlocked_day"]
        if day <= max_unlocked:
            status = "done"
        elif day == max_unlocked + 1:
            status = "unlocked"
        else:
            status = "locked"

        sections = [
            {
                "chunk_id": c.id,
                "section_type": c.section_type,
                "section_label": SECTION_LABELS.get(c.section_type, c.section_type),
                "sub_types": c.sub_types or [],
                "title": c.title or "",
                "content": c.content or "",
                "char_count": c.char_count or len(c.content or ""),
            }
            for c in chunks
        ]

        return {
            "day": day,
            "topic": meta.get("topic") or (row.topic if row else ""),
            "stage": meta.get("stage", ""),
            "difficulty": meta.get("difficulty", ""),
            "status": status,
            "prev_day": prev_day,
            "next_day": next_day,
            "total_chars": sum(s["char_count"] for s in sections),
            "knowledge_count": sum(1 for s in sections if s["section_type"] == "knowledge"),
            "sections": sections,
        }

    # ==================== 间隔复习 ====================

    def list_due_reviews(self, db: Session, user_id: str) -> dict:
        """到期复习列表。"""
        repo = AiLearningRepository(db)
        today = parse_iso(today_iso())
        rows = repo.list_due_reviews(user_id=user_id)
        due = []
        for review, chunk in rows:
            due_date = parse_iso(review.due_date)
            overdue = (today - due_date).days if due_date and today else 0
            due.append(
                {
                    "chunk_id": chunk.id,
                    "review_id": review.id,
                    "day": chunk.day,
                    "title": chunk.title,
                    "section_type": chunk.section_type,
                    "is_weak": bool(chunk.is_weak),
                    "due_date": review.due_date,
                    "overdue_days": overdue,
                    "interval_days": review.interval_days,
                    "review_count": review.review_count,
                }
            )
        return {
            "as_of": today_iso(),
            "count": len(due),
            "items": due,
            "max_overdue_days": max((d["overdue_days"] for d in due), default=0),
        }

    def complete_review(
        self,
        db: Session,
        chunk_id: int,
        user_id: str,
    ) -> dict | None:
        """标记某张卡复习完成并推进间隔。"""
        repo = AiLearningRepository(db)
        review = repo.complete_review(chunk_id, user_id=user_id)
        if not review:
            return None
        chunk = repo.get_chunk(chunk_id)
        return {
            "chunk_id": chunk_id,
            "day": chunk.day if chunk else 0,
            "title": chunk.title if chunk else "",
            "next_due_date": review.due_date,
            "interval_days": review.interval_days,
            "review_count": review.review_count,
        }

    # ==================== 用户私有资料（方案 §7.3）====================

    #: 允许作为私有资料入库的块类型：必须是可被检索的类型，
    #: 否则用户会得到「写了却检索不到」的困惑。
    _MATERIAL_SECTION_TYPES = ("knowledge", "review", "exercise")

    def list_user_materials(self, db: Session, user_id: str) -> list[dict]:
        """列出当前用户的私有资料卡。"""
        repo = AiLearningRepository(db)
        return [
            {
                "chunk_id": c.id,
                "day": c.day,
                "title": c.title or "",
                "section_type": c.section_type or "",
                "content": c.content or "",
                "tags": list(c.tags or []),
                "char_count": c.char_count or len(c.content or ""),
                "created_at": c.created_at.isoformat() if c.created_at else "",
            }
            for c in repo.list_user_materials(user_id)
        ]

    def create_user_material(
        self,
        db: Session,
        user_id: str,
        title: str,
        content: str,
        day: int = 1,
        section_type: str = "knowledge",
        tags: list[str] | None = None,
    ) -> dict:
        """
        新增用户私有资料卡。

        Raises:
            ValueError: section_type 不可检索时（避免写了却搜不到）。
        """
        if section_type not in self._MATERIAL_SECTION_TYPES:
            raise ValueError(
                f"section_type 必须是 {'/'.join(self._MATERIAL_SECTION_TYPES)} 之一"
                f"（当前 {section_type!r} 不参与检索）"
            )
        repo = AiLearningRepository(db)
        row = repo.create_user_material(
            user_id=user_id,
            day=day,
            section_type=section_type,
            title=title,
            content=content,
            tags=tags,
        )
        # ★ 只失效该用户的索引桶：不影响其它用户的缓存
        retriever.invalidate(user_id)
        logger.info("用户 %s 新增私有资料卡 chunk_id=%s", user_id, row.id)
        return {
            "chunk_id": row.id,
            "day": row.day,
            "title": row.title or "",
            "section_type": row.section_type or "",
            "content": row.content or "",
            "tags": list(row.tags or []),
            "char_count": row.char_count or 0,
            "created_at": row.created_at.isoformat() if row.created_at else "",
        }

    def delete_user_material(self, db: Session, user_id: str, chunk_id: int) -> bool:
        """删除当前用户自己的私有资料卡；他人的或课程卡返回 False。"""
        repo = AiLearningRepository(db)
        if not repo.delete_user_material(chunk_id, user_id):
            return False
        retriever.invalidate(user_id)
        logger.info("用户 %s 删除私有资料卡 chunk_id=%s", user_id, chunk_id)
        return True

    # ==================== 术语卡片（P4 轻量版，顺手提供） ====================

    def list_weak_points(self, db: Session, user_id: str) -> list[dict]:
        """汇总薄弱点及其关联的知识卡。"""
        repo = AiLearningRepository(db)
        rows = repo.list_progress(user_id=user_id)
        out: list[dict] = []
        for r in rows:
            for w in r.weak_points or []:
                out.append({"day": r.day, "text": w, "source_file": r.source_file})
        return out


def _dedupe_weak_points(rows: list) -> list[str]:
    """
    汇总薄弱点并去重。

    同一薄弱点会在多天的进度记录里重复出现，且措辞不同（Day3 详写、Day4 简写），
    例如「Day 2 题2（错误）：重试是"治标"不是"治本"——…」与「Day 2: 重试治标不治本（…）」。
    去重依据是**核心关键词集合**的包含关系，而非字面相等，
    相同关键词时保留更长（信息更全）的那条。
    """
    seen: list[tuple[set[str], str]] = []
    for row in sorted(rows, key=lambda r: r.day):
        for raw in row.weak_points or []:
            text = (raw or "").strip()
            if not text:
                continue
            keys = _keywords(text)
            duplicate = False
            for i, (existing_keys, existing_text) in enumerate(seen):
                if not keys or not existing_keys:
                    continue
                # 关键词覆盖度任一方向的 Jaccard 都高 → 视为同一条
                inter = len(keys & existing_keys)
                union = len(keys | existing_keys) or 1
                if inter / union >= 0.6:
                    duplicate = True
                    if len(text) > len(existing_text):
                        seen[i] = (keys, text)
                    break
            if not duplicate:
                seen.append((keys, text))
    return [text for _keys, text in seen]


def _keywords(text: str) -> set[str]:
    """抽取用于比较的核心词：ASCII 标识符 + 中文二字/三字片段。"""
    import re

    words = set(w.lower() for w in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", text))
    for run in re.findall(r"[\u4e00-\u9fff]+", text):
        for n in (2, 3):
            for i in range(len(run) - n + 1):
                words.add(run[i : i + n])
    return words


def _parse_json(raw_text: str) -> dict:
    """解析 LLM 返回的 JSON，复用既有容错逻辑（去 Markdown 包裹、错误兜底）。"""
    return parse_llm_json(raw_text)


# 全局服务单例
ai_learning_service = AiLearningService()
