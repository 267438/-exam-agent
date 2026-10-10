"""可选考公专项闭环；读取只投影，所有变更由显式动作触发。"""
import logging
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.exam_learning import ExamAttempt, ExamPlan, ExamTask
from app.repositories.exam_repository import ExamRepository
from app.services import exam_rules as rules
from app.services.exam_content import exam_content, digest

logger = logging.getLogger(__name__)
TITLES = {"recall": "先回忆方法", "lesson": "学一个例题", "practice": "独立练习", "transfer": "不同题面的新题", "summary": "总结与错因", "weekly_check": "本周平行题检查", "review": "延迟新题复习", "diagnostic": "12题短诊断"}
TERMINAL = {"completed", "cancelled"}


def fail(status, code, message):
    raise HTTPException(status_code=status, detail={"code": code, "message": message})


def require(value):
    if value is None:
        fail(404, "not_found", "资源不存在")
    return value


class ExamLearningService:
    def __init__(self, content=exam_content):
        self.content = content

    def _attempts(self, repo, package):
        valid_ids = {(q["id"], q["version"]): digest(q) for q in package["questions"]}
        tasks = {t.id: t for t in repo.tasks()}
        result = []
        for row in repo.attempts():
            task = tasks[row.task_id]
            question = next(q for q in task.content["questions"] if q["id"] == row.question_id)
            data = {name: getattr(row, name) for name in ("id", "task_id", "skill_id", "purpose", "correct", "hint_level", "repeat", "elapsed_seconds", "timing_valid", "evaluation_status", "submitted_at", "error_reason")}
            if valid_ids.get((row.question_id, row.question_version)) != digest(question):
                data["evaluation_status"] = "disputed"
            parent = task.content.get("parent_submitted_at")
            data["delayed_valid"] = bool(parent and (row.submitted_at - datetime.fromisoformat(parent)).total_seconds() >= 86400)
            reflection = task.result_summary.get("reflections", {}).get(row.question_id)
            if reflection:
                data["error_reason"] = reflection["error_reason"]
            result.append(data)
        return result

    def _plan_view(self, plan):
        return {name: getattr(plan, name) for name in ("id", "revision", "status", "target_snapshot", "weekly_minutes", "week_start", "week_end", "week_snapshot", "change_history", "content_version")}

    def _task_summary(self, task):
        return {name: getattr(task, name) for name in ("id", "plan_id", "kind", "title", "skill_id", "scheduled_date", "original_due_date", "estimated_minutes", "reason", "status")}

    def _state_basis(self, repo):
        return [{"id": t.id, "status": t.status, "result": t.result_summary} for t in repo.tasks()]

    def _available(self, package):
        skills = [s for s in package["skills"] if s["id"] in package["lessons"] and any(q["skill_id"] == s["id"] for q in package["questions"])]
        if not skills:
            fail(503, "content_pending_review", "内容尚待人工发布。题目审核后才能开始专项。")
        return skills

    def preview(self, db: Session, user_id: str, target: dict, start: date | None = None):
        repo, package = ExamRepository(db, user_id), self.content.load()
        skills = self._available(package)
        try:
            minutes = rules.budgets(target)
        except ValueError as exc:
            fail(422, "budget", str(exc))
        start = start or rules.today()
        attempts = self._attempts(repo, package)
        state = rules.evidence(attempts, skills, start)
        focus = rules.focus_skill(state)
        plan = repo.active_plan()
        basis = rules.preview_basis(user_id, target, package["version"], attempts,
                                    plan.revision if plan else 0, start.isoformat(), self._state_basis(repo))
        used = {q["id"] for t in repo.tasks() if t.status != "cancelled" and (t.status != "pending" or t.kind in ("review", "diagnostic")) for q in t.content.get("questions", [])}
        prior = {a.question_id for a in repo.attempts()}
        pool = [q for q in package["questions"] if q["skill_id"] == focus["id"]]
        tasks, shortage = [], False
        for index, budget in enumerate(minutes):
            if not budget:
                continue
            scheduled = (start + timedelta(days=index)).isoformat()
            slots = rules.split_budget(budget)
            if focus["needs_foundation"] and budget > 20:
                slots = [(kind, cost - 10 if kind == "lesson" else cost + 10 if kind == "practice" else cost) for kind, cost in slots]
            for kind, cost in slots:
                if kind == "lesson" and index > 0 and not focus["needs_foundation"]:
                    continue  # 同一微课只安排一次；题量不足时留出余量，不重复凑时长。
                if index == 6 and kind == "practice":
                    kind = "weekly_check"
                questions = []
                if kind in ("practice", "transfer", "weekly_check"):
                    purposes = {"weekly_check"} if kind == "weekly_check" else {"practice", "reserve"}
                    count = min(6, max(1, cost // 4))
                    questions = [q for q in pool if q["purpose"] in purposes and q["id"] not in used][:count]
                    if not questions and kind == "practice":
                        questions = [q for q in pool if q["purpose"] in purposes and q["id"] in prior][:count]
                    if not questions:
                        shortage = True
                        continue
                    used.update(q["id"] for q in questions)
                task = {"kind": kind, "title": TITLES[kind], "skill_id": focus["id"], "scheduled_date": scheduled,
                        "estimated_minutes": cost, "reason": "近两组独立首答低于60%，将10分钟新学转为基础列式" if focus["needs_foundation"] else "先检验当前方法，下一次用不同题面再验证",
                        "question_count": len(questions), "repeat": any(q["id"] in prior for q in questions),
                        "content": {"questions": questions, "lesson": package["lessons"][focus["id"]]["markdown"] if kind == "lesson" else "",
                                    "skill_title": focus["title"], "shortage": False}}
                tasks.append(task)
        return {"basis": basis, "target": target, "weekly_minutes": minutes, "week_start": start.isoformat(),
                "week_end": (start + timedelta(days=6)).isoformat(), "focus": focus, "content_version": package["version"],
                "shortage": shortage, "notice": "新核验题不足时减少任务；重复练习另计，不作为新题迁移。",
                "tasks": [{k: v for k, v in t.items() if k != "content"} for t in tasks], "_tasks": tasks}

    def confirm(self, db: Session, user_id: str, body: dict):
        repo = ExamRepository(db, user_id)
        with repo.write():
            existing = repo.confirmed(body["idempotency_key"])
            if existing:
                if existing.target_snapshot != body["target"]:
                    fail(409, "idempotency_conflict", "确认键已用于其他目标")
                return self._plan_view(existing)
            preview = self.preview(db, user_id, body["target"])
            if body["basis"] != preview["basis"]:
                fail(409, "preview_changed", "预览依据已改变，请重新预览后确认")
            old = repo.active_plan()
            if old:
                fail(409, "active_plan", "已有专项计划，请使用调整或确认下周安排")
            plan = self._create_plan(repo, preview, body["idempotency_key"])
            return self._plan_view(plan)

    def _create_plan(self, repo, preview, key):
        snapshot = {k: v for k, v in preview.items() if k not in ("_tasks", "basis")}
        plan = ExamPlan(user_id=repo.user_id, confirm_key=key, target_snapshot=preview["target"],
                        weekly_minutes=preview["weekly_minutes"], week_start=preview["week_start"], week_end=preview["week_end"],
                        week_snapshot=snapshot, content_version=preview["content_version"], confirmed_at=rules.now())
        repo.add(plan)
        for index, task in enumerate(preview["_tasks"]):
            row = ExamTask(user_id=repo.user_id, plan_id=plan.id, task_key=f"plan:{plan.id}:{index}",
                           **{k: task[k] for k in ("kind", "title", "skill_id", "scheduled_date", "estimated_minutes", "reason", "content")})
            repo.add(row)
        return plan

    def diagnostic(self, db: Session, user_id: str, key: str, count: int = 12):
        repo, package = ExamRepository(db, user_id), self.content.load()
        self._available(package)
        with repo.write():
            task = repo.task_by_key(f"diagnostic:{key}")
            if task:
                if task.content.get("diagnostic_count", 12) != count:
                    fail(409, "idempotency_conflict", "诊断键已用于其他题量")
                return self.get_task(db, user_id, task.id)
            existing = next((t for t in repo.tasks() if t.kind == "diagnostic" and t.content.get("diagnostic_count", 12) == count and t.status not in TERMINAL), None)
            if existing:
                return self.get_task(db, user_id, existing.id)
            if count == 3:
                active = repo.active_plan()
                if not active:
                    fail(409, "plan_required", "请先确认专项计划")
                if any(t.scheduled_date == rules.today().isoformat() and t.content.get("diagnostic_count") == 3 for t in repo.tasks()):
                    fail(409, "already_checked", "今日起点检查已保存，请查看记录")
                occupied = sum(t.estimated_minutes for t in repo.tasks() if t.scheduled_date == rules.today().isoformat()
                               and t.kind == "recall" and t.status != "pending" and t.status != "cancelled")
                available_time = self.get_today(db, user_id)
                scheduled = [t for t in repo.tasks(active.id) if t.scheduled_date == rules.today().isoformat() and t.status != "cancelled"
                             and not (t.kind == "recall" and t.status == "pending")]
                elsewhere = [t for t in repo.tasks() if t not in scheduled and
                             ((t.completed_at and t.completed_at.date() == rules.today() and
                               (t.kind != "diagnostic" or t.content.get("diagnostic_count") == 3)) or
                              (t.kind == "review" and t.status in ("in_progress", "paused") and t.scheduled_date <= rules.today().isoformat()))]
                if occupied or sum(t.estimated_minutes for t in scheduled + elsewhere) + 5 > available_time["budget"]:
                    fail(409, "locked_budget", "今日回忆已开始或剩余预算不足，可先完成当前安排")
            seen = {a.question_id for a in repo.attempts()}
            questions = []
            for skill in package["skills"]:
                pool = [q for q in package["questions"] if q["purpose"] == "diagnostic" and q["skill_id"] == skill["id"]]
                pool.sort(key=lambda q: q["id"] in seen)
                questions.extend(pool[:count // 3])
            if not questions:
                fail(503, "content_pending_review", "诊断题尚待人工核验，可跳过诊断预览计划")
            task = ExamTask(user_id=user_id, task_key=f"diagnostic:{key}", kind="diagnostic", title=f"{len(questions)}题{'起点检查' if count == 3 else '短诊断'}",
                            skill_id="mixed", scheduled_date=rules.today().isoformat(), estimated_minutes=5 if count == 3 else 15,
                            reason="只用于建立起点，样本不足不下能力结论", content={"questions": questions, "lesson": "", "diagnostic_count": count})
            repo.add(task)
            return self.get_task(db, user_id, task.id)

    def get_task(self, db: Session, user_id: str, task_id: int):
        repo = ExamRepository(db, user_id)
        task = require(repo.task(task_id))
        submitted = {a.question_id: a for a in repo.task_attempts(task.id)}
        published = {(q["id"], q["version"]): digest(q) for q in self.content.load()["questions"]}
        questions = []
        for q in task.content.get("questions", []):
            row = {k: q[k] for k in ("id", "version", "skill_id", "stem", "options", "difficulty", "source")}
            row["options"] = [{"key": o["key"], "text": o["text"]} for o in q["options"]]
            row["available"] = published.get((q["id"], q["version"])) == digest(q)
            hint = task.result_summary.get("hints", {}).get(q["id"], 0)
            row["hint_level"] = hint
            if hint:
                row["hint"] = q["hints"][min(hint, 2) - 1]
            if q["id"] in submitted:
                row["feedback"] = self._feedback(submitted[q["id"]], q)
                reflection = task.result_summary.get("reflections", {}).get(q["id"])
                if reflection:
                    row["feedback"].update(error_reason=reflection["error_reason"], error_reason_source="user")
                if not row["available"]:
                    row["feedback"].update(correct=None, evaluation_status="disputed")
            elif hint == 3:
                row["revealed"] = {"answer": q["answer"], "analysis": q["analysis"]}
            questions.append(row)
        recall_required = task.kind in ("review", "recall") and "recall" not in task.result_summary
        plan = repo.plan(task.plan_id) if task.plan_id else None
        return {**self._task_summary(task), "questions": [] if recall_required else questions,
                "question_count": len(questions), "recall_required": recall_required,
                "recall_text": task.result_summary.get("recall", ""), "note": task.result_summary.get("note", ""),
                "lesson": task.content.get("lesson", ""), "shortage": task.content.get("shortage", False),
                "coach_available": bool(questions) and not recall_required and task.status not in TERMINAL,
                "plan_active": plan is None or plan.status == "active"}

    def _feedback(self, attempt, question):
        return {"answer": question["answer"], "analysis": question["analysis"], "correct": attempt.correct,
                "submission_id": attempt.submission_id,
                "user_answer": attempt.answer, "reasoning": attempt.reasoning, "evaluation_status": attempt.evaluation_status,
                "assisted": attempt.hint_level > 0, "repeat": attempt.repeat,
                "error_reason": attempt.error_reason, "error_reason_source": attempt.error_reason_source,
                "persisted": True, "archive_pending": attempt.correct is False and attempt.wrong_question_id is None}

    def _writable_task(self, repo, task_id):
        task = require(repo.task(task_id))
        if task.status == "cancelled":
            fail(409, "cancelled", "任务已取消，请使用当前安排")
        if task.plan_id and require(repo.plan(task.plan_id)).status != "active":
            fail(409, "superseded", "任务所属计划已替换")
        return task

    def reflect(self, db: Session, user_id: str, task_id: int, question_id: str, reason: str):
        repo = ExamRepository(db, user_id)
        with repo.write():
            task = require(repo.task(task_id))
            self._question(task, question_id)
            if not any(a.question_id == question_id for a in repo.task_attempts(task.id)):
                fail(409, "not_submitted", "请先提交作答，再确认错因")
            reflections = dict(task.result_summary.get("reflections", {}))
            reflections[question_id] = {"error_reason": reason, "source": "user", "at": rules.now().isoformat()}
            task.result_summary = {**task.result_summary, "reflections": reflections}
            return self.get_task(db, user_id, task.id)

    def start(self, db: Session, user_id: str, task_id: int):
        repo = ExamRepository(db, user_id)
        with repo.write():
            task = self._writable_task(repo, task_id)
            if task.scheduled_date > rules.today().isoformat():
                fail(409, "not_due", "任务尚未到安排日期")
            if task.status == "pending":
                if (task.kind != "diagnostic" or task.content.get("diagnostic_count") == 3) and task.id not in {t["id"] for t in self.get_today(db, user_id)["tasks"]}:
                    fail(409, "outside_today", "任务不在今日预算内，请先预览并确认调整")
                task.status, task.started_at = "in_progress", rules.now()
            return self.get_task(db, user_id, task.id)

    def action(self, db: Session, user_id: str, task_id: int, body: dict):
        repo = ExamRepository(db, user_id)
        with repo.write():
            task = self._writable_task(repo, task_id)
            if task.status == "completed":
                return self.get_task(db, user_id, task.id)
            action = body["action"]
            if action == "resume" and task.status == "paused":
                task.status = "in_progress"
            elif action == "pause" and task.status == "in_progress":
                task.status = "paused"
                task.result_summary = {**task.result_summary, "interrupted": True}
            elif action == "recall" and task.status == "in_progress" and task.kind in ("recall", "review"):
                if "recall" not in task.result_summary:
                    task.result_summary = {**task.result_summary, "recall": body["text"] or "暂时想不起来"}
                if not task.content.get("questions"):
                    task.status, task.completed_at = "completed", rules.now()
                    if task.kind == "review":
                        self._schedule_review(repo, task.skill_id, rules.today() + timedelta(days=1), 0, rules.now())
            elif action == "complete" and task.status == "in_progress":
                if task.content.get("questions"):
                    fail(409, "answers_required", "请提交或显式跳过所有题目")
                if task.kind == "recall" and "recall" not in task.result_summary:
                    fail(409, "recall_required", "请先回忆方法")
                task.result_summary = {**task.result_summary, "note": body["text"]}
                task.status, task.completed_at = "completed", rules.now()
            else:
                fail(409, "invalid_action", "当前状态不支持此动作")
            return self.get_task(db, user_id, task.id)

    def hint(self, db: Session, user_id: str, task_id: int, body: dict):
        repo = ExamRepository(db, user_id)
        with repo.write():
            task = self._writable_task(repo, task_id)
            self._question(task, body["question_id"])
            if task.status != "in_progress":
                fail(409, "start_required", "请先开始或恢复任务")
            if task.kind == "review" and "recall" not in task.result_summary:
                fail(409, "recall_required", "请先回忆方法")
            hints = dict(task.result_summary.get("hints", {}))
            hints[body["question_id"]] = max(hints.get(body["question_id"], 0), body["level"])
            task.result_summary = {**task.result_summary, "hints": hints}
            return self.get_task(db, user_id, task.id)

    def _question(self, task, question_id):
        return require(next((q for q in task.content.get("questions", []) if q["id"] == question_id), None))

    def submit(self, db: Session, user_id: str, task_id: int, body: dict):
        repo = ExamRepository(db, user_id)
        with repo.write():
            task = self._writable_task(repo, task_id)
            q = self._question(task, body["question_id"])
            existing = next((a for a in repo.task_attempts(task.id) if a.question_id == q["id"]), None)
            if existing:
                if existing.submission_id != body["submission_id"] or existing.answer != body["answer"]:
                    fail(409, "already_submitted", "本题已提交；刷新后查看已保存的结果")
                self._archive(repo, existing, q)
                data = self.get_task(db, user_id, task.id)
                return {"feedback": next(item["feedback"] for item in data["questions"] if item["id"] == q["id"]), "task": data}
            if task.status != "in_progress":
                fail(409, "start_required", "请先开始或恢复任务")
            if task.kind == "review" and "recall" not in task.result_summary:
                fail(409, "recall_required", "请先回忆方法")
            if body["skipped"] == bool(body["answer"]):
                fail(422, "answer", "请选择答案，或明确跳过；两者不能同时提交")
            if any(a.submission_id == body["submission_id"] and a.task_id != task.id for a in repo.attempts()):
                fail(409, "submission_conflict", "提交键已用于其他任务")
            package = self.content.load()
            valid = any(digest(item) == digest(q) for item in package["questions"])
            hint = task.result_summary.get("hints", {}).get(q["id"], 0)
            seen = any(a.question_id == q["id"] for a in repo.attempts())
            status = "disputed" if not valid else "skipped" if body["skipped"] else "valid"
            attempt = ExamAttempt(user_id=user_id, task_id=task.id, submission_id=body["submission_id"],
                                  question_id=q["id"], question_version=q["version"], family_id=q["family_id"],
                                  skill_id=q["skill_id"], purpose=task.kind, answer=body["answer"], reasoning=body["reasoning"],
                                  confidence=body["confidence"], hint_level=hint, repeat=seen,
                                  elapsed_seconds=body["elapsed_seconds"], timing_valid=body["timing_valid"] and not task.result_summary.get("interrupted", False),
                                  correct=(body["answer"] == q["answer"]) if status == "valid" else None,
                                  evaluation_status=status, error_reason=body["error_reason"],
                                  error_reason_source="user" if body["error_reason"] != "待确认" else "unconfirmed", submitted_at=rules.now())
            repo.add(attempt)
            self._archive(repo, attempt, q)
            all_answers = repo.task_attempts(task.id)
            if len(all_answers) == len(task.content["questions"]):
                task.status, task.completed_at = "completed", rules.now()
                self._on_task_complete(repo, task, all_answers)
            return {"feedback": self._feedback(attempt, q), "task": self.get_task(db, user_id, task.id)}

    def _archive(self, repo, attempt, q):
        if attempt.correct is not False or attempt.wrong_question_id is not None:
            return
        try:
            attempt.wrong_question_id = repo.archive_wrong({"question": q["stem"], "user_answer": attempt.answer or "",
                "correct_answer": q["answer"], "analysis": q["analysis"], "correct_method": q["analysis"],
                "knowledge_point": q["skill_id"], "error_reason": attempt.error_reason,
                "avoidance_tip": "专项复习由有效作答证据安排；错题本掌握状态仅为人工自评。"})
        except Exception:
            logger.exception("专项成绩已保存，普通错题归档待补：attempt=%s", attempt.id)

    def _on_task_complete(self, repo, task, answers):
        for skill in {a.skill_id for a in answers}:
            valid = [a for a in answers if a.skill_id == skill and a.correct is not None]
            if not valid:
                if task.kind == "review":
                    self._schedule_review(repo, skill, rules.today() + timedelta(days=1), task.content.get("review_level", 0), rules.now())
                continue
            level, days = 0, 1
            if task.kind == "review":
                parent = datetime.fromisoformat(task.content["parent_submitted_at"])
                delayed = (rules.now() - parent).total_seconds() >= 86400
                success = delayed and all(a.correct for a in valid)
                level, days = rules.next_review(task.content.get("review_level", 0), success, any(a.hint_level or a.repeat for a in valid))
            self._schedule_review(repo, skill, rules.today() + timedelta(days=days), level, rules.now())

    def _schedule_review(self, repo, skill, due, level, submitted_at):
        # 同技能有未完成检验时合并，避免每道错题都制造新的提醒。
        if any(t.kind == "review" and t.skill_id == skill and t.status not in TERMINAL for t in repo.tasks()):
            return
        key = f"review:{skill}:{submitted_at.date().isoformat()}"
        if repo.task_by_key(key):
            return
        package = self.content.load()
        reserved = {q["id"] for t in repo.tasks() if t.status != "cancelled" for q in t.content.get("questions", [])}
        questions = [q for q in package["questions"] if q["skill_id"] == skill and q["purpose"] in ("review", "reserve") and q["id"] not in reserved][:1]
        task = ExamTask(user_id=repo.user_id, task_key=key, kind="review", title=TITLES["review"], skill_id=skill,
                        scheduled_date=due.isoformat(), original_due_date=due.isoformat(), estimated_minutes=5,
                        reason="先回忆，再用未见同技能题检验；原理回忆不提升迁移证据",
                        content={"questions": questions, "lesson": "", "shortage": not bool(questions),
                                 "parent_submitted_at": submitted_at.isoformat(), "review_level": level})
        repo.add(task)

    def get_today(self, db: Session, user_id: str, as_of: str | None = None):
        repo = ExamRepository(db, user_id)
        plan = repo.active_plan()
        current = date.fromisoformat(as_of) if as_of else rules.today()
        if not plan:
            return {"status": "not_started", "as_of": current.isoformat(), "plan": None, "tasks": [], "budget": 0, "expired": False}
        day_index = (current - date.fromisoformat(plan.week_start)).days
        budget = plan.weekly_minutes[min(6, max(0, day_index))]
        all_tasks = repo.tasks()
        reviews = [t for t in all_tasks if t.kind == "review" and t.status not in TERMINAL and t.scheduled_date <= current.isoformat()]
        tasks = [t for t in all_tasks if t.plan_id == plan.id and t.scheduled_date == current.isoformat() and t.status != "cancelled"]
        tasks.sort(key=lambda t: ({"recall": 0, "lesson": 1, "practice": 2, "weekly_check": 2, "transfer": 3, "summary": 4}.get(t.kind, 5), t.id))
        checks = [t for t in all_tasks if t.content.get("diagnostic_count") == 3 and t.scheduled_date <= current.isoformat()
                  and (t.status not in TERMINAL or (t.completed_at and t.completed_at.date() == current))]
        done_reviews = [t for t in all_tasks if t.kind == "review" and t.status == "completed"
                        and t.completed_at and t.completed_at.date() == current and t not in tasks]
        completed_elsewhere = [t for t in all_tasks if t not in tasks and t not in done_reviews and t not in checks
                               and t.status == "completed" and t.completed_at and t.completed_at.date() == current
                               and t.kind != "diagnostic"]
        tasks = done_reviews + completed_elsewhere + tasks
        if checks and budget:
            tasks = [t for t in tasks if t.kind != "recall" or t.status != "pending"]
            if sum(t.estimated_minutes for t in tasks) + sum(t.estimated_minutes for t in checks) <= budget:
                tasks = checks + tasks
        if (reviews or done_reviews) and budget:
            tasks = [t for t in tasks if t.kind != "recall" or t.status != "pending"]
            remaining = budget - sum(t.estimated_minutes for t in tasks)
            review_minutes = sum(t.estimated_minutes for t in done_reviews)
            accepted = []
            for review in sorted(reviews, key=lambda t: (t.original_due_date or t.scheduled_date, t.id)):
                if review.estimated_minutes <= remaining and review_minutes + review.estimated_minutes <= budget // 3:
                    accepted.append(review)
                    remaining -= review.estimated_minutes
                    review_minutes += review.estimated_minutes
            tasks = accepted + tasks
        last_activity = max([plan.confirmed_at, *[t.completed_at or t.started_at or plan.confirmed_at for t in all_tasks],
                             *[a.submitted_at for a in repo.attempts()]])
        return {"status": "active", "as_of": current.isoformat(), "plan": self._plan_view(plan),
                "suggest_retest": (current - last_activity.date()).days >= 7,
                "tasks": [self._task_summary(t) for t in tasks], "budget": budget,
                "expired": current.isoformat() > plan.week_end,
                "overdue_count": len([t for t in all_tasks if t.status not in TERMINAL and t.scheduled_date < current.isoformat()]),
                "pending_reviews": len(reviews)}

    def progress(self, db: Session, user_id: str):
        repo, package = ExamRepository(db, user_id), self.content.load()
        attempts = self._attempts(repo, package)
        plan = repo.active_plan()
        tasks = repo.tasks(plan.id) if plan else []
        return {"skills": rules.evidence(attempts, package["skills"], rules.today()),
                "plan": self._plan_view(plan) if plan else None,
                "tasks": [self._task_summary(t) for t in tasks],
                "recent_attempts": [{**a, "submitted_at": a["submitted_at"].isoformat()} for a in attempts[-30:][::-1]],
                "diagnostic_task": next((self._task_summary(t) for t in reversed(repo.tasks()) if t.kind == "diagnostic" and t.status != "cancelled"), None),
                "notice": "同题换数字属于近迁移；不提供全科预计分数。样本不足时不绘制趋势。"}

    def coach_context(self, db: Session, user_id: str, task_id: int, question_id: str):
        repo = ExamRepository(db, user_id)
        with repo.write():
            task = self._writable_task(repo, task_id)
            q = self._question(task, question_id)
            if task.status != "in_progress":
                fail(409, "start_required", "请先开始或恢复任务")
            if task.kind == "review" and "recall" not in task.result_summary:
                fail(409, "recall_required", "请先回忆方法")
            if not any(digest(item) == digest(q) for item in self.content.load()["questions"]):
                fail(404, "content_unavailable", "当前题已停用，无法核验")
            hints = dict(task.result_summary.get("hints", {}))
            hints[question_id] = max(1, hints.get(question_id, 0))
            task.result_summary = {**task.result_summary, "hints": hints}
            current = next((a for a in repo.task_attempts(task.id) if a.question_id == question_id), None)
            errors = [a for a in repo.attempts() if a.skill_id == q["skill_id"] and a.correct is False][-2:]
            plan = repo.plan(task.plan_id) if task.plan_id else None
            today = self.get_today(db, user_id)
            remaining = max(0, today["budget"] - sum(t["estimated_minutes"] for t in today["tasks"] if t["status"] == "completed"))
            lesson = self.content.load()["lessons"].get(q["skill_id"], {})
            return {"target": plan.target_snapshot if plan else {"exam": "河南省考"},
                    "remaining_minutes": remaining, "lesson_basis": lesson.get("markdown", "")[:1500],
                    "task": task.title, "question_id": q["id"], "question": q["stem"], "options": q["options"],
                    "answer_basis": q["analysis"], "source": q["source"],
                    "reasoning": current.reasoning if current else "未提交思路，错因待确认",
                    "recent_errors": [{"reasoning": a.reasoning[:500], "reason": a.error_reason} for a in errors]}

    def adjust(self, db: Session, user_id: str, plan_id: int, body: dict):
        repo = ExamRepository(db, user_id)
        # preview 是纯计算；confirm 才取得写锁并重新校验。
        if body["mode"] == "preview":
            return self._adjust_preview(repo, plan_id, body)
        with repo.write():
            plan = require(repo.plan(plan_id))
            request_hash = digest({k: body[k] for k in ("reason", "daily_minutes", "expected_revision", "basis")})
            entry = next((h for h in plan.change_history if h["key"] == body["idempotency_key"]), None)
            if entry:
                if entry["request_hash"] != request_hash:
                    fail(409, "idempotency_conflict", "调整键已用于其他请求")
                return self._plan_view(require(repo.plan(entry.get("next_plan_id", plan.id))))
            if len(body["idempotency_key"]) < 8:
                fail(422, "key_required", "确认调整必须携带幂等键")
            preview = self._adjust_preview(repo, plan_id, body)
            if preview["basis"] != body["basis"]:
                fail(409, "preview_changed", "任务或证据已变化，请重新预览")
            if body["reason"] == "next_week" and preview["_week"]["week_start"] > rules.today().isoformat():
                fail(409, "week_not_finished", "可以提前预览下周；请在本周结束后再确认，当前任务继续保留")
            stamp = {"key": body["idempotency_key"], "request_hash": request_hash,
                     "at": rules.now().isoformat(), "reason": body["reason"], "before": preview["before"], "after": preview["after"]}
            if body["reason"] in ("next_week", "recover"):
                for task in repo.tasks(plan.id):
                    if task.status == "pending":
                        task.status = "cancelled"
                plan.status = "superseded"
                repo.db.flush()
                new_plan = self._create_plan(repo, preview["_week"], "adjust:" + body["idempotency_key"])
                # 未完成但已开始的任务保留内容和ID，显式恢复到新计划。
                for task in repo.tasks(plan.id):
                    if task.status in ("in_progress", "paused"):
                        task.plan_id = new_plan.id
                        task.scheduled_date = preview["_week"]["week_start"]
                stamp["next_plan_id"] = new_plan.id
                plan.change_history = [*plan.change_history, stamp]
                new_plan.change_history = list(plan.change_history)
                return self._plan_view(new_plan)
            kept = set(preview["kept_ids"])
            for task in repo.tasks(plan.id):
                if task.scheduled_date == rules.today().isoformat() and task.status == "pending" and task.id not in kept:
                    task.status = "cancelled"
            for index, replacement in enumerate(preview.get("_replacements", [])):
                repo.add(ExamTask(user_id=user_id, plan_id=plan.id,
                                 task_key=f"adjust:{plan.id}:{body['idempotency_key']}:{index}", **replacement))
            index = (rules.today() - date.fromisoformat(plan.week_start)).days
            values = list(plan.weekly_minutes)
            values[index] = body["daily_minutes"]
            plan.weekly_minutes, plan.revision = values, plan.revision + 1
            plan.change_history = [*plan.change_history, stamp]
            return self._plan_view(plan)

    def _adjust_preview(self, repo, plan_id, body):
        plan = require(repo.plan(plan_id))
        if plan.status != "active" or plan.revision != body["expected_revision"]:
            fail(409, "revision_conflict", "计划版本已变化，请刷新")
        package = self.content.load()
        basis = digest({"plan": self._plan_view(plan), "tasks": self._state_basis(repo), "attempts": self._attempts(repo, package),
                        "reason": body["reason"], "minutes": body["daily_minutes"], "date": rules.today().isoformat(), "content": package["version"]})
        # datetime 在依据中先转换为字符串，保持 JSON 哈希稳定。
        if body["reason"] in ("next_week", "recover"):
            start = max(rules.today(), date.fromisoformat(plan.week_end) + timedelta(days=1)) if body["reason"] == "next_week" else rules.today()
            target = {**plan.target_snapshot, "daily_minutes": body["daily_minutes"], "weekly_minutes": None}
            week = self.preview(repo.db, repo.user_id, target, start)
            carried = [t for t in repo.tasks(plan.id) if t.status in ("in_progress", "paused")]
            locked_minutes = sum(t.estimated_minutes for t in carried)
            locked_minutes += sum(t.estimated_minutes for t in repo.tasks() if t not in carried and
                                  ((t.status == "completed" and t.completed_at and t.completed_at.date().isoformat() == start.isoformat()
                                    and (t.kind != "diagnostic" or t.content.get("diagnostic_count") == 3)) or
                                   (t.plan_id is None and t.status in ("in_progress", "paused") and
                                    (t.kind == "review" or t.content.get("diagnostic_count") == 3))))
            if locked_minutes > body["daily_minutes"]:
                fail(409, "locked_budget", "已开始任务超过新预算，请先完成当前任务再恢复")
            # 首日先恢复锁定任务，其余新任务只装入剩余预算。
            first, other = [], []
            remaining = body["daily_minutes"] - locked_minutes
            for task in week["_tasks"]:
                if task["scheduled_date"] == start.isoformat():
                    if task["kind"] == "recall" and any(t.content.get("diagnostic_count") == 3 and
                        (t.status not in TERMINAL or (t.completed_at and t.completed_at.date() == start)) for t in repo.tasks()):
                        continue
                    if task["estimated_minutes"] <= remaining:
                        first.append(task)
                        remaining -= task["estimated_minutes"]
                else:
                    other.append(task)
            week["_tasks"] = first + other
            week["tasks"] = [{k: v for k, v in t.items() if k != "content"} for t in week["_tasks"]]
            return {"basis": basis, "reason": body["reason"], "before": plan.weekly_minutes,
                    "after": week["weekly_minutes"], "week": {k: v for k, v in week.items() if not k.startswith("_")},
                    "_week": week, "notice": "下周可以提前预览，本周结束后才能确认；已开始任务优先恢复，不补双倍欠账" if start > rules.today() else "未完成历史保留；已开始任务优先恢复，不补双倍欠账"}
        index = (rules.today() - date.fromisoformat(plan.week_start)).days
        if not 0 <= index < 7:
            fail(409, "week_expired", "本周计划已结束，请确认下周或恢复安排")
        tasks = [t for t in repo.tasks(plan.id) if t.scheduled_date == rules.today().isoformat() and t.status not in TERMINAL]
        locked = [t for t in tasks if t.status != "pending"]
        completed_minutes = sum(t.estimated_minutes for t in repo.tasks(plan.id)
                                if t.scheduled_date == rules.today().isoformat() and t.status == "completed")
        completed_minutes += sum(t.estimated_minutes for t in repo.tasks()
                                 if (t.kind == "review" or t.content.get("diagnostic_count") == 3) and t.plan_id != plan.id and
                                 ((t.completed_at and t.completed_at.date() == rules.today()) or
                                  (t.status in ("in_progress", "paused") and t.scheduled_date <= rules.today().isoformat())))
        remaining = body["daily_minutes"] - completed_minutes - sum(t.estimated_minutes for t in locked)
        if remaining < 0:
            fail(409, "locked_budget", "已开始任务超过新预算，请先完成当前任务再减量")
        # 20分钟恢复包优先回忆、练习与纠错，不继续新课。
        kept = list(locked)
        replacements = []
        for task in sorted((t for t in tasks if t.status == "pending"), key=lambda t: {"recall": 0, "practice": 1, "summary": 2}.get(t.kind, 3)):
            if body["daily_minutes"] <= 20 and task.kind in ("lesson", "transfer"):
                continue
            if body["daily_minutes"] <= 20:
                cost = {"recall": 5, "practice": 10, "summary": 5}.get(task.kind, task.estimated_minutes)
                if cost <= remaining and cost < task.estimated_minutes:
                    replacement = {k: getattr(task, k) for k in ("kind", "title", "skill_id", "scheduled_date", "reason")}
                    replacement.update(estimated_minutes=cost, content={**task.content, "questions": task.content.get("questions", [])[:2]})
                    replacements.append(replacement)
                    remaining -= cost
                    continue
            if task.estimated_minutes <= remaining:
                kept.append(task)
                remaining -= task.estimated_minutes
        return {"basis": basis, "reason": body["reason"], "before": plan.weekly_minutes[index], "after": body["daily_minutes"],
                "kept_ids": [t.id for t in kept], "kept": [self._task_summary(t) for t in kept],
                "replacement_tasks": [{k: v for k, v in task.items() if k != "content"} for task in replacements], "_replacements": replacements,
                "postponed": [self._task_summary(t) for t in tasks if t not in kept], "notice": "只减少今天未开始的任务，已提交与已开始内容保留"}


exam_learning_service = ExamLearningService()
