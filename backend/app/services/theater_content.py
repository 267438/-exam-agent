"""实战剧场只读内容包：校验、哈希与对客户端的投影。

不读数据库，不读讲义正文，不调用模型。未解锁的证据、未选中的后果、
参考路径和结局文案不会出现在调查投影里。
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from pathlib import Path

from app.services.public_course_catalog import CatalogError, get_course

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[3] / "docs" / "theater"
SLUG_RE = re.compile(r"^[a-z][a-z0-9-]{0,79}$")
ID_RE = re.compile(r"^[a-z][a-z0-9-]{0,39}$")
EVIDENCE_RE = re.compile(r"^E[0-9]{2}$")
BANNED = ("E23-v1", "DEMO-A-001", "ai-learning-day")
TOP_KEYS = {
    "slug", "version", "title", "kicker", "summary", "role", "minutes",
    "colleague", "story_time", "timer_note", "task", "disclaimer", "prerequisite",
    "scenes", "evidence", "endings", "reference", "regression", "regression_evidence",
}
SCENE_KEYS = {
    "id", "name", "title", "message", "question", "hint", "reason_label",
    "reason_placeholder", "choices",
}
CHOICE_KEYS = {"id", "label", "detail", "consequence"}
EVIDENCE_KEYS = {"id", "name", "text", "code", "foot", "reveal"}
REVEAL_KEYS = {"scene_id", "when"}
PREREQ_KEYS = {"course_slug", "min_passed_day", "label"}
COVERED_KEYS = {"when", "headline", "summary", "next_step"}
DEFAULT_KEYS = {"headline", "summary", "next_step"}
REFERENCE_KEYS = {"scene_id", "choice_id", "note"}
REGRESSION_KEYS = {"id", "input", "expect"}
RELEASE_KEYS = {"slug", "version", "sha256", "reviewer", "human_reviewed", "reviewed_at", "force_stop"}


class TheaterContentError(Exception):
    """内容包不可用。消息不含路径。"""


def digest(value) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def _text(value, label: str, limit: int) -> str:
    if not isinstance(value, str) or value != value.strip() or not value or len(value) > limit:
        raise ValueError(f"{label}无效")
    return value


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def validate_case(case: dict) -> dict:
    """校验一则已校核案例。失败时抛 ValueError，不改入参。"""
    if not isinstance(case, dict) or set(case) != TOP_KEYS:
        raise ValueError("案例顶层字段不完整")
    slug = _text(case["slug"], "标识", 80)
    if not SLUG_RE.fullmatch(slug):
        raise ValueError("案例标识不合法")
    if case["version"] != "1":
        raise ValueError("案例版本不符合契约")
    for key, limit in (
        ("title", 80), ("kicker", 40), ("summary", 200), ("role", 40),
        ("colleague", 20), ("story_time", 40), ("task", 120), ("disclaimer", 200),
    ):
        _text(case[key], key, limit)
    if "不自动扣分" not in case["timer_note"] or "不是倒计时" not in case["timer_note"]:
        raise ValueError("故事时间必须说明不是倒计时")
    if "本案模拟" not in case["disclaimer"] or "不表示执行过" not in case["disclaimer"]:
        raise ValueError("免责声明缺少模拟说明")
    if type(case["minutes"]) is not int or not 8 <= case["minutes"] <= 12:
        raise ValueError("预计用时需在 8 到 12 分钟")
    prerequisite = case["prerequisite"]
    if not isinstance(prerequisite, dict) or set(prerequisite) != PREREQ_KEYS:
        raise ValueError("前置字段不完整")
    course_slug = prerequisite["course_slug"]
    if not isinstance(course_slug, str) or not SLUG_RE.fullmatch(course_slug):
        raise ValueError("前置课程标识不合法")
    try:
        spec = get_course(course_slug)
    except CatalogError:
        raise ValueError("前置课程不在已发布目录中") from None
    if spec.slug != course_slug:
        raise ValueError("前置课程不在已发布目录中")
    day = prerequisite["min_passed_day"]
    if type(day) is not int or not 1 <= day <= spec.unlock_ceiling():
        raise ValueError("前置天数超出课程范围")
    _text(prerequisite["label"], "前置说明", 40)

    scenes = case["scenes"]
    if not isinstance(scenes, list) or len(scenes) != 3:
        raise ValueError("案例必须是三幕")
    scene_ids, choice_index = [], {}
    for scene in scenes:
        if not isinstance(scene, dict) or set(scene) != SCENE_KEYS:
            raise ValueError("幕字段不完整")
        if not ID_RE.fullmatch(scene["id"]) or scene["id"] in scene_ids:
            raise ValueError("幕标识重复或不合法")
        scene_ids.append(scene["id"])
        for key, limit in (
            ("name", 20), ("title", 40), ("message", 300), ("question", 80),
            ("hint", 120), ("reason_label", 40), ("reason_placeholder", 80),
        ):
            _text(scene[key], key, limit)
        choices = scene["choices"]
        if not isinstance(choices, list) or len(choices) < 2:
            raise ValueError("每一幕至少要有两条路径")
        labels, consequences = set(), set()
        for choice in choices:
            if not isinstance(choice, dict) or set(choice) != CHOICE_KEYS:
                raise ValueError("选项字段不完整")
            if not ID_RE.fullmatch(choice["id"]) or choice["id"] in choice_index:
                raise ValueError("选项标识重复或不合法")
            _text(choice["label"], "选项", 40)
            _text(choice["detail"], "选项说明", 80)
            _text(choice["consequence"], "后果", 240)
            if choice["label"] in labels or choice["consequence"] in consequences:
                raise ValueError("同一幕的选项或后果重复")
            labels.add(choice["label"])
            consequences.add(choice["consequence"])
            choice_index[choice["id"]] = scene["id"]

    evidence = case["evidence"]
    if not isinstance(evidence, list) or not evidence:
        raise ValueError("案例缺少证据")
    evidence_ids = []
    opening = False
    for item in evidence:
        if not isinstance(item, dict) or set(item) != EVIDENCE_KEYS:
            raise ValueError("证据字段不完整")
        if not EVIDENCE_RE.fullmatch(item["id"]) or item["id"] in evidence_ids:
            raise ValueError("证据编号重复或不合法")
        evidence_ids.append(item["id"])
        for key, limit in (("name", 40), ("text", 400), ("code", 400), ("foot", 80)):
            _text(item[key], key, limit)
        reveal = item["reveal"]
        if not isinstance(reveal, dict) or set(reveal) != REVEAL_KEYS:
            raise ValueError("证据展示时机不完整")
        if reveal["scene_id"] not in scene_ids or reveal["when"] not in ("enter", "decided"):
            raise ValueError("证据指向了不存在的幕或时机")
        if reveal["scene_id"] == scene_ids[0] and reveal["when"] == "enter":
            opening = True
    if not opening:
        raise ValueError("第一幕开始时至少要有一份证据")

    endings = case["endings"]
    if not isinstance(endings, dict) or set(endings) != {"boundaries_covered", "needs_regression"}:
        raise ValueError("结局规则不完整")
    covered, default = endings["boundaries_covered"], endings["needs_regression"]
    if not isinstance(covered, dict) or set(covered) != COVERED_KEYS:
        raise ValueError("覆盖结局字段不完整")
    if not isinstance(default, dict) or set(default) != DEFAULT_KEYS:
        raise ValueError("默认结局字段不完整")
    when = covered["when"]
    if not isinstance(when, dict) or not when or set(when) - set(scene_ids):
        raise ValueError("覆盖结局引用了不存在的幕")
    for scene_id, choice_id in when.items():
        if choice_index.get(choice_id) != scene_id:
            raise ValueError("覆盖结局引用了不存在的选项")
    for ending in (covered, default):
        _text(ending["headline"], "结局标题", 40)
        _text(ending["summary"], "结局摘要", 20)
        _text(ending["next_step"], "下一步", 80)
    if covered["summary"] == default["summary"] or covered["headline"] == default["headline"]:
        raise ValueError("两种结局必须可以区分")
    alternatives = [
        choice["id"]
        for scene in scenes
        for choice in scene["choices"]
        if scene["id"] in when and choice["id"] != when[scene["id"]]
    ]
    if not alternatives:
        raise ValueError("默认结局没有可到达的路径")

    reference = case["reference"]
    if not isinstance(reference, list) or [item.get("scene_id") if isinstance(item, dict) else None for item in reference] != scene_ids:
        raise ValueError("参考路径必须按幕覆盖且只出现一次")
    for item in reference:
        if set(item) != REFERENCE_KEYS or choice_index.get(item["choice_id"]) != item["scene_id"]:
            raise ValueError("参考路径引用了不存在的选项")
        _text(item["note"], "参考说明", 80)
        if item["scene_id"] in when and item["choice_id"] != when[item["scene_id"]]:
            raise ValueError("参考路径与覆盖结局不一致")

    regression = case["regression"]
    if not isinstance(regression, list) or len(regression) != 3:
        raise ValueError("回归样例必须是三条")
    seen = set()
    target = next(item for item in evidence if item["id"] == case["regression_evidence"]) if case["regression_evidence"] in evidence_ids else None
    if target is None:
        raise ValueError("回归样例没有对应证据")
    blob = target["text"] + "\n" + target["code"]
    for item in regression:
        if not isinstance(item, dict) or set(item) != REGRESSION_KEYS or not ID_RE.fullmatch(item["id"]) or item["id"] in seen:
            raise ValueError("回归样例字段不完整")
        seen.add(item["id"])
        _text(item["input"], "回归输入", 80)
        _text(item["expect"], "回归预期", 40)
        if item["expect"] not in blob:
            raise ValueError("回归预期没有写进对应证据")
    joined = "\n".join(_strings(case))
    if any(marker in joined for marker in BANNED):
        raise ValueError("案例包含课程正文标记")
    return case


def validate_release(release: dict, case: dict) -> dict:
    if not isinstance(release, dict) or set(release) != RELEASE_KEYS:
        raise ValueError("发布清单字段不完整")
    if release["slug"] != case["slug"] or release["version"] != case["version"]:
        raise ValueError("发布清单与案例不一致")
    if release["sha256"] != digest(case):
        raise ValueError("发布清单哈希不一致")
    if release["human_reviewed"] is not True or not _text(release["reviewer"], "审校人", 80):
        raise ValueError("案例尚未人工审校")
    _text(release["reviewed_at"], "审校日期", 20)
    if release["force_stop"] not in (True, False):
        raise ValueError("停用标记无效")
    return release


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise TheaterContentError("案例文件无法读取") from None


class TheaterCatalog:
    """从版本化目录读取已发布案例。目录可替换，便于测试坏哈希。"""

    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root else ROOT

    def published(self) -> list[tuple[dict, dict]]:
        found = []
        if not self.root.is_dir():
            return found
        for folder in sorted(path for path in self.root.iterdir() if path.is_dir()):
            try:
                case, release = self._load_folder(folder)
            except (TheaterContentError, ValueError) as exc:
                logger.error("剧场案例不可用: %s", exc)
                continue
            found.append((case, release))
        return found

    def upcoming(self) -> list[dict]:
        path = self.root / "catalog.json"
        if not path.is_file():
            return []
        try:
            payload = _read_json(path)
            items = payload.get("upcoming") if isinstance(payload, dict) else None
            if not isinstance(items, list):
                raise ValueError("选题预告格式无效")
            result = []
            for item in items:
                if not isinstance(item, dict) or set(item) != {"title"}:
                    raise ValueError("选题预告字段不完整")
                title = _text(item["title"], "选题", 40)
                result.append({"title": title, "status": "preparing", "note": "筹备中"})
            return result
        except (TheaterContentError, ValueError) as exc:
            logger.error("剧场选题预告不可用: %s", exc)
            return []

    def availability(self, slug: str) -> str:
        folder = self.root / slug
        if not folder.is_dir():
            return "missing"
        try:
            self._load_folder(folder)
        except (TheaterContentError, ValueError):
            return "invalid"
        return "ok"

    def get(self, slug: str) -> tuple[dict, dict] | None:
        folder = self.root / slug
        if not folder.is_dir():
            return None
        try:
            return self._load_folder(folder)
        except (TheaterContentError, ValueError):
            return None

    def _load_folder(self, folder: Path) -> tuple[dict, dict]:
        case_path, release_path = folder / "case.json", folder / "release.json"
        if not case_path.is_file() or not release_path.is_file():
            raise TheaterContentError("案例尚未发布")
        case = validate_case(_read_json(case_path))
        if case["slug"] != folder.name:
            raise ValueError("案例标识与目录不一致")
        release = validate_release(_read_json(release_path), case)
        return case, release


def scene_ids(case: dict) -> list[str]:
    return [scene["id"] for scene in case["scenes"]]


def scene_map(case: dict) -> dict:
    return {scene["id"]: scene for scene in case["scenes"]}


def decision_map(events: list[dict]) -> dict[str, dict]:
    found = {}
    for event in events:
        if event["kind"] == "decision":
            found[event["scene_id"]] = event["payload"]
    return found


def unlocked_evidence(case: dict, current_scene: str, decisions: dict[str, dict], *, completed: bool) -> list[dict]:
    order = scene_ids(case)
    if current_scene not in order:
        raise ValueError("幕不存在")
    current = order.index(current_scene)
    visible = []
    for item in case["evidence"]:
        index = order.index(item["reveal"]["scene_id"])
        decided = item["reveal"]["scene_id"] in decisions
        shown = completed or index < current or (index == current and (item["reveal"]["when"] == "enter" or decided))
        if shown:
            visible.append(item)
    return visible


def fresh_evidence_ids(case: dict, current_scene: str, decisions: dict[str, dict], *, completed: bool) -> set[str]:
    if completed:
        return set()
    order = scene_ids(case)
    if current_scene in decisions:
        return {
            item["id"] for item in case["evidence"]
            if item["reveal"]["scene_id"] == current_scene and item["reveal"]["when"] == "decided"
        }
    if current_scene == order[0]:
        return set()
    return {
        item["id"] for item in case["evidence"]
        if item["reveal"]["scene_id"] == current_scene and item["reveal"]["when"] == "enter"
    }


def ending_for(case: dict, decisions: dict[str, dict]) -> tuple[str, dict]:
    covered = case["endings"]["boundaries_covered"]
    matched = all(decisions.get(scene_id, {}).get("choice_id") == choice_id for scene_id, choice_id in covered["when"].items())
    if matched:
        return "boundaries_covered", covered
    return "needs_regression", case["endings"]["needs_regression"]


def _choice(scene: dict, choice_id: str) -> dict | None:
    return next((item for item in scene["choices"] if item["id"] == choice_id), None)


def project_run(case: dict, *, run_id: str, status: str, current_scene: str, revision: int,
                parent_run_id: str | None, events: list[dict], suspended: bool) -> dict:
    """调查现场只包含已经发生的事实。"""
    validate_case(case)
    scenes = scene_map(case)
    if current_scene not in scenes:
        raise ValueError("幕不存在")
    decisions = decision_map(events)
    order = scene_ids(case)
    opened = {event["payload"].get("evidence_id") for event in events if event["kind"] == "evidence_opened"}
    hints = {event["scene_id"] for event in events if event["kind"] == "hint_used"}
    fresh = fresh_evidence_ids(case, current_scene, decisions, completed=status == "completed")
    evidence = []
    for item in unlocked_evidence(case, current_scene, decisions, completed=status == "completed"):
        evidence.append({
            "id": item["id"], "name": item["name"], "text": item["text"], "code": item["code"],
            "foot": item["foot"], "opened": item["id"] in opened, "fresh": item["id"] in fresh,
        })
    history = []
    for scene_id in order[: order.index(current_scene)]:
        if scene_id not in decisions:
            continue
        scene = scenes[scene_id]
        payload = decisions[scene_id]
        choice = _choice(scene, payload["choice_id"])
        history.append({
            "id": scene_id,
            "name": scene["name"],
            "title": scene["title"],
            "message": scene["message"],
            "choice_id": payload["choice_id"],
            "choice_label": choice["label"] if choice else payload["choice_id"],
            "reason": payload.get("reason") or "",
            "consequence": choice["consequence"] if choice else "",
        })
    scene = scenes[current_scene]
    payload = decisions.get(current_scene)
    choice = _choice(scene, payload["choice_id"]) if payload else None
    last = current_scene == order[-1]
    return {
        "id": run_id,
        "case_slug": case["slug"],
        "case_version": case["version"],
        "title": case["title"],
        "kicker": case["kicker"],
        "status": status,
        "revision": revision,
        "replay": parent_run_id is not None,
        "replay_note": "复玩，已见后续证据。这次记录不能当作第一次独立作答。" if parent_run_id else None,
        "suspended": suspended,
        "colleague": case["colleague"],
        "story_time": case["story_time"],
        "timer_note": case["timer_note"],
        "task": case["task"],
        "disclaimer": case["disclaimer"],
        "current_scene_id": current_scene,
        "scenes": [
            {
                "id": item["id"],
                "name": item["name"],
                "state": "current" if item["id"] == current_scene else "done" if order.index(item["id"]) < order.index(current_scene) else "waiting",
            }
            for item in case["scenes"]
        ],
        "history": history,
        "scene": {
            "id": scene["id"],
            "index": order.index(scene["id"]) + 1,
            "count": len(order),
            "name": scene["name"],
            "title": scene["title"],
            "message": scene["message"],
            "question": scene["question"],
            "hint": scene["hint"],
            "hint_used": scene["id"] in hints,
            "reason_label": scene["reason_label"],
            "reason_placeholder": scene["reason_placeholder"],
            "options": [] if payload else [
                {"id": item["id"], "label": item["label"], "detail": item["detail"]}
                for item in scene["choices"]
            ],
            "submission": None if not payload else {
                "choice_id": payload["choice_id"],
                "choice_label": choice["label"] if choice else payload["choice_id"],
                "reason": payload.get("reason") or "",
                "consequence": choice["consequence"] if choice else "",
            },
            "can_submit": status == "active" and payload is None and not suspended,
        },
        "evidence": evidence,
        "awaiting_advance": status == "active" and payload is not None and not last and not suspended,
        "awaiting_finish": status == "active" and payload is not None and last and not suspended,
    }


def project_recap(case: dict, *, run_id: str, status: str, parent_run_id: str | None, events: list[dict],
                  completed_at: str | None) -> dict:
    validate_case(case)
    decisions = decision_map(events)
    order = scene_ids(case)
    if status != "completed" or any(scene_id not in decisions for scene_id in order):
        raise ValueError("复盘尚未完成")
    code, ending = ending_for(case, decisions)
    finish = next((event for event in events if event["kind"] == "finish"), None)
    handoff = (finish or {}).get("payload", {}).get("handoff")
    if handoff is None:
        handoff = decisions[order[-1]].get("reason") or ""
    scenes = scene_map(case)
    trail = []
    revealed: list[str] = []
    for index, scene_id in enumerate(order):
        scene = scenes[scene_id]
        payload = decisions[scene_id]
        choice = _choice(scene, payload["choice_id"])
        partial = {key: decisions[key] for key in order[: index + 1]}
        visible = [item["id"] for item in unlocked_evidence(case, scene_id, partial, completed=False)]
        new_ids = [item for item in visible if item not in revealed]
        revealed = visible
        trail.append({
            "scene_id": scene_id,
            "name": scene["name"],
            "choice_label": choice["label"] if choice else payload["choice_id"],
            "reason": payload.get("reason") or "",
            "evidence_ids": new_ids,
            "consequence": choice["consequence"] if choice else "",
        })
    return {
        "id": run_id,
        "case_slug": case["slug"],
        "case_version": case["version"],
        "title": case["title"],
        "status": status,
        "replay": parent_run_id is not None,
        "replay_note": "复玩，已见后续证据。这次记录不能当作第一次独立作答。" if parent_run_id else None,
        "completed_at": completed_at,
        "ending_code": code,
        "headline": ending["headline"],
        "summary": ending["summary"],
        "next_step": ending["next_step"],
        "handoff": handoff,
        "trail": trail,
        "reference": {
            "title": "参考处理路径",
            "steps": [
                {
                    "name": scenes[item["scene_id"]]["name"],
                    "choice_label": _choice(scenes[item["scene_id"]], item["choice_id"])["label"],
                    "note": item["note"],
                }
                for item in case["reference"]
            ],
        },
        "disclaimer": case["disclaimer"],
    }


def repo_root() -> str:
    return os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
