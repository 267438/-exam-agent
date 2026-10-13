"""实战剧场运行器。固定分支、显式保存，不调用模型，不写课程进度。"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.theater import TheaterEvent, TheaterRun
from app.repositories.ai_learning_repository import AiLearningRepository
from app.repositories.theater_repository import TheaterRepository
from app.services.public_course_catalog import get_course
from app.services.theater_content import (
    TheaterCatalog,
    decision_map,
    digest,
    ending_for,
    project_recap,
    project_run,
    scene_ids,
    scene_map,
    unlocked_evidence,
)


class TheaterError(Exception):
    def __init__(self, status: int, code: str, message: str, **extra):
        self.status = status
        self.detail = {"code": code, "message": message, **extra}
        super().__init__(message)


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class TheaterService:
    def __init__(self, catalog: TheaterCatalog | None = None):
        self.catalog = catalog or TheaterCatalog()

    def list_cases(self, db: Session, user_id: str) -> dict:
        repo = TheaterRepository(db)
        cases = []
        for case, release in self.catalog.published():
            prerequisite = self._prerequisite(db, user_id, case)
            active = repo.active_for_case(user_id, case["slug"])
            withdrawn = release["force_stop"] is True
            cases.append({
                "slug": case["slug"],
                "version": case["version"],
                "title": case["title"],
                "kicker": case["kicker"],
                "summary": case["summary"],
                "role": case["role"],
                "minutes": case["minutes"],
                "scenes": [{"id": scene["id"], "name": scene["name"]} for scene in case["scenes"]],
                "prerequisite": prerequisite,
                "available": prerequisite["met"] and not withdrawn,
                "unavailable_reason": "withdrawn" if withdrawn else None if prerequisite["met"] else "prerequisite",
                "active_run": None if active is None else self._active_summary(active),
            })
        return {
            "notice": None if cases else "暂无已发布案例",
            "cases": cases,
            "upcoming": self.catalog.upcoming(),
        }

    def list_runs(self, db: Session, user_id: str, status: str | None) -> dict:
        if status is not None and status not in ("active", "completed", "abandoned"):
            raise TheaterError(422, "invalid_status", "记录状态无效")
        rows = []
        for run in TheaterRepository(db).list_runs(user_id, status):
            case = run.content_snapshot if isinstance(run.content_snapshot, dict) else {}
            names = {scene.get("id"): scene.get("name") for scene in case.get("scenes") or [] if isinstance(scene, dict)}
            rows.append({
                "id": run.id,
                "case_slug": run.case_slug,
                "case_version": run.case_version,
                "title": case.get("title") or run.case_slug,
                "status": run.status,
                "current_scene": run.current_scene,
                "scene_name": names.get(run.current_scene) or "",
                "replay": run.parent_run_id is not None,
                "started_at": run.started_at.isoformat(),
                "completed_at": run.completed_at.isoformat() if run.completed_at else None,
            })
        return {"runs": rows}

    def start(self, db: Session, user_id: str, slug: str) -> dict:
        case, release = self._require_case(slug)
        repo = TheaterRepository(db)
        active = repo.active_for_case(user_id, slug)
        if active is not None:
            return self._view(db, user_id, active)
        if release["force_stop"]:
            raise TheaterError(409, "suspended", "这个案例已停用，已保存的记录仍可查看")
        prerequisite = self._prerequisite(db, user_id, case)
        if not prerequisite["met"]:
            raise TheaterError(
                409, "prerequisite", "还没到这则案例的前置进度",
                href=prerequisite["href"], label=prerequisite["label"], course_title=prerequisite["course_title"],
            )
        parent = repo.latest_completed(user_id, slug)
        return self._insert_run(db, user_id, case, parent.id if parent else None)

    def get_run(self, db: Session, user_id: str, run_id: str) -> dict:
        run = TheaterRepository(db).get(user_id, run_id)
        if run is None:
            raise TheaterError(404, "not_found", "记录不存在")
        return self._view(db, user_id, run)

    def record_event(self, db: Session, user_id: str, run_id: str, body: dict) -> dict:
        run = self._lock_active(db, user_id, run_id)
        kind = body["kind"]
        events = self._event_dicts(db, user_id, run.id)
        case = self._snapshot(run)
        if kind == "evidence_opened":
            evidence_id = body.get("evidence_id") or ""
            visible = {item["id"] for item in unlocked_evidence(case, run.current_scene, decision_map(events), completed=False)}
            if evidence_id not in visible:
                raise TheaterError(409, "not_ready", "这份证据还没有出现")
            payload = {"evidence_id": evidence_id}
            scene_id = run.current_scene
            duplicate = any(event["kind"] == "evidence_opened" and event["payload"].get("evidence_id") == evidence_id for event in events)
        else:
            scene_id = body.get("scene_id") or run.current_scene
            order = scene_ids(case)
            if scene_id not in order or order.index(scene_id) > order.index(run.current_scene):
                raise TheaterError(409, "not_ready", "这一幕还没有开始")
            payload = {"scene_id": scene_id}
            duplicate = any(event["kind"] == "hint_used" and event["scene_id"] == scene_id for event in events)
        if self._claim(db, user_id, run.id, body["client_request_id"], kind, payload) is not None or duplicate:
            return self._view(db, user_id, run)
        self._append(db, run, kind, scene_id, payload, body["client_request_id"])
        return self._commit(db, user_id, run)

    def decide(self, db: Session, user_id: str, run_id: str, body: dict) -> dict:
        run = self._lock_active(db, user_id, run_id)
        case = self._snapshot(run)
        scene = scene_map(case)[run.current_scene]
        choice_id = body["choice_id"]
        reason = body["reason"].strip()
        choice = next((item for item in scene["choices"] if item["id"] == choice_id), None)
        if choice is None:
            raise TheaterError(422, "invalid_choice", "这个行动不在当前幕")
        payload = {"choice_id": choice_id, "reason": reason, "scene_id": run.current_scene}
        if self._claim(db, user_id, run.id, body["client_request_id"], "decision", payload):
            return self._view(db, user_id, run)
        self._expect_revision(run, body["expected_revision"])
        decisions = decision_map(self._event_dicts(db, user_id, run.id))
        previous = decisions.get(run.current_scene)
        if previous is not None:
            if previous.get("choice_id") == choice_id and (previous.get("reason") or "") == reason:
                return self._view(db, user_id, run)
            raise TheaterError(409, "already_submitted", "这一幕的选择已经保存，不能改")
        self._append(db, run, "decision", run.current_scene, payload, body["client_request_id"])
        run.revision += 1
        run.updated_at = utcnow()
        return self._commit(db, user_id, run)

    def advance(self, db: Session, user_id: str, run_id: str, body: dict) -> dict:
        run = self._lock_active(db, user_id, run_id)
        if self._same_action(db, user_id, run, body["client_request_id"], "advance"):
            return self._view(db, user_id, run)
        case = self._snapshot(run)
        order = scene_ids(case)
        decisions = decision_map(self._event_dicts(db, user_id, run.id))
        if run.current_scene not in decisions:
            raise TheaterError(409, "not_ready", "先提交这一幕的选择")
        if run.current_scene == order[-1]:
            raise TheaterError(409, "must_finish", "最后一幕请完成交接")
        self._expect_revision(run, body["expected_revision"])
        destination = order[order.index(run.current_scene) + 1]
        payload = {"from_scene": run.current_scene, "to_scene": destination}
        self._append(db, run, "advance", run.current_scene, payload, body["client_request_id"])
        run.current_scene = destination
        run.revision += 1
        run.updated_at = utcnow()
        return self._commit(db, user_id, run)

    def finish(self, db: Session, user_id: str, run_id: str, body: dict) -> dict:
        run = self._lock_mutable(db, user_id, run_id)
        if run.status == "completed":
            existing = TheaterRepository(db).find_request(user_id, body["client_request_id"])
            if existing is not None and (existing.run_id != run.id or existing.kind != "finish"):
                raise TheaterError(409, "request_conflict", "这次提交和已保存的记录不一致，请刷新后再试")
            return self.recap(db, user_id, run.id)
        if run.status != "active":
            raise TheaterError(409, "closed", "这局已经结束，不能再提交")
        self._ensure_not_suspended(run)
        case = self._snapshot(run)
        order = scene_ids(case)
        decisions = decision_map(self._event_dicts(db, user_id, run.id))
        if run.current_scene != order[-1] or run.current_scene not in decisions:
            raise TheaterError(409, "not_ready", "先提交最后一幕的选择")
        handoff = decisions[run.current_scene].get("reason") or ""
        code, _ending = ending_for(case, decisions)
        payload = {"handoff": handoff, "ending_code": code}
        if self._claim(db, user_id, run.id, body["client_request_id"], "finish", payload):
            return self.recap(db, user_id, run.id)
        self._expect_revision(run, body["expected_revision"])
        now = utcnow()
        self._append(db, run, "finish", run.current_scene, payload, body["client_request_id"])
        run.status = "completed"
        run.completed_at = now
        run.updated_at = now
        run.revision += 1
        self._commit(db, user_id, run)
        return self.recap(db, user_id, run.id)

    def abandon(self, db: Session, user_id: str, run_id: str) -> dict:
        run = self._lock_mutable(db, user_id, run_id)
        if run.status == "abandoned":
            return self._view(db, user_id, run)
        if run.status != "active":
            raise TheaterError(409, "closed", "已完成的记录不能放弃")
        run.status = "abandoned"
        run.revision += 1
        run.updated_at = utcnow()
        return self._commit(db, user_id, run)

    def replay(self, db: Session, user_id: str, run_id: str) -> dict:
        source = TheaterRepository(db).get(user_id, run_id)
        if source is None:
            raise TheaterError(404, "not_found", "记录不存在")
        if source.status != "completed":
            raise TheaterError(409, "not_completed", "调查还没有结束")
        case, release = self._require_case(source.case_slug)
        if release["force_stop"] or release["version"] != source.case_version:
            case = source.content_snapshot
            if release["force_stop"] and release["version"] == source.case_version:
                raise TheaterError(409, "suspended", "这个案例已停用，已保存的记录仍可查看")
        active = TheaterRepository(db).active_for_case(user_id, source.case_slug)
        if active is not None:
            raise TheaterError(
                409, "active_exists", "你还有一局进行中的调查，可以续做，或先放弃再开新局",
                active_run_id=active.id,
            )
        if not isinstance(case, dict):
            raise TheaterError(503, "unavailable", "案例暂时不能开始")
        return self._insert_run(db, user_id, case, source.id)

    def recap(self, db: Session, user_id: str, run_id: str) -> dict:
        run = TheaterRepository(db).get(user_id, run_id)
        if run is None:
            raise TheaterError(404, "not_found", "记录不存在")
        if run.status != "completed":
            raise TheaterError(409, "not_completed", "调查还没有结束")
        try:
            return project_recap(
                self._snapshot(run),
                run_id=run.id,
                status=run.status,
                parent_run_id=run.parent_run_id,
                events=self._event_dicts(db, user_id, run.id),
                completed_at=run.completed_at.isoformat() if run.completed_at else None,
            )
        except ValueError:
            raise TheaterError(503, "unavailable", "这局记录暂时不能读取") from None

    def _insert_run(self, db: Session, user_id: str, case: dict, parent_run_id: str | None) -> dict:
        now = utcnow()
        snapshot = json_copy(case)
        run = TheaterRun(
            id=new_id(),
            user_id=user_id,
            case_slug=snapshot["slug"],
            case_version=snapshot["version"],
            content_hash=digest(snapshot),
            content_snapshot=snapshot,
            status="active",
            current_scene=scene_ids(snapshot)[0],
            revision=1,
            started_at=now,
            updated_at=now,
            parent_run_id=parent_run_id,
        )
        db.add(run)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            active = TheaterRepository(db).active_for_case(user_id, snapshot["slug"])
            if active is None:
                raise TheaterError(409, "active_exists", "你还有一局进行中的调查，可以续做，或先放弃再开新局") from None
            return self._view(db, user_id, active)
        return self._view(db, user_id, run)

    def _view(self, db: Session, user_id: str, run: TheaterRun) -> dict:
        try:
            return project_run(
                self._snapshot(run),
                run_id=run.id,
                status=run.status,
                current_scene=run.current_scene,
                revision=run.revision,
                parent_run_id=run.parent_run_id,
                events=self._event_dicts(db, user_id, run.id),
                suspended=self._suspended(run),
            )
        except ValueError:
            raise TheaterError(503, "unavailable", "这局记录暂时不能读取") from None

    def _snapshot(self, run: TheaterRun) -> dict:
        case = run.content_snapshot
        if not isinstance(case, dict):
            raise TheaterError(503, "unavailable", "这局记录暂时不能读取")
        return case

    def _event_dicts(self, db: Session, user_id: str, run_id: str) -> list[dict]:
        return [
            {"kind": event.kind, "scene_id": event.scene_id, "payload": event.payload or {}, "seq": event.seq}
            for event in TheaterRepository(db).events(user_id, run_id)
        ]

    def _append(self, db: Session, run: TheaterRun, kind: str, scene_id: str, payload: dict, request_id: str) -> None:
        db.add(TheaterEvent(
            run_id=run.id,
            user_id=run.user_id,
            seq=TheaterRepository(db).next_seq(run.user_id, run.id),
            scene_id=scene_id,
            kind=kind,
            payload=payload,
            client_request_id=request_id,
            created_at=utcnow(),
        ))

    def _same_action(self, db: Session, user_id: str, run: TheaterRun, request_id: str, kind: str):
        existing = TheaterRepository(db).find_request(user_id, request_id)
        if existing is None:
            return None
        if existing.run_id != run.id or existing.kind != kind:
            raise TheaterError(409, "request_conflict", "这次提交和已保存的记录不一致，请刷新后再试")
        return existing

    def _commit(self, db: Session, user_id: str, run: TheaterRun) -> dict:
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise TheaterError(409, "request_conflict", "这次提交和已保存的记录不一致，请刷新后再试") from None
        return self._view(db, user_id, run)

    def _claim(self, db: Session, user_id: str, run_id: str, request_id: str, kind: str, payload: dict):
        existing = TheaterRepository(db).find_request(user_id, request_id)
        if existing is None:
            return None
        if existing.run_id != run_id or existing.kind != kind or existing.payload != payload:
            raise TheaterError(409, "request_conflict", "这次提交和已保存的记录不一致，请刷新后再试")
        return existing

    def _lock_active(self, db: Session, user_id: str, run_id: str) -> TheaterRun:
        run = self._lock_mutable(db, user_id, run_id)
        if run.status != "active":
            raise TheaterError(409, "closed", "这局已经结束，不能再提交")
        self._ensure_not_suspended(run)
        return run

    def _lock_mutable(self, db: Session, user_id: str, run_id: str) -> TheaterRun:
        run = TheaterRepository(db).lock(user_id, run_id)
        if run is None:
            raise TheaterError(404, "not_found", "记录不存在")
        return run

    def _expect_revision(self, run: TheaterRun, expected: int) -> None:
        if run.revision != expected:
            raise TheaterError(409, "revision_conflict", "本局已在另一页推进，刷新继续")

    def _ensure_not_suspended(self, run: TheaterRun) -> None:
        if self._suspended(run):
            raise TheaterError(409, "suspended", "这个案例已停用，已保存的记录仍可查看")

    def _suspended(self, run: TheaterRun) -> bool:
        loaded = self.catalog.get(run.case_slug)
        if loaded is None:
            return False
        _case, release = loaded
        return release["force_stop"] is True and release["version"] == run.case_version

    def _require_case(self, slug: str):
        state = self.catalog.availability(slug)
        if state == "missing":
            raise TheaterError(404, "not_found", "案例不存在")
        if state == "invalid":
            raise TheaterError(503, "unavailable", "案例暂时不能开始")
        loaded = self.catalog.get(slug)
        if loaded is None:
            raise TheaterError(503, "unavailable", "案例暂时不能开始")
        return loaded

    def _prerequisite(self, db: Session, user_id: str, case: dict) -> dict:
        raw = case["prerequisite"]
        course_slug = raw["course_slug"]
        required = raw["min_passed_day"]
        passed = AiLearningRepository(db).list_passed_quiz_days(user_id=user_id, course_slug=course_slug)
        spec = get_course(course_slug)
        return {
            "met": max(passed or [0]) >= required,
            "label": raw["label"],
            "course_slug": course_slug,
            "course_title": spec.title,
            "required_day": required,
            "href": f"/public-courses/{course_slug}",
        }

    def _active_summary(self, run: TheaterRun) -> dict:
        case = run.content_snapshot if isinstance(run.content_snapshot, dict) else {}
        order = [scene.get("id") for scene in case.get("scenes") or [] if isinstance(scene, dict)]
        names = {scene.get("id"): scene.get("name") for scene in case.get("scenes") or [] if isinstance(scene, dict)}
        index = order.index(run.current_scene) + 1 if run.current_scene in order else 1
        return {
            "id": run.id,
            "scene_index": index,
            "scene_count": len(order) or 3,
            "scene_name": names.get(run.current_scene) or "",
        }


def json_copy(value: dict) -> dict:
    import json
    return json.loads(json.dumps(value, ensure_ascii=False))


def new_id() -> str:
    import uuid
    return str(uuid.uuid4())


theater_service = TheaterService()
