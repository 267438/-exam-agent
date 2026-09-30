"""Offline Agent-course audit. Read-only: no database, config or LLM imports.

Editorial-body counting follows the page's supported Markdown subset, in order:
1. Remove closed triple-backtick blocks; count their physical lines/chars separately.
2. Remove real table dividers/pipes; keep cells, joined with spaces.
3. Remove heading/list/quote prefixes and standalone horizontal rules, keep text.
4. Strip supported inline-code/bold markers, keep their contents.
5. Keep inline-link labels, exclude their URLs; ordinary URLs remain text.
6. Count non-whitespace Unicode code points, without Unicode normalization.

HTML, reference links, indented code and tilde fences remain visible text, with
compatibility warnings. Raw characters are always len(original chunk.content).
Body targets are warnings; raw limits/identities/evidence locations are hard gates.
The audit's frozen JSON block is manually maintained, never rewritten by this CLI.
"""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.ai_learning_parser import Chunk, heading_offsets, parse_markdown

REPO = Path(__file__).resolve().parents[2]
DOCS = REPO / "docs/ai-learning"
AUDIT = REPO / "docs/reviews/2026-09-30-agent-concept-audit.md"
AUDIT_START = "<!-- agent-concept-audit:data:start -->"
AUDIT_END = "<!-- agent-concept-audit:data:end -->"
TARGETS = {"simple": (800, 1200), "core": (1200, 2000), "complex": (1800, 2600)}
ELEMENTS = ("problem", "definition", "mechanism", "example", "mistake", "transfer")
STATES = ("unexpanded", "expanded", "accepted")
INLINE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)\s]+\))")
TABLE_DIVIDER = re.compile(r"^\|[\s:|\-]+\|$")
FENCE = re.compile(r"^```([A-Za-z0-9_]*)\s*$")
HEADING = re.compile(r"^#{1,6}\s+(.*)$")
LIST = re.compile(r"^(?:[-*+]\s+|\d+[.)]\s+)")
HR = re.compile(r"^(?:-{3,}|\*{3,})$")


@dataclass
class TextStats:
    body: str
    body_chars: int
    code_lines: int
    code_chars: int
    links: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _inline(text: str, links: list[str]) -> str:
    def replace(match: re.Match) -> str:
        token = match.group(0)
        if token.startswith("**"):
            return token[2:-2]
        if token.startswith("`"):
            return token[1:-1]
        label, url = re.fullmatch(r"\[([^\]]+)\]\(([^)\s]+)\)", token).groups()
        links.append(url)
        return label
    return INLINE.sub(replace, text)


def _starts_block(line: str, next_line: str = "") -> bool:
    return bool(HEADING.match(line) or line.startswith("```") or line.startswith(">")
                or LIST.match(line) or HR.match(line) or line.startswith("|")
                or (next_line and TABLE_DIVIDER.match(next_line)))


def normalize_markdown(text: str) -> TextStats:
    """Deterministic editing metric; preserve unsupported syntax as the page does."""
    lines = text.splitlines(keepends=True)
    parts, links, warnings, errors = [], [], [], []
    code_lines = code_chars = 0
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if not line:
            i += 1
            continue
        if FENCE.fullmatch(line):
            i += 1
            while i < len(lines) and lines[i].strip() != "```":
                code_lines += 1
                code_chars += len(lines[i])
                i += 1
            if i == len(lines):
                errors.append("unclosed triple-backtick fence")
            else:
                i += 1
            continue
        if HR.fullmatch(line):
            i += 1
            continue
        heading = HEADING.match(line)
        if heading:
            parts.append(heading.group(1))
            i += 1
            continue
        if (line.startswith("|") and i + 1 < len(lines)
                and TABLE_DIVIDER.fullmatch(lines[i + 1].strip())):
            parts.append(" ".join(cell.strip() for cell in line.strip("|").split("|")))
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                parts.append(" ".join(cell.strip() for cell in lines[i].strip().strip("|").split("|")))
                i += 1
            continue
        if line.startswith(">"):
            while i < len(lines) and lines[i].strip().startswith(">"):
                parts.append(re.sub(r"^>\s?", "", lines[i].strip()))
                i += 1
            continue
        if LIST.match(line):
            # The renderer collects indented continuation into the previous item.
            marker = re.compile(r"^[-*+]\s+" if re.match(r"^[-*+]\s+", line) else r"^\d+[.)]\s+")
            items: list[str] = []
            while i < len(lines):
                current = lines[i].strip()
                if not current:
                    break
                if marker.match(current):
                    items.append(marker.sub("", current))
                elif (re.match(r"^\s{2,}\S", lines[i]) and items
                      and not re.match(r"^(?:```|#{1,6}\s)", current)):
                    items[-1] += " " + current
                else:
                    break
                i += 1
            parts.extend(items)
            continue
        paragraph = []
        while i < len(lines):
            current = lines[i].strip()
            if not current:
                break
            next_line = lines[i + 1].strip() if i + 1 < len(lines) else ""
            if paragraph and _starts_block(current, next_line):
                break
            paragraph.append(current)
            if re.match(r"^\s{4,}\S", lines[i]):
                warnings.append("indented text is visible, not a supported code block")
            i += 1
        parts.append("\n".join(paragraph))
    visible = "\n".join(parts)
    # Inline code and link targets are supported syntax, not unsupported HTML.
    warning_text = INLINE.sub(lambda m: "" if m.group(0).startswith(("`", "[")) else m.group(0), visible)
    for pattern, message in (
        (r"<!--|<[/A-Za-z]", "HTML is rendered as text"),
        (r"\[[^\]]+\]:|\[[^\]]+\]\[[^\]]*\]", "reference links are rendered as text"),
        (r"(?m)^\s*~~~", "tilde fences are rendered as text"),
    ):
        if re.search(pattern, warning_text):
            warnings.append(message)
    body = _inline(visible, links)
    return TextStats(body, sum(not c.isspace() for c in body), code_lines, code_chars,
                     links, sorted(set(warnings)), errors)


def concept_old_chars(content: str) -> int:
    match = re.search(r"^#### 概念解释\s*\n(.*?)(?=^#### |\Z)", content, re.M | re.S)
    return len(re.sub(r"\s+", "", match.group(1))) if match else 0


def load_documents(docs_dir: Path = DOCS) -> tuple[list, dict[str, str]]:
    sources = {p.name: p.read_text(encoding="utf-8") for p in sorted(docs_dir.glob("*.md"))}
    return [parse_markdown(text, name) for name, text in sources.items()], sources


def identity(chunk: Chunk) -> list:
    return [chunk.source_file, chunk.day, chunk.section_type, chunk.anchor, chunk.seq, chunk.title]


def load_audit(path: Path = AUDIT) -> dict:
    text = path.read_text(encoding="utf-8")
    if text.count(AUDIT_START) != 1 or text.count(AUDIT_END) != 1:
        raise ValueError("audit must contain exactly one frozen JSON data block")
    block = text.split(AUDIT_START, 1)[1].split(AUDIT_END, 1)[0].strip()
    match = re.fullmatch(r"```json\s*\n(.*?)\n```", block, re.S)
    if not match:
        raise ValueError("audit JSON fence missing")
    data = json.loads(match.group(1))
    validate_audit(data)
    return data


def validate_audit(data: dict) -> None:
    """Reject malformed hand-edited metadata before using it as evidence."""
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise ValueError("unsupported audit schema")
    for name in ("identities", "points", "questions", "retrieval_cases"):
        if not isinstance(data.get(name), list):
            raise ValueError(f"audit {name} must be a list")
    if not isinstance(data.get("headings"), dict):
        raise ValueError("audit headings must be an object")
    for point in data["points"]:
        if (not isinstance(point, dict) or not isinstance(point.get("anchor"), str)
                or not isinstance(point.get("kind"), str) or not isinstance(point.get("state"), str)
                or not isinstance(point.get("coverage", {}), dict)
                or not isinstance(point.get("editor_note", ""), str)
                or not isinstance(point.get("human_confirmation", ""), str)):
            raise ValueError("invalid point metadata")
    basis = data.get("question_basis", [])
    if not isinstance(basis, list) or any(
        not isinstance(b, dict) or not isinstance(b.get("anchor"), str)
        or not isinstance(b.get("options"), dict) for b in basis
    ):
        raise ValueError("invalid question evidence metadata")
    for case in data["retrieval_cases"]:
        if (not isinstance(case, dict) or not isinstance(case.get("id"), str)
                or type(case.get("day")) is not int or not 1 <= case["day"] <= 25
                or not isinstance(case.get("kind"), str) or not isinstance(case.get("query"), str)
                or not isinstance(case.get("required"), list)
                or any(not isinstance(loc, dict) or not isinstance(loc.get("anchor"), str)
                       or not isinstance(loc.get("quote"), str) or not loc["quote"].strip()
                       for loc in case["required"])
                or not isinstance(case.get("candidate_evidence", []), list)):
            raise ValueError("invalid retrieval case metadata")


def _location_error(location: dict, by_anchor: dict[str, Chunk], day: int) -> str | None:
    if not isinstance(location, dict):
        return "location must be an object"
    anchor, quote = location.get("anchor"), location.get("quote")
    card = by_anchor.get(anchor) if isinstance(anchor, str) else None
    if card is None or card.day != day or card.section_type not in ("knowledge", "exercise"):
        return "location must refer to same-day knowledge or exercise"
    if not isinstance(quote, str) or not quote.strip() or quote not in card.content:
        return "evidence quote is empty or no longer matches"
    return None


def build_report(documents: list, sources: dict[str, str], audit: dict,
                 contract: dict, *, max_chunk_chars: int = 4000, final: bool = False) -> dict:
    validate_audit(audit)
    if not isinstance(contract, dict) or not isinstance(contract.get("quiz_rules"), dict):
        raise ValueError("contract quiz_rules must be an object")
    if max_chunk_chars <= 0:
        raise ValueError("max_chunk_chars must be positive")
    limit = min(4000, max_chunk_chars)
    chunks = [c for d in documents for c in d.chunks]
    knowledge = [c for c in chunks if c.section_type == "knowledge"]
    questions = [c for c in chunks if c.section_type == "question"]
    errors, warnings = [], []
    if Counter(d.day for d in documents if d.day) != Counter(range(1, 26)):
        errors.append("expected one document for every Day 1-25")
    if len(chunks) != 226:
        errors.append(f"expected 226 cards, got {len(chunks)}")
    identities = [identity(c) for c in chunks]
    if identities != audit["identities"]:
        errors.append("frozen card identity/order/title differs")
    if len({c.anchor for c in chunks}) != len(chunks):
        errors.append("duplicate card anchors")
    headings = {name: [[level, title] for _, level, title in heading_offsets(text.splitlines())]
                for name, text in sources.items()}
    if headings != audit["headings"]:
        errors.append("frozen document headings differ")
    for day in range(1, 26):
        for kind in ("knowledge", "question"):
            actual = sorted(c.anchor for c in chunks if c.day == day and c.section_type == kind)
            expected = [f"day{day:02d}:{kind}:{i}" for i in range(1, 4)]
            if actual != expected:
                errors.append(f"Day {day} {kind} numbering/count differs")
    for name, source in sources.items():
        errors.extend(f"{name}: {e}" for e in normalize_markdown(source).errors)
    shape = [[c.day, c.anchor, [o["key"] for o in c.options]] for c in questions]
    if shape != audit["questions"]:
        errors.append("frozen question types/option keys differ")
    rules = contract.get("quiz_rules", {})
    if set(rules) != {str(day) for day in range(1, 26)}:
        errors.append("contract quiz days differ")
    for c in questions:
        number = c.anchor.rsplit(":", 1)[1]
        day_rules = rules.get(str(c.day), {})
        if not isinstance(day_rules, dict):
            raise ValueError(f"Day {c.day} contract rules must be an object")
        if set(day_rules) != {"1", "2", "3"}:
            errors.append(f"Day {c.day} contract question numbers differ")
        rule = day_rules.get(number, {})
        if not isinstance(rule, dict):
            raise ValueError(f"{c.anchor} contract rule must be an object")
        if not isinstance(rule.get("explanation"), str) or not rule["explanation"].strip():
            errors.append(f"{c.anchor}: contract explanation missing")
        keys = [o["key"] for o in c.options]
        if keys and rule.get("answer") not in keys:
            errors.append(f"{c.anchor}: maintained answer is not an option")
        if not keys and "answer" in rule:
            errors.append(f"{c.anchor}: free question unexpectedly has a choice answer")
    point_map = {p["anchor"]: p for p in audit["points"]}
    if len(point_map) != 75 or len(audit["points"]) != 75 or set(point_map) != {c.anchor for c in knowledge}:
        errors.append("audit must contain exactly the 75 knowledge points")
    by_anchor = {c.anchor: c for c in chunks}
    rows, expanded_days = [], set()
    for c in knowledge:
        point = point_map.get(c.anchor, {})
        kind, state = point.get("kind"), point.get("state")
        if kind not in TARGETS or state not in STATES:
            errors.append(f"{c.anchor}: invalid kind/state")
        metric = normalize_markdown(c.content)
        if len(c.content) > limit:
            errors.append(f"{c.anchor}: raw_chars={len(c.content)} exceeds {limit}")
        if kind in TARGETS and not TARGETS[kind][0] <= metric.body_chars <= TARGETS[kind][1]:
            warnings.append(f"{c.anchor}: body_chars={metric.body_chars} outside editorial {TARGETS[kind]}")
        warnings.extend(f"{c.anchor}: {w}" for w in metric.warnings)
        if state in ("expanded", "accepted"):
            expanded_days.add(c.day)
            coverage = point.get("coverage", {})
            if set(coverage) != set(ELEMENTS):
                errors.append(f"{c.anchor}: six-element coverage missing")
            for element, location in coverage.items():
                if reason := _location_error(location, by_anchor, c.day):
                    errors.append(f"{c.anchor}/{element}: {reason}")
            if not point.get("editor_note", "").strip():
                errors.append(f"{c.anchor}: editorial review note missing")
        if state == "accepted":
            checks = point.get("five_checks")
            if (not isinstance(checks, list) or len(checks) != 5
                    or not all(value is True for value in checks)
                    or not point.get("human_confirmation", "").strip()):
                errors.append(f"{c.anchor}: accepted state lacks five checks/human confirmation")
        if final and state != "accepted":
            errors.append(f"{c.anchor}: final handoff requires accepted state")
        rows.append({"day": c.day, "anchor": c.anchor, "title": c.title, "kind": kind,
                     "state": state, "body_chars": metric.body_chars, "raw_chars": len(c.content),
                     "code_lines": metric.code_lines, "code_chars": metric.code_chars,
                     "concept_old_chars": concept_old_chars(c.content), "links": metric.links,
                     "compatibility_warnings": metric.warnings})
    basis = audit.get("question_basis", [])
    basis_map = {b["anchor"]: b for b in basis}
    if len(basis_map) != len(basis):
        errors.append("duplicate question evidence entries")
    if set(basis_map) - {c.anchor for c in questions}:
        errors.append("question evidence refers to unknown question")
    for c in questions:
        if c.day not in expanded_days:
            continue
        entry = basis_map.get(c.anchor, {})
        expected = [o["key"] for o in c.options] or ["open"]
        locations = entry.get("options", {})
        if set(locations) != set(expected):
            errors.append(f"{c.anchor}: evidence needed for every option/free criterion")
        for key, location in locations.items():
            if reason := _location_error(location, by_anchor, c.day):
                errors.append(f"{c.anchor}/{key}: {reason}")
            expected_relations = ("supports", "refutes") if c.options else ("criterion",)
            if not isinstance(location, dict) or location.get("relation") not in expected_relations:
                errors.append(f"{c.anchor}/{key}: missing support/refutation/criterion relation")
    cases = audit["retrieval_cases"]
    if len(cases) < 50 or len({case["id"] for case in cases}) != len(cases):
        errors.append("need at least 50 uniquely identified frozen retrieval cases")
    for day in range(1, 26):
        if not {"mechanism", "transfer"} <= {c["kind"] for c in cases if c["day"] == day}:
            errors.append(f"Day {day}: retrieval mechanism/transfer pair missing")
    for case in cases:
        if (not case["query"].strip() or case.get("max_day") != case["day"]
                or case.get("forbidden_days") != list(range(case["day"] + 1, 26))):
            errors.append(f"{case['id']}: query/teaching limit missing")
        # Frozen old quotes record the baseline, not a requirement to retain its
        # exact wording. Expanded anchors need fresh locations for the same gold
        # evidence; the query and gold facts must not be tuned to retrieval results.
        candidates = case.get("candidate_evidence", [])
        for candidate in candidates:
            if reason := _location_error(candidate, by_anchor, case["day"]):
                errors.append(f"{case['id']}/candidate: {reason}")
        for location in case["required"]:
            anchor = location["anchor"]
            card = by_anchor.get(anchor)
            if card is None or card.day != case["day"] or card.section_type not in ("knowledge", "exercise"):
                errors.append(f"{case['id']}: frozen gold anchor invalid")
            elif point_map.get(anchor, {}).get("state") in ("expanded", "accepted"):
                if not any(isinstance(loc, dict) and loc.get("anchor") == anchor for loc in candidates):
                    errors.append(f"{case['id']}: updated evidence required for {anchor}")
            elif reason := _location_error(location, by_anchor, case["day"]):
                errors.append(f"{case['id']}: {reason}")
        if not case.get("required"):
            errors.append(f"{case['id']}: required evidence missing")
    bodies, raws = [r["body_chars"] for r in rows], [r["raw_chars"] for r in rows]
    return {"summary": {"days": len({d.day for d in documents if d.day}), "cards": len(chunks),
                        "knowledge": len(knowledge), "questions": len(questions),
                        "choice_questions": sum(bool(c.options) for c in questions),
                        "open_questions": sum(not c.options for c in questions), "raw_limit": limit,
                        "body_min": min(bodies, default=0), "body_median": median(bodies) if bodies else 0,
                        "body_max": max(bodies, default=0), "raw_min": min(raws, default=0),
                        "raw_median": median(raws) if raws else 0, "raw_max": max(raws, default=0),
                        "over_raw_limit": sum(n > limit for n in raws),
                        "below_editorial_target": sum(r["body_chars"] < TARGETS.get(r["kind"], (0, 0))[0] for r in rows),
                        "compatibility_warnings": sum(len(r["compatibility_warnings"]) for r in rows),
                        "old_concept_median": median([r["concept_old_chars"] for r in rows]) if rows else 0,
                        "old_concept_below_200": sum(r["concept_old_chars"] < 200 for r in rows),
                        "code_lines": sum(r["code_lines"] for r in rows),
                        "states": dict(Counter(r["state"] for r in rows)),
                        "kinds": dict(Counter(r["kind"] for r in rows)), "retrieval_cases": len(cases)},
            "points": rows, "errors": sorted(set(errors)), "warnings": sorted(set(warnings))}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only Agent content baseline/hard checks")
    parser.add_argument("--day", type=int, choices=range(1, 26), help="report one day; all-course hard checks still run")
    parser.add_argument("--json", action="store_true", help="emit structured metrics instead of the table")
    parser.add_argument("--max-chunk-chars", type=int, default=4000, help="stricter instance limit; cannot raise default 4000")
    parser.add_argument("--final", action="store_true", help="require all 75 points to be accepted")
    args = parser.parse_args(argv)
    try:
        documents, sources = load_documents()
        report = build_report(documents, sources, load_audit(),
                              json.loads((DOCS / "course-contract.json").read_text(encoding="utf-8")),
                              max_chunk_chars=args.max_chunk_chars, final=args.final)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    selected = [r for r in report["points"] if args.day is None or r["day"] == args.day]
    if args.json:
        report["points"] = selected
        print(json.dumps(report, ensure_ascii=True, indent=2))
    else:
        print("METRICS " + json.dumps(report["summary"], ensure_ascii=True, sort_keys=True))
        print("anchor | body(nonspace) | raw(len(content)) | code lines | old concept | kind | state")
        for r in selected:
            print(f"{r['anchor']} | {r['body_chars']} | {r['raw_chars']} | {r['code_lines']} | "
                  f"{r['concept_old_chars']} | {r['kind']} | {r['state']}")
        print(f"hard_errors={len(report['errors'])} editorial_warnings={len(report['warnings'])}; "
              "baseline success is not teaching acceptance")
        for error in report["errors"]:
            print("ERROR: " + error)
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
