"""小白须知内容与发布脚本。不连接数据库，不把关键词通过当成政策已审核。"""
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.exam_guide import (CURRENT_NOTE, GUIDE_DIR, PAST_NOTE, REQUIRED_FACT_IDS, SECTION_IDS,
                                     ExamGuide, GuideUnavailable, digest, shanghai_today, validate_guide)
from scripts.exam_guide import main

BACKEND = Path(__file__).resolve().parents[1]
PACKAGE = json.loads((GUIDE_DIR / "guide.json").read_text(encoding="utf-8"))


def copy_guide(directory: Path, package=None):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "guide.json").write_text(json.dumps(package or PACKAGE, ensure_ascii=False), encoding="utf-8")


class ExamGuideTest(unittest.TestCase):
    def test_structure_constraints_do_not_certify_policy(self):
        """关键词和引用检查只约束本页定位，不证明公告事实已经人工核对。"""
        validate_guide(PACKAGE)
        self.assertEqual([item["id"] for item in PACKAGE["sections"]], list(SECTION_IDS))
        self.assertEqual({item["id"] for item in PACKAGE["facts"]}, set(REQUIRED_FACT_IDS))
        self.assertEqual(len(PACKAGE["facts"]), len({item["id"] for item in PACKAGE["facts"]}))
        referenced = []
        for section in PACKAGE["sections"]:
            referenced.extend(section["fact_ids"])
            for step in section["steps"]:
                referenced.extend(step["fact_ids"])
        self.assertEqual(set(referenced), set(REQUIRED_FACT_IDS))

    def test_validator_rejects_invalid_copies(self):
        missing_phrase = json.loads(json.dumps(PACKAGE))
        choose = missing_phrase["sections"][3]
        choose["paragraphs"] = [text.replace("不提供职位检索", "不查询职位表") for text in choose["paragraphs"]]
        banned = json.loads(json.dumps(PACKAGE))
        banned["sections"][3]["paragraphs"].append("推荐你报这个职位")
        orphan = json.loads(json.dumps(PACKAGE))
        orphan["facts"].append({**orphan["facts"][0], "id": "extra-fact"})
        unknown = json.loads(json.dumps(PACKAGE))
        unknown["sections"][0]["fact_ids"] = ["missing-fact"]
        bad_url = json.loads(json.dumps(PACKAGE))
        bad_url["facts"][0]["source_url"] = "ftp://example.test/notice"
        for package in (missing_phrase, banned, orphan, unknown, bad_url):
            with self.assertRaises(ValueError):
                validate_guide(package)

    def test_cycle_uses_shanghai_date(self):
        self.assertEqual(shanghai_today(datetime(2026, 3, 15, 16, tzinfo=ZoneInfo("UTC"))), date(2026, 3, 16))
        with tempfile.TemporaryDirectory() as raw:
            directory = Path(raw)
            copy_guide(directory)
            guide = ExamGuide(directory)
            (directory / "release.json").write_text(json.dumps({
                "sha256": digest(PACKAGE), "reviewer": "synthetic-test-fixture",
                "human_reviewed": True, "reviewed_at": "2026-10-12T12:00:00+08:00",
            }), encoding="utf-8")
            past = guide.public_guide(date(2026, 10, 12))
            current = guide.public_guide(date(2026, 1, 7))
            boundary = guide.public_guide(date(2026, 3, 15))
            next_day = guide.public_guide(date(2026, 3, 16))
        self.assertEqual(past["cycle_status"], "past")
        self.assertEqual(past["cycle_note"], PAST_NOTE)
        self.assertEqual(current["cycle_status"], "current")
        self.assertEqual(current["cycle_note"], CURRENT_NOTE)
        self.assertEqual(boundary["cycle_status"], "current")
        self.assertEqual(next_day["cycle_status"], "past")
        self.assertEqual(len(past["sections"]), 5)
        self.assertNotIn("reviewer", past)

    def test_unpublished_responses_hide_facts(self):
        with tempfile.TemporaryDirectory() as raw:
            directory = Path(raw)
            copy_guide(directory)
            guide = ExamGuide(directory)
            self.assertFalse(guide.public_guide(date(2026, 10, 12))["available"])
            cases = [
                {"sha256": "0" * 64, "reviewer": "synthetic-test-fixture", "human_reviewed": True, "reviewed_at": "2026-10-12T12:00:00+08:00"},
                {"sha256": digest(PACKAGE), "human_reviewed": True, "reviewed_at": "2026-10-12T12:00:00+08:00"},
                {"sha256": digest(PACKAGE), "reviewer": "   ", "human_reviewed": True, "reviewed_at": "2026-10-12T12:00:00+08:00"},
                {"sha256": digest(PACKAGE), "reviewer": "synthetic-test-fixture", "human_reviewed": True, "reviewed_at": "2026-10-12T12:00:00"},
                {"sha256": digest(PACKAGE), "reviewer": "synthetic-test-fixture", "human_reviewed": True, "reviewed_at": "not-a-time"},
                {"sha256": digest(PACKAGE), "reviewer": "synthetic-test-fixture", "human_reviewed": "true", "reviewed_at": "2026-10-12T12:00:00+08:00"},
            ]
            (directory / "release.json").write_text("{", encoding="utf-8")
            cases.insert(0, None)
            for case in cases:
                if case is None:
                    (directory / "release.json").write_text("{", encoding="utf-8")
                else:
                    (directory / "release.json").write_text(json.dumps(case), encoding="utf-8")
                body = guide.public_guide(date(2026, 10, 12))
                self.assertFalse(body["available"])
                self.assertEqual(body["sections"], [])
                self.assertEqual(body["facts"], [])
            changed = json.loads(json.dumps(PACKAGE))
            changed["disclaimer"] += "。"
            (directory / "release.json").write_text(json.dumps({
                "sha256": digest(PACKAGE), "reviewer": "synthetic-test-fixture",
                "human_reviewed": True, "reviewed_at": "2026-10-12T12:00:00+08:00",
            }), encoding="utf-8")
            copy_guide(directory, changed)
            hidden = guide.public_guide(date(2026, 10, 12))
            self.assertFalse(hidden["available"])
            self.assertEqual(hidden["facts"], [])

    def test_broken_package_is_unavailable(self):
        with tempfile.TemporaryDirectory() as raw:
            directory = Path(raw)
            guide = ExamGuide(directory)
            with self.assertRaises(GuideUnavailable):
                guide.public_guide()
            (directory / "guide.json").write_text("{", encoding="utf-8")
            with self.assertRaises(GuideUnavailable):
                guide.public_guide()
            broken = json.loads(json.dumps(PACKAGE))
            broken["sections"] = broken["sections"][:-1]
            copy_guide(directory, broken)
            with self.assertRaises(GuideUnavailable):
                guide.public_guide()

    def test_publish_script_requires_human_confirmation(self):
        release_path = GUIDE_DIR / "release.json"
        release_before = release_path.read_bytes() if release_path.exists() else None
        with tempfile.TemporaryDirectory() as raw:
            directory = Path(raw)
            copy_guide(directory)
            for args in (
                ["--publish"],
                ["--publish", "--reviewer", "synthetic-test-fixture"],
                ["--publish", "--confirm-human-review"],
                ["--publish", "--reviewer", "   ", "--confirm-human-review"],
            ):
                result = subprocess.run(
                    [sys.executable, "-B", "-m", "scripts.exam_guide", "--directory", str(directory), *args],
                    cwd=BACKEND, capture_output=True, text=True, check=False,
                )
                self.assertNotEqual(result.returncode, 0, result.stderr)
                self.assertFalse((directory / "release.json").exists())
            first = main(["--directory", str(directory), "--publish", "--reviewer", "synthetic-test-fixture", "--confirm-human-review"])
            self.assertEqual(first, 0)
            published = json.loads((directory / "release.json").read_text(encoding="utf-8"))
            self.assertEqual(published["sha256"], digest(PACKAGE))
            self.assertEqual(published["reviewer"], "synthetic-test-fixture")
            self.assertTrue(ExamGuide(directory).public_guide(date(2026, 10, 12))["available"])
            second = main(["--directory", str(directory), "--publish", "--reviewer", "synthetic-reviewer-2", "--confirm-human-review"])
            self.assertEqual(second, 0)
            reviewed = json.loads((directory / "release.json").read_text(encoding="utf-8"))
            self.assertEqual(reviewed["sha256"], published["sha256"])
            self.assertEqual(reviewed["reviewer"], "synthetic-reviewer-2")
            changed = json.loads(json.dumps(PACKAGE))
            changed["sections"][0]["paragraphs"][0] += "请以新公告为准。"
            copy_guide(directory, changed)
            self.assertFalse(ExamGuide(directory).public_guide(date(2026, 10, 12))["available"])
            self.assertEqual(main(["--directory", str(directory), "--publish", "--reviewer", "synthetic-reviewer-2", "--confirm-human-review"]), 0)
            republished = json.loads((directory / "release.json").read_text(encoding="utf-8"))
            self.assertEqual(republished["sha256"], digest(changed))
            self.assertNotEqual(republished["sha256"], published["sha256"])
            self.assertTrue(ExamGuide(directory).public_guide(date(2026, 10, 12))["available"])
            self.assertFalse((directory / "release.json.tmp").exists())
        self.assertEqual(release_path.read_bytes() if release_path.exists() else None, release_before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
