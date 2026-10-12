"""
自定义课程校验器与进度推导。

- ``validate_create_payload``：创建请求字段校验（失败 422）。
- ``normalize_outline``：大纲 JSON 校验与归一（失败 502，视为 LLM 生成失败）。
- ``normalize_lesson``：讲义 JSON 校验与归一（失败 502）。
- ``derive_progress``：由已通过天数推导门控（``max_unlocked_day`` / ``current_day``）。
"""

from __future__ import annotations

import logging

from app.services.custom_course_constants import (
    DEFAULT_DAILY_MINUTES,
    DESCRIPTION_MAX_LEN,
    LEARNER_IDENTITY_MAX_LEN,
    LEVELS,
    LESSON_READY,
    MAX_DAYS,
    MAX_MATERIALS,
    MAX_MATERIALS_TOTAL_CHARS,
    MAX_MATERIAL_CHARS,
    MAX_TARGET_DAYS,
    MIN_DAYS,
    PASS_SCORE,
    QUIZ_ROLES,
    QUIZ_TOTAL,
    STATUS_COMPLETED,
    TOPIC_MAX_LEN,
)
from app.services.custom_course_errors import bad_request, llm_failed

logger = logging.getLogger(__name__)


def validate_create_payload(payload) -> None:
    """校验创建请求；失败抛 ``bad_request``（422）。"""
    topic = (getattr(payload, "topic", "") or "").strip()
    if not topic:
        raise bad_request("主题不能为空")
    if len(topic) > TOPIC_MAX_LEN:
        raise bad_request(f"主题过长（最多 {TOPIC_MAX_LEN} 字）")

    level = getattr(payload, "level", None)
    if level is not None and level not in LEVELS:
        raise bad_request("难度取值非法")

    target_days = getattr(payload, "target_days", None)
    # 用户显式指定天数时用更宽的上限；未指定时由模型按 MAX_DAYS 自选（见 normalize_outline）
    if target_days is not None and not (MIN_DAYS <= target_days <= MAX_TARGET_DAYS):
        raise bad_request(f"天数需在 {MIN_DAYS}~{MAX_TARGET_DAYS} 之间")

    daily_minutes = getattr(payload, "daily_minutes", None)
    if daily_minutes is not None and not (10 <= daily_minutes <= 480):
        raise bad_request("每日学习分钟数需在 10~480 之间")

    # 选填自由文本：Pydantic 已限长，这里再校验一次以便返回**中文** 422
    # （否则用户只会拿到 FastAPI 默认的英文校验错误）。
    description = (getattr(payload, "description", None) or "").strip()
    if len(description) > DESCRIPTION_MAX_LEN:
        raise bad_request(f"课程描述过长（最多 {DESCRIPTION_MAX_LEN} 字）")

    learner_identity = (getattr(payload, "learner_identity", None) or "").strip()
    if len(learner_identity) > LEARNER_IDENTITY_MAX_LEN:
        raise bad_request(f"自我身份过长（最多 {LEARNER_IDENTITY_MAX_LEN} 字）")

    materials = list(getattr(payload, "materials", None) or [])
    if len(materials) > MAX_MATERIALS:
        raise bad_request(f"资料最多 {MAX_MATERIALS} 份")

    total = 0
    for m in materials:
        name = (getattr(m, "name", "") or "").strip()
        text = getattr(m, "text", "") or ""
        if not name:
            raise bad_request("资料名称不能为空")
        if len(name) > 200:
            raise bad_request("资料名称过长（最多 200 字）")
        if not text.strip():
            raise bad_request(f"资料「{name}」内容为空")
        if len(text) > MAX_MATERIAL_CHARS:
            raise bad_request(f"资料「{name}」超过单份 {MAX_MATERIAL_CHARS} 字上限")
        from app.services.custom_course_chunker import _HEADING_RE

        if any(len(match.group(2).strip()) > 300 for match in _HEADING_RE.finditer(text)):
            raise bad_request(f"资料「{name}」小节标题超过 300 字")
        total += len(text)
    if total > MAX_MATERIALS_TOTAL_CHARS:
        raise bad_request(f"资料合计超过 {MAX_MATERIALS_TOTAL_CHARS} 字上限")


def normalize_outline(
    raw: dict,
    target_days: int | None,
    valid_refs: set[str] | None = None,
) -> dict:
    """
    校验并归一化大纲 JSON。

    Args:
        valid_refs: 合法资料块 anchor 集合（来自 ``build_material_index``）。
            ``days[].material_refs`` 中不属于该集合的值**静默丢弃**；
            ``None`` 表示不过滤（兼容既有 2 参调用与单测）。

    Raises:
        ``llm_failed``（502）：结构不合法，允许用户重试。
    """
    if not isinstance(raw, dict) or "error" in raw:
        raise llm_failed("大纲生成失败，请重试")

    title = (raw.get("title") or "").strip()
    days_raw = raw.get("days")
    if not title:
        raise llm_failed("大纲结构不合法：缺少 title")
    if len(title) > 200:
        raise llm_failed("大纲结构不合法：课程标题超过 200 字")
    if not isinstance(days_raw, list) or not days_raw:
        raise llm_failed("大纲结构不合法：缺少 days")

    try:
        total_days = int(raw.get("total_days") or len(days_raw))
    except (TypeError, ValueError):
        raise llm_failed("大纲结构不合法：total_days 非整数")

    if target_days is not None:
        if total_days != target_days:
            raise llm_failed(f"大纲结构不合法：天数应为 {target_days}")
    elif not (MIN_DAYS <= total_days <= MAX_DAYS):
        raise llm_failed(f"大纲结构不合法：天数需在 {MIN_DAYS}~{MAX_DAYS} 之间")

    if len(days_raw) != total_days:
        raise llm_failed("大纲结构不合法：days 数量与 total_days 不一致")

    days: list[dict] = []
    for idx, item in enumerate(days_raw, start=1):
        if not isinstance(item, dict):
            raise llm_failed("大纲结构不合法：day 项非对象")
        try:
            day_no = int(item.get("day"))
        except (TypeError, ValueError):
            raise llm_failed("大纲结构不合法：day 非整数")
        if day_no != idx:
            raise llm_failed("大纲结构不合法：day 必须为 1..N 连续")
        day_title = (item.get("title") or "").strip()
        if not day_title:
            raise llm_failed(f"大纲结构不合法：Day {day_no} 缺少标题")

        objectives_raw = item.get("objectives") or []
        objectives = [
            str(o).strip() for o in objectives_raw if str(o or "").strip()
        ]
        if not (1 <= len(objectives) <= 5):
            raise llm_failed(f"大纲结构不合法：Day {day_no} 目标需 1~5 条")

        try:
            minutes = int(item.get("estimated_minutes") or DEFAULT_DAILY_MINUTES)
        except (TypeError, ValueError):
            minutes = DEFAULT_DAILY_MINUTES

        # 资料块锚点：宽松收敛（去空 + 去重 + 可选合法性过滤），坏值静默丢弃
        refs_raw = item.get("material_refs")
        if not isinstance(refs_raw, list):
            refs_raw = []
        refs: list[str] = []
        seen_refs: set[str] = set()
        dropped_refs: list[str] = []
        for r in refs_raw:
            anchor = str(r or "").strip()
            if not anchor or anchor in seen_refs:
                continue
            if valid_refs is not None and anchor not in valid_refs:
                dropped_refs.append(anchor)
                continue
            seen_refs.add(anchor)
            refs.append(anchor)
        if dropped_refs:
            logger.warning(
                "大纲 Day %s 丢弃 %s 条非法 material_refs: %s",
                day_no,
                len(dropped_refs),
                dropped_refs[:20],
            )

        days.append(
            {
                "day": day_no,
                "title": day_title,
                "objectives": objectives,
                "estimated_minutes": minutes,
                "material_refs": refs,
            }
        )

    assumptions = [
        str(a).strip() for a in (raw.get("assumptions") or []) if str(a or "").strip()
    ]
    return {
        "title": title,
        "total_days": total_days,
        "days": days,
        "assumptions": assumptions,
        "follow_up_question": str(raw.get("follow_up_question") or "").strip(),
    }


def _reject_misplaced_role(item: dict, index: int, label: str) -> None:
    """按位置核对角色。漏写或空白按位置兜底；显式写错则整单拒绝。"""
    if "role" not in item or item.get("role") is None:
        return
    raw = item.get("role")
    if isinstance(raw, str) and not raw.strip():
        return
    expected = QUIZ_ROLES[index - 1]
    given = str(raw).strip()
    if given != expected:
        raise llm_failed(
            f"讲义结构不合法：{label}第 {index} 题角色应为 {expected}（实际 {given}）"
        )


def _normalize_quiz_items(raw_list: object, label: str) -> list[dict]:
    """归一化恰好 3 道选择题。产物不含 ``role``。"""
    if not isinstance(raw_list, list) or len(raw_list) != QUIZ_TOTAL:
        raise llm_failed(f"讲义结构不合法：{label}需恰好 {QUIZ_TOTAL} 题")

    quiz: list[dict] = []
    for i, item in enumerate(raw_list, start=1):
        if not isinstance(item, dict):
            raise llm_failed(f"讲义结构不合法：{label}第 {i} 题非对象")
        _reject_misplaced_role(item, i, label)
        question = str(item.get("question") or "").strip()
        if not question:
            raise llm_failed(f"讲义结构不合法：{label}第 {i} 题缺少题干")

        options = item.get("options") or []
        option_map: dict[str, str] = {}
        for opt in options:
            if isinstance(opt, dict):
                key = str(opt.get("key") or "").strip().upper()
                text = str(opt.get("text") or "").strip()
            else:
                continue
            if key:
                option_map[key] = text
        if set(option_map.keys()) != {"A", "B", "C", "D"}:
            raise llm_failed(f"讲义结构不合法：{label}第 {i} 题选项需为 A/B/C/D 四项")

        answer = str(item.get("answer") or "").strip().upper()
        if answer not in {"A", "B", "C", "D"}:
            raise llm_failed(f"讲义结构不合法：{label}第 {i} 题答案需为 A/B/C/D")

        quiz.append(
            {
                "question": question,
                "options": [
                    {"key": k, "text": option_map[k]} for k in ("A", "B", "C", "D")
                ],
                "answer": answer,
                "explanation": str(item.get("explanation") or "").strip(),
            }
        )
    return quiz


def normalize_lesson(raw: dict) -> dict:
    """
    校验并归一化讲义 JSON。

    Raises:
        ``llm_failed``（502）。
    """
    if not isinstance(raw, dict) or "error" in raw:
        raise llm_failed("讲义生成失败，请重试")

    markdown = str(raw.get("lesson_markdown") or "").strip()
    if not markdown:
        raise llm_failed("讲义结构不合法：lesson_markdown 为空")
    if "正确答案" in markdown:
        raise llm_failed("讲义结构不合法：正文不得包含答案")
    from app.services.custom_course_chunker import _HEADING_RE

    if any(len(match.group(2).strip()) > 300 for match in _HEADING_RE.finditer(markdown)):
        raise llm_failed("讲义结构不合法：小节标题超过 300 字")

    quiz = _normalize_quiz_items(raw.get("quiz"), "小测")
    quiz_spares = _normalize_quiz_items(raw.get("quiz_spares"), "备用题")

    knowledge_points = [
        str(k).strip() for k in (raw.get("knowledge_points") or []) if str(k or "").strip()
    ]
    return {
        "lesson_markdown": markdown,
        "knowledge_points": knowledge_points,
        "quiz": quiz,
        "quiz_spares": quiz_spares,
    }


def derive_progress(outline: dict, progress_rows, status: str) -> dict:
    """
    由已通过天数推导门控状态（规格 §4.6）。

    ``max_unlocked_day`` = 已通过的最大天数（无则 0）；
    ``current_day`` = min(max_unlocked_day + 1, total)；最后一天通过则停在 total。
    ``locked`` = day > current_day。
    """
    total = int(outline.get("total_days") or 0)
    passed_days = sorted(r.day for r in progress_rows if getattr(r, "passed", False))
    passed_set = set(passed_days)
    rows_by_day = {r.day: r for r in progress_rows}

    max_unlocked_day = max(passed_days) if passed_days else 0
    if (total in passed_set) or status == STATUS_COMPLETED:
        current_day = total
    else:
        current_day = min(max_unlocked_day + 1, total)

    days: list[dict] = []
    for item in outline.get("days") or []:
        day = item["day"]
        row = rows_by_day.get(day)
        if day in passed_set:
            day_status = "done"
        elif day == current_day:
            day_status = "unlocked"
        else:
            day_status = "locked"
        days.append(
            {
                "day": day,
                "title": item["title"],
                "objectives": item.get("objectives") or [],
                "estimated_minutes": item.get("estimated_minutes", DEFAULT_DAILY_MINUTES),
                "status": day_status,
                "quiz_score": row.quiz_score if row else None,
                "quiz_total": row.quiz_total if row else None,
                "material_refs": list(item.get("material_refs") or []),
            }
        )

    return {
        "max_unlocked_day": max_unlocked_day,
        "current_day": current_day,
        "total_days": total,
        "passed_days": len(passed_days),
        "days": days,
    }


# 供 service 复用的常量导出，避免各处重复 import
__all__ = [
    "validate_create_payload",
    "normalize_outline",
    "normalize_lesson",
    "derive_progress",
    "PASS_SCORE",
    "LESSON_READY",
]
