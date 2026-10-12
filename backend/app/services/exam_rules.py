"""预算、证据与复习间隔的确定性规则；不访问数据库、不调用模型。"""
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from statistics import median
from app.services.exam_content import digest

TZ = timezone(timedelta(hours=8))
RULES_VERSION = "1"
INTERVALS = (1, 3, 7, 14)
STATE_LABELS = {"unmeasured": "未测", "practicing": "练习中", "independent": "已独立完成", "delayed": "延迟验证通过"}


def now():
    return datetime.now(TZ).replace(tzinfo=None)


def today():
    return now().date()


def budgets(target: dict):
    values = target.get("weekly_minutes") or [target["daily_minutes"]] * 7
    if len(values) != 7 or any(type(v) is not int or (v != 0 and not 20 <= v <= 120) for v in values):
        raise ValueError("一周须有7个预算，每天为0或20–120分钟")
    return values


def split_budget(minutes: int):
    if minutes <= 20:
        return [("recall", 5), ("practice", 10), ("summary", 5)]
    # 复习最多约1/3；解释与反馈时间不被题数挤掉。
    recall = min(20, minutes // 6)
    lesson = min(15, minutes // 4)
    transfer = min(10, minutes // 6)
    summary = 5
    return [("recall", recall), ("lesson", lesson),
            ("practice", minutes - recall - lesson - transfer - summary),
            ("transfer", transfer), ("summary", summary)]


def evidence(attempts: list[dict], skills: list[dict], as_of: date):
    result = []
    cutoff = datetime.combine(as_of - timedelta(days=13), datetime.min.time())
    for skill in skills:
        rows = [a for a in attempts if a["skill_id"] == skill["id"] and a["submitted_at"] >= cutoff and a["evaluation_status"] == "valid"]
        independent = [a for a in rows if not a["repeat"] and a["hint_level"] == 0 and a["correct"] is not None]
        delayed = [a for a in independent if a["purpose"] == "review" and a.get("delayed_valid")]
        correct = sum(a["correct"] is True for a in independent)
        delayed_correct = sum(a["correct"] is True for a in delayed)
        groups = defaultdict(list)
        for a in independent:
            groups[a["task_id"]].append(a)
        substantial = [group for group in groups.values() if len(group) >= 4]
        stable = len(independent) >= 8 and len(groups) >= 2
        state = "unmeasured" if not rows else "practicing"
        if stable and correct / len(independent) >= .8:
            state = "independent"
            if len(delayed) >= 3 and delayed_correct / len(delayed) >= 2 / 3:
                state = "delayed"
        low = len(substantial) >= 2 and all(sum(a["correct"] is True for a in group) / len(group) < .6 for group in substantial[-2:])
        times = [a["elapsed_seconds"] for a in independent if a["timing_valid"] and a["elapsed_seconds"] is not None]
        result.append({**skill, "state": state, "state_label": STATE_LABELS[state],
                       "independent_correct": correct, "independent_total": len(independent),
                       "delayed_correct": delayed_correct, "delayed_total": len(delayed),
                       "assisted_total": sum(a["hint_level"] > 0 for a in rows),
                       "repeat_total": sum(a["repeat"] for a in rows), "sample_insufficient": not stable,
                       "median_seconds": median(times) if len(times) >= 5 else None, "needs_foundation": low})
    return result


def focus_skill(skills: list[dict]):
    return next((s for s in skills if s["state"] != "delayed"), skills[-1])


def preview_basis(user_id: str, target: dict, content_version: str, attempts: list[dict], revision: int, start: str, extra=None):
    return digest({"user_id": user_id, "target": target, "content": content_version,
                   "attempts": [{"id": a["id"], "status": a["evaluation_status"]} for a in attempts],
                   "revision": revision, "start": start, "rules": RULES_VERSION, "extra": extra})


def next_review(level: int, success: bool, assisted: bool):
    if not success:
        return 0, 1
    next_level = level if assisted else min(level + 1, len(INTERVALS) - 1)
    return next_level, INTERVALS[next_level]
