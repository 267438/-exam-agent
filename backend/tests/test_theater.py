"""实战剧场回归：合成 PostgreSQL，不调用模型，不改真实课程数据。"""
import copy
import json
import sys
import tempfile
import unittest
import uuid
from itertools import product
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.business_fixture import configure_database, reset_database
configure_database()

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.database import SessionLocal, engine
from app.main import create_app
from app.models.ai_learning import AiLearningProgress
from app.models.theater import TheaterEvent, TheaterRun
from app.models.user import User
from app.models.wrong_question import WrongQuestion
from app.services.llm_service import LLMService
from app.services.security import issue_token
from app.services.theater_content import TheaterCatalog, validate_case
from app.services.theater_service import theater_service
from app.services.today_service import today_service
from app.services.usage_service import usage_service

CASE_PATH = Path(__file__).resolve().parents[2] / "docs" / "theater" / "citation-mismatch" / "case.json"
CASE = json.loads(CASE_PATH.read_text(encoding="utf-8"))


def rid(prefix: str) -> str:
    return prefix + uuid.uuid4().hex


class TheaterTest(unittest.TestCase):
    def setUp(self):
        reset_database(engine)
        with SessionLocal() as db:
            db.add_all([
                User(id="theater-a", display_name="甲", password_hash="unused", is_active=True),
                User(id="theater-b", display_name="乙", password_hash="unused", is_active=True),
            ])
            db.commit()
        theater_service.catalog = TheaterCatalog()
        self.client = TestClient(create_app())
        self.headers = {"Authorization": "Bearer " + issue_token("theater-a")}
        self.other = {"Authorization": "Bearer " + issue_token("theater-b")}
        self.addCleanup(self.client.close)

    def grant(self, user_id: str, day: int = 4, course: str = "agent-learning"):
        with SessionLocal() as db:
            db.add(AiLearningProgress(
                user_id=user_id, course_slug=course, day=day, quiz_taken=True, quiz_score=3, quiz_total=3,
            ))
            db.commit()

    def request(self, method: str, path: str, body=None, headers=None):
        headers = headers or self.headers
        if method == "GET":
            return self.client.get("/api/theater/" + path, headers=headers)
        return self.client.post("/api/theater/" + path, json=body, headers=headers)

    def test_package_rejects_broken_rules(self):
        validate_case(CASE)
        missing = copy.deepcopy(CASE)
        missing["endings"]["boundaries_covered"]["when"]["s2"] = "nope"
        with self.assertRaises(ValueError):
            validate_case(missing)
        leaked = copy.deepcopy(CASE)
        leaked["summary"] += "E23-v1"
        with self.assertRaises(ValueError):
            validate_case(leaked)
        sample = copy.deepcopy(CASE)
        sample["regression"][0]["expect"] = "不存在的预期"
        with self.assertRaises(ValueError):
            validate_case(sample)

    def test_prerequisite_hides_case_material(self):
        self.grant("theater-b", day=12, course="java-basics")
        self.grant("theater-b", day=3, course="agent-learning")
        listed = self.request("GET", "cases", headers=self.other)
        self.assertEqual(listed.status_code, 200, listed.text)
        card = listed.json()["cases"][0]
        self.assertFalse(card["available"])
        self.assertEqual(card["prerequisite"]["href"], "/public-courses/agent-learning")
        self.assertNotIn("DOC-EXPORT-014", listed.text)
        self.assertNotIn("plan=free", listed.text)
        blocked = self.request("POST", "cases/citation-mismatch/runs", headers=self.other)
        self.assertEqual(blocked.status_code, 409, blocked.text)
        self.assertEqual(blocked.json()["detail"]["code"], "prerequisite")
        self.assertNotIn("适用对象不一致", blocked.text)
        with patch.object(LLMService, "chat_completion", side_effect=AssertionError("llm")), \
             patch.object(LLMService, "chat_completion_stream", side_effect=AssertionError("llm")), \
             patch.object(usage_service, "assert_quota", side_effect=AssertionError("quota")):
            self.grant("theater-a", day=4)
            opened = self.request("POST", "cases/citation-mismatch/runs")
        self.assertEqual(opened.status_code, 200, opened.text)
        self.assertEqual(opened.json()["scene"]["id"], "s1")
        self.assertNotIn("result.version: legacy", opened.text)
        self.assertNotIn("先核对引用适用于谁", opened.text)

    def test_every_branch_matches_fixed_rules_without_future_facts(self):
        self.grant("theater-a")
        covered = CASE["endings"]["boundaries_covered"]["when"]
        choices = [[item["id"] for item in scene["choices"]] for scene in CASE["scenes"]]
        seen = set()
        with SessionLocal() as db, \
             patch.object(LLMService, "chat_completion", side_effect=AssertionError("llm")), \
             patch.object(LLMService, "chat_completion_stream", side_effect=AssertionError("llm")):
            progress_before = db.scalar(select(func.count()).select_from(AiLearningProgress))
            wrong_before = db.scalar(select(func.count()).select_from(WrongQuestion))
            for combo in product(*choices):
                run = theater_service.start(db, "theater-a", "citation-mismatch")
                for scene, choice_id in zip(CASE["scenes"], combo):
                    self.assertEqual(run["current_scene_id"], scene["id"])
                    blob = json.dumps(run, ensure_ascii=False)
                    for item in scene["choices"]:
                        self.assertNotIn(item["consequence"], blob)
                    if scene["id"] != "s3":
                        self.assertNotIn("链接有效不能替代功能验证", blob)
                    self.assertNotIn("关键边界已覆盖", blob)
                    self.assertNotIn("参考处理路径", blob)
                    run = theater_service.decide(db, "theater-a", run["id"], {
                        "choice_id": choice_id,
                        "reason": "依据" + choice_id,
                        "expected_revision": run["revision"],
                        "client_request_id": rid("d"),
                    })
                    chosen = next(item for item in scene["choices"] if item["id"] == choice_id)
                    blob = json.dumps(run, ensure_ascii=False)
                    self.assertIn(chosen["consequence"], blob)
                    for item in scene["choices"]:
                        if item["id"] != choice_id:
                            self.assertNotIn(item["consequence"], blob)
                    if scene["id"] != "s3":
                        run = theater_service.advance(db, "theater-a", run["id"], {
                            "expected_revision": run["revision"],
                            "client_request_id": rid("a"),
                        })
                recap = theater_service.finish(db, "theater-a", run["id"], {
                    "expected_revision": run["revision"],
                    "client_request_id": rid("f"),
                })
                expected = "boundaries_covered" if combo[1] == covered["s2"] and combo[2] == covered["s3"] else "needs_regression"
                self.assertEqual(recap["ending_code"], expected)
                self.assertEqual(recap["summary"], CASE["endings"][expected]["summary"])
                self.assertEqual(recap["handoff"], "依据" + combo[2])
                self.assertEqual([step["scene_id"] for step in recap["trail"]], ["s1", "s2", "s3"])
                seen.add(expected)
            self.assertEqual(seen, {"boundaries_covered", "needs_regression"})
            self.assertEqual(db.scalar(select(func.count()).select_from(AiLearningProgress)), progress_before)
            self.assertEqual(db.scalar(select(func.count()).select_from(WrongQuestion)), wrong_before)
            row = db.scalars(select(AiLearningProgress).where(AiLearningProgress.user_id == "theater-a")).one()
            self.assertEqual(row.quiz_score, 3)
            today = today_service.get_today(db, "theater-a")
            self.assertNotIn("theater", json.dumps(today))

    def test_retry_conflict_and_recovery(self):
        self.grant("theater-a")
        started = self.request("POST", "cases/citation-mismatch/runs")
        self.assertEqual(started.status_code, 200, started.text)
        run = started.json()
        body = {
            "choice_id": "recall",
            "reason": "先看适用范围",
            "expected_revision": run["revision"],
            "client_request_id": "retry-same-01",
        }
        first = self.request("POST", f"runs/{run['id']}/decisions", body)
        second = self.request("POST", f"runs/{run['id']}/decisions", body)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual(first.json()["revision"], second.json()["revision"])
        with SessionLocal() as db:
            count = db.scalar(select(func.count()).select_from(TheaterEvent).where(TheaterEvent.run_id == run["id"]))
        self.assertEqual(count, 1)
        clash = self.request("POST", f"runs/{run['id']}/decisions", {**body, "reason": "另一句"})
        self.assertEqual(clash.status_code, 409, clash.text)
        self.assertEqual(clash.json()["detail"]["code"], "request_conflict")
        stale = self.request("POST", f"runs/{run['id']}/decisions", {
            "choice_id": "prompt",
            "reason": "换一条",
            "expected_revision": run["revision"],
            "client_request_id": "retry-other-01",
        })
        self.assertEqual(stale.status_code, 409, stale.text)
        self.assertEqual(stale.json()["detail"]["code"], "revision_conflict")
        restored = self.request("GET", f"runs/{run['id']}")
        self.assertEqual(restored.status_code, 200, restored.text)
        self.assertEqual(restored.json()["scene"]["submission"]["reason"], "先看适用范围")
        self.assertEqual(restored.json()["scene"]["submission"]["choice_id"], "recall")
        advance = {
            "expected_revision": restored.json()["revision"],
            "client_request_id": "advance-same-01",
        }
        moved = self.request("POST", f"runs/{run['id']}/advance", advance)
        again = self.request("POST", f"runs/{run['id']}/advance", advance)
        self.assertEqual(moved.status_code, 200, moved.text)
        self.assertEqual(again.status_code, 200, again.text)
        self.assertEqual(again.json()["current_scene_id"], "s2")
        scored = self.request("POST", f"runs/{run['id']}/decisions", {**body, "score": 87, "client_request_id": "score-no-01"})
        self.assertEqual(scored.status_code, 422, scored.text)

    def test_reads_do_not_write_and_users_stay_isolated(self):
        self.grant("theater-a")
        run = self.request("POST", "cases/citation-mismatch/runs").json()
        with SessionLocal() as db:
            before = db.get(TheaterRun, run["id"]).updated_at
            events = db.scalar(select(func.count()).select_from(TheaterEvent))
        with patch.object(LLMService, "chat_completion", side_effect=AssertionError("llm")):
            self.assertEqual(self.request("GET", "cases").status_code, 200)
            loaded = self.request("GET", f"runs/{run['id']}")
            self.assertEqual(self.request("GET", f"runs/{run['id']}/recap").status_code, 409)
        self.assertEqual(loaded.status_code, 200, loaded.text)
        with SessionLocal() as db:
            self.assertEqual(db.get(TheaterRun, run["id"]).updated_at, before)
            self.assertEqual(db.scalar(select(func.count()).select_from(TheaterEvent)), events)
        self.assertEqual(self.request("GET", f"runs/{run['id']}", headers=self.other).status_code, 404)
        denied = self.request("POST", f"runs/{run['id']}/decisions", {
            "choice_id": "recall", "reason": "越权", "expected_revision": 1, "client_request_id": "other-user-01",
        }, headers=self.other)
        self.assertEqual(denied.status_code, 404, denied.text)
        self.request("POST", f"runs/{run['id']}/decisions", {
            "choice_id": "link", "reason": "第一条", "expected_revision": 1, "client_request_id": "owner-link-01",
        })
        self.request("POST", f"runs/{run['id']}/advance", {"expected_revision": 2, "client_request_id": "owner-next-01"})
        self.request("POST", f"runs/{run['id']}/decisions", {
            "choice_id": "filter", "reason": "过滤", "expected_revision": 3, "client_request_id": "owner-filter-01",
        })
        self.request("POST", f"runs/{run['id']}/advance", {"expected_revision": 4, "client_request_id": "owner-next-02"})
        self.request("POST", f"runs/{run['id']}/decisions", {
            "choice_id": "boundaries", "reason": "三类都看", "expected_revision": 5, "client_request_id": "owner-end-01",
        })
        finished = self.request("POST", f"runs/{run['id']}/finish", {
            "expected_revision": 6, "client_request_id": "owner-finish-01",
        })
        self.assertEqual(finished.status_code, 200, finished.text)
        self.assertEqual(finished.json()["summary"], "关键边界已覆盖")
        original = self.request("GET", f"runs/{run['id']}/recap").json()
        replay = self.request("POST", f"runs/{run['id']}/replay")
        self.assertEqual(replay.status_code, 200, replay.text)
        self.assertNotEqual(replay.json()["id"], run["id"])
        self.assertTrue(replay.json()["replay"])
        self.assertEqual(replay.json()["current_scene_id"], "s1")
        self.assertIsNone(replay.json()["scene"]["submission"])
        blocked = self.request("POST", f"runs/{run['id']}/replay")
        self.assertEqual(blocked.status_code, 409, blocked.text)
        self.assertEqual(blocked.json()["detail"]["active_run_id"], replay.json()["id"])
        self.assertEqual(self.request("GET", f"runs/{run['id']}/recap").json()["trail"][0]["choice_label"], original["trail"][0]["choice_label"])
        self.assertEqual(self.request("POST", f"runs/{replay.json()['id']}/abandon").status_code, 200)

    def test_unpublished_case_cannot_start(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "citation-mismatch"
            target.mkdir()
            (target / "case.json").write_text(json.dumps(CASE, ensure_ascii=False), encoding="utf-8")
            (target / "release.json").write_text(json.dumps({
                "slug": "citation-mismatch", "version": "1", "sha256": "0" * 64,
                "reviewer": "synthetic", "human_reviewed": True, "reviewed_at": "2026-10-12", "force_stop": False,
            }), encoding="utf-8")
            (Path(temp) / "catalog.json").write_text(json.dumps({"upcoming": [{"title": "Java 需求评审"}]}), encoding="utf-8")
            theater_service.catalog = TheaterCatalog(Path(temp))
            listed = self.request("GET", "cases")
            self.assertEqual(listed.json()["notice"], "暂无已发布案例")
            self.assertEqual(listed.json()["upcoming"][0]["status"], "preparing")
            self.grant("theater-a")
            blocked = self.request("POST", "cases/citation-mismatch/runs")
            self.assertEqual(blocked.status_code, 503, blocked.text)


if __name__ == "__main__":
    try:
        unittest.main(verbosity=2)
    finally:
        engine.dispose()
