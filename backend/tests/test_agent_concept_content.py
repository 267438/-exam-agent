"""Deterministic offline audit regressions; never connect to a DB or model.

Evidence fixtures test existence/shape only, not teaching or semantic acceptance.
All mutations below are in-memory copies of parsed documents and audit metadata.
"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.check_agent_concept_content import (
    AUDIT, AUDIT_END, AUDIT_START, DOCS, ELEMENTS, REPO, build_report,
    load_audit, load_documents, normalize_markdown,
)


class MarkdownMetricTests(unittest.TestCase):
    def test_visible_text_fixtures(self):
        # Expected lengths are literal counts, independent of the normalizer.
        fixtures = [
            ("`call_id`", "call_id", 7),
            ("### **定义**", "定义", 2),
            ("| 甲 | **乙** |\n|---|:--:|\n| `丙` | 丁 |", "甲乙丙丁", 4),
            ("甲|乙", "甲|乙", 3),
            ("1. 甲\n2) 乙\n  - 丙", "甲乙-丙", 4),
            ("- 甲\n  - 乙\n  续行", "甲乙续行", 4),
            ("    int x;", "intx;", 5),
            ("<!-- 隐藏? -->", "<!--隐藏?-->", 10),
            ("[官方](https://example.org/v1)及https://x.test", "官方及https://x.test", 17),
            ("[说明][id]\n[id]: https://x", "[说明][id][id]:https://x", 22),
            ("# 甲\r\n> 乙，\r\n\r\n---\r\n", "甲乙，", 3),
            ("😀，e\u0301！", "😀，e\u0301！", 5),
            ("~~~java\nx\n~~~", "~~~javax~~~", 11),
            ("**`x`**", "`x`", 3),
            ("普通123及a*b", "普通123及a*b", 9),
            ("```not-a-language\nx\n```\ny", "```not-a-languagex", 18),
        ]
        for source, visible, count in fixtures:
            with self.subTest(source=source):
                metric = normalize_markdown(source)
                self.assertEqual("".join(metric.body.split()), visible)
                self.assertEqual(metric.body_chars, count)

    def test_code_physical_lines_and_chars(self):
        metric = normalize_markdown("前\r\n  ```java\r\n  x\r\n\r\n  ```\r\n后")
        self.assertEqual((metric.body_chars, metric.code_lines, metric.code_chars), (2, 2, 7))
        self.assertFalse(metric.errors)
        self.assertEqual(normalize_markdown("```\n```\n").code_lines, 0)

    def test_unclosed_fence_is_error(self):
        metric = normalize_markdown("正文\n```java\nx\n")
        self.assertEqual(metric.body_chars, 2)
        self.assertEqual(metric.errors, ["unclosed triple-backtick fence"])

    def test_unsupported_syntax_remains_visible_with_warning(self):
        for source in ("<!-- 注释 -->", "[ref][id]\n[id]: https://x", "    int x;", "~~~\nx\n~~~"):
            with self.subTest(source=source):
                metric = normalize_markdown(source)
                self.assertGreater(metric.body_chars, 0)
                self.assertTrue(metric.warnings)

    def test_urls_reported_only_for_supported_links(self):
        metric = normalize_markdown("[甲](https://example.org/v1) https://x.test")
        self.assertEqual(metric.links, ["https://example.org/v1"])
        self.assertFalse(normalize_markdown("`Map<Key,Receipt>`").warnings)


class AuditGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.documents, cls.sources = load_documents()
        cls.audit = load_audit()
        cls.contract = json.loads((DOCS / "course-contract.json").read_text(encoding="utf-8"))

    def setUp(self):
        self.docs = deepcopy(self.documents)
        self.source = deepcopy(self.sources)
        self.meta = deepcopy(self.audit)
        self.rules = deepcopy(self.contract)
        # Synthetic negative-check fixtures must keep working after the real
        # audit advances. Reset only copies, and use current text for locations.
        for point in self.meta["points"]:
            point.update(state="unexpanded", coverage={}, editor_note="",
                         five_checks=[False] * 5, human_confirmation="")
        self.meta["question_basis"] = []
        for case in self.meta["retrieval_cases"]:
            case["candidate_evidence"] = []
            for location in case["required"]:
                location["quote"] = self.card(location["anchor"]).content.split("\n\n")[1]

    def report(self, **kwargs):
        return build_report(self.docs, self.source, self.meta, self.rules, **kwargs)

    def card(self, anchor="day17:knowledge:1"):
        return next(c for d in self.docs for c in d.chunks if c.anchor == anchor)

    def assert_error(self, fragment, **kwargs):
        self.assertTrue(any(fragment in e for e in self.report(**kwargs)["errors"]), fragment)

    def mark_expanded(self, day=17):
        anchor = f"day{day:02d}:knowledge:1"
        point = next(p for p in self.meta["points"] if p["anchor"] == anchor)
        quote = self.card(anchor).content.split("\n\n")[1]
        point.update(state="expanded", editor_note="Fixture: locations only, not semantic approval",
                     coverage={e: {"anchor": anchor, "quote": quote} for e in ELEMENTS})
        for d in self.docs:
            for c in d.chunks:
                if c.day != day or c.section_type != "question":
                    continue
                answer = self.rules["quiz_rules"][str(day)][c.anchor.rsplit(":", 1)[1]].get("answer")
                self.meta["question_basis"].append({"anchor": c.anchor, "options": {
                    key: {"anchor": anchor, "quote": quote,
                          "relation": "criterion" if key == "open" else "supports" if key == answer else "refutes"}
                    for key in ([o["key"] for o in c.options] or ["open"])
                }})
        for case in self.meta["retrieval_cases"]:
            if any(loc["anchor"] == anchor for loc in case["required"]):
                case["candidate_evidence"] = [{"anchor": anchor, "quote": quote}]
        return point

    def test_current_course_hard_checks_without_teaching_acceptance(self):
        report = build_report(self.documents, self.sources, self.audit, self.contract)
        self.assertEqual(report["errors"], [])
        self.assertEqual((report["summary"]["days"], report["summary"]["cards"],
                          report["summary"]["knowledge"], report["summary"]["questions"]), (25, 226, 75, 75))
        self.assertEqual((report["summary"]["choice_questions"], report["summary"]["open_questions"]), (72, 3))
        self.assertGreaterEqual(report["summary"]["retrieval_cases"], 50)
        self.assertEqual(len(report["points"]), 75)
        # Do not freeze current short lengths/states: this test runs during expansion.

    def test_identity_title_order_and_heading_drift_fail(self):
        self.card().title += "changed"
        self.assert_error("identity/order/title")
        self.docs = deepcopy(self.documents)
        self.docs[1].chunks.reverse()
        self.assert_error("identity/order/title")
        self.docs = deepcopy(self.documents)
        name = next(name for name in self.source if "day17" in name)
        self.source[name] += "\n#### Unexpected subsection\n"
        self.assert_error("document headings")

    def test_missing_day_and_point_fail(self):
        self.docs = [d for d in self.docs if d.day != 25]
        self.assert_error("every Day 1-25")
        self.assert_error("expected 226")
        self.assert_error("Day 25 knowledge numbering/count")

    def test_same_count_anchor_replacement_fails(self):
        self.card().anchor = "day17:knowledge:4"
        self.assert_error("Day 17 knowledge numbering/count")
        self.assert_error("identity/order/title")

    def test_raw_4000_4001_and_instance_limit(self):
        c = self.card()
        c.content += "x" * (4000 - len(c.content))
        self.assertFalse(any("raw_chars" in e for e in self.report()["errors"]))
        c.content += "x"
        self.assert_error("raw_chars=4001 exceeds 4000")
        self.assert_error("raw_chars=4001 exceeds 4000", max_chunk_chars=9000)
        self.assert_error("raw_chars=4001 exceeds 2500", max_chunk_chars=2500)
        with self.assertRaises(ValueError):
            self.report(max_chunk_chars=0)

    def test_code_still_counts_against_raw_limit(self):
        c = self.card()
        c.content += "\n```java\n" + "x" * 4000 + "\n```\n"
        report = self.report()
        self.assertTrue(any("raw_chars" in e for e in report["errors"]))
        row = next(r for r in report["points"] if r["anchor"] == c.anchor)
        self.assertEqual(row["code_lines"], 1)
        self.assertEqual(row["code_chars"], 4001)
        self.assertLess(row["body_chars"], 4000)

    def test_question_shape_and_contract_drift_fail(self):
        self.card("day17:question:1").options.pop()
        self.assert_error("question types/option keys")
        self.rules["quiz_rules"]["17"]["1"]["answer"] = "Z"
        self.assert_error("answer is not an option")
        self.rules["quiz_rules"]["1"]["3"]["answer"] = "A"
        self.assert_error("free question unexpectedly")
        self.rules["quiz_rules"]["17"]["1"] = None
        with self.assertRaisesRegex(ValueError, "rule must be an object"):
            self.report()

    def test_point_inventory_and_invalid_metadata_fail(self):
        self.meta["points"].pop()
        self.assert_error("exactly the 75 knowledge")
        self.meta = deepcopy(self.audit)
        self.meta["points"][0]["kind"] = "unknown"
        self.assert_error("invalid kind/state")
        self.meta["points"][0]["coverage"] = []
        with self.assertRaisesRegex(ValueError, "point metadata"):
            self.report()

    def test_unclosed_document_fence_fail(self):
        self.source[next(iter(self.source))] += "\n```java\n"
        self.assert_error("unclosed triple-backtick")

    def test_expanded_requires_six_functions_and_note(self):
        p = self.mark_expanded()
        self.assertEqual(self.report()["errors"], [])
        del p["coverage"]["transfer"]
        p["editor_note"] = ""
        self.assert_error("six-element coverage")
        self.assert_error("editorial review note")

    def test_evidence_must_be_same_day_real_quote(self):
        p = self.mark_expanded()
        p["coverage"]["example"] = {"anchor": "day18:knowledge:1", "quote": "x"}
        self.assert_error("same-day knowledge or exercise")
        p["coverage"]["example"] = {"anchor": p["anchor"], "quote": "nonexistent quote"}
        self.assert_error("quote is empty or no longer matches")
        p["coverage"]["example"] = {"anchor": "day17:question:1", "quote": "x"}
        self.assert_error("same-day knowledge or exercise")

    def test_all_options_need_support_or_refutation(self):
        self.mark_expanded()
        entry = self.meta["question_basis"][0]
        del entry["options"]["D"]
        self.assert_error("every option/free criterion")
        entry["options"]["A"]["relation"] = "keyword"
        self.assert_error("support/refutation/criterion relation")
        entry["options"]["A"] = None
        self.assert_error("location must be an object")

    def test_open_questions_need_criterion(self):
        self.mark_expanded(day=1)
        entry = next(b for b in self.meta["question_basis"] if b["anchor"] == "day01:question:3")
        self.assertEqual(self.report()["errors"], [])
        entry["options"]["open"]["relation"] = "supports"
        self.assert_error("support/refutation/criterion relation")

    def test_accepted_and_final_are_separate_from_baseline(self):
        p = self.mark_expanded()
        p["state"] = "accepted"
        self.assert_error("accepted state lacks")
        p.update(five_checks=[1] * 5, human_confirmation="fixture")
        self.assert_error("accepted state lacks")
        p["five_checks"] = [True] * 5
        self.assertEqual(self.report()["errors"], [])
        self.assert_error("final handoff requires", final=True)

    def test_retrieval_frozen_set_and_future_limit(self):
        self.meta["retrieval_cases"].pop(0)
        self.assert_error("Day 1: retrieval mechanism/transfer pair")
        self.meta["retrieval_cases"] = deepcopy(self.audit["retrieval_cases"])
        self.meta["retrieval_cases"][0]["forbidden_days"] = []
        self.assert_error("query/teaching limit")
        self.meta["retrieval_cases"][1]["id"] = self.meta["retrieval_cases"][0]["id"]
        self.assert_error("uniquely identified")

    def test_expansion_updates_locations_without_rewriting_gold(self):
        self.mark_expanded()
        case = next(c for c in self.meta["retrieval_cases"] if c["id"] == "D17-mechanism")
        case["required"][0]["quote"] = "old wording kept only in the baseline archive"
        self.assertEqual(self.report()["errors"], [])
        case["candidate_evidence"] = []
        self.assert_error("updated evidence required")

    def test_frozen_json_block_validation(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "audit.md"
            for text in ("missing", AUDIT_START + "\n```json\n{}\n```\n" + AUDIT_END,
                         AUDIT_START + AUDIT_START + AUDIT_END):
                path.write_text(text, encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_audit(path)

    def test_cli_day17_json_is_read_only_and_imports_are_pure(self):
        paths = list(DOCS.glob("*.md")) + [DOCS / "course-contract.json", AUDIT]
        before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
        result = subprocess.run([sys.executable, "-m", "scripts.check_agent_concept_content",
                                 "--day", "17", "--json"], cwd=REPO / "backend",
                                text=True, capture_output=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        report = json.loads(result.stdout)
        self.assertEqual(len(report["points"]), 3)
        self.assertEqual(report["summary"]["knowledge"], 75)
        self.assertEqual(before, {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})
        probe = subprocess.run([sys.executable, "-c",
            "import sys; import scripts.check_agent_concept_content; "
            "assert not any(m.startswith(('sqlalchemy', 'openai', 'app.core', 'app.repositories')) for m in sys.modules)"],
            cwd=REPO / "backend", capture_output=True, text=True, check=False)
        self.assertEqual(probe.returncode, 0, probe.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=1)
