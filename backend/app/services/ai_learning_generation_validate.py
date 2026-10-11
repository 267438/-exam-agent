"""
大模型学习：按需生成的 Day N+1 内容校验与归一化。

**为什么走 JSON 硬校验,而不是让 LLM 生成 Markdown 再交给 ai_learning_parser**：

``ai_learning_parser`` 依赖笔记的固定标题结构（H3「知识点 N」/「题目 N」、
H2「学习策略说明」、围栏「【学习进度记录】」）,而**格式不符是静默跳过、不报错**
（见该模块 ``_parse_day_doc`` 的各 anchor 分支）。LLM 产出极易变成空 chunk
且没有任何失败信号,用户会看到「一整天空课程」却查不到原因。

JSON + 本模块的强校验则是**硬失败**:数量不符、答案域不对、正文泄漏答案
都会立即抛错,从而可以重试或标记 ``failed``,不会静默产出残缺内容。
另一个好处是 ``answer`` / ``explanation`` 结构化分离,不会混进学习正文。

本模块**只做内容校验**,不涉及 HTTP 语义:失败一律抛 ``ValueError``,
由 service 层转成 502 并标记该天生成失败。
"""

from __future__ import annotations

from app.services.ai_learning_generation_constants import (
    FORBIDDEN_ANSWER_MARKERS,
    KNOWLEDGE_COUNT,
    KNOWLEDGE_MIN_CHARS,
    QUIZ_COUNT,
    QUIZ_OPTION_KEYS,
    QUIZ_ROLES,
    REVIEW_MAX,
    REVIEW_MIN,
    SUB_TYPES,
)


def _require_text(value: object, field: str, min_chars: int = 1) -> str:
    """取必填文本；为空或短于下限则抛错。

    Args:
        value: 原始值（可能是 None / 非字符串）。
        field: 出错时用于定位的字段描述。
        min_chars: 允许的最小字符数。

    Returns:
        去首尾空白后的文本。

    Raises:
        ValueError: 文本为空或过短。
    """
    text = str(value or "").strip()
    if len(text) < min_chars:
        raise ValueError(f"生成内容结构不合法：{field} 为空或过短")
    if "标题" in field and len(text) > 300:
        raise ValueError(f"生成内容结构不合法：{field} 超过 300 字")
    return text


def _normalize_blocks(
    raw_list: object,
    name: str,
    min_count: int,
    max_count: int,
) -> list[dict]:
    """归一化 ``{title, content}`` 形式的块列表（review / exercise / strategy）。

    Args:
        raw_list: LLM 返回的原始列表。
        name: 块名（用于错误信息）。
        min_count: 允许的最少条数。
        max_count: 允许的最多条数。

    Returns:
        ``[{"title": str, "content": str}, ...]``

    Raises:
        ValueError: 不是数组、条数不符或某项缺字段。
    """
    if not isinstance(raw_list, list):
        raise ValueError(f"生成内容结构不合法：{name} 必须是数组")
    if not (min_count <= len(raw_list) <= max_count):
        if min_count == max_count:
            raise ValueError(f"生成内容结构不合法：{name} 需恰好 {min_count} 项")
        raise ValueError(
            f"生成内容结构不合法：{name} 需 {min_count}~{max_count} 项"
            f"（当前 {len(raw_list)} 项）"
        )

    blocks: list[dict] = []
    for i, item in enumerate(raw_list, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"生成内容结构不合法：{name} 第 {i} 项非对象")
        blocks.append(
            {
                "title": _require_text(item.get("title"), f"{name} 第 {i} 项标题"),
                "content": _require_text(item.get("content"), f"{name} 第 {i} 项正文"),
            }
        )
    return blocks


def _normalize_knowledge(raw_list: object) -> list[dict]:
    """归一化知识点列表（恰 ``KNOWLEDGE_COUNT`` 个，正文有长度下限）。

    Args:
        raw_list: LLM 返回的 knowledge 数组。

    Returns:
        ``[{"title", "content", "sub_types", "tags"}, ...]``

    Raises:
        ValueError: 条数不符或某项缺字段。
    """
    if not isinstance(raw_list, list):
        raise ValueError("生成内容结构不合法：knowledge 必须是数组")
    if len(raw_list) != KNOWLEDGE_COUNT:
        raise ValueError(
            f"生成内容结构不合法：knowledge 需恰好 {KNOWLEDGE_COUNT} 个"
            f"（当前 {len(raw_list)} 个）"
        )

    points: list[dict] = []
    for i, item in enumerate(raw_list, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"生成内容结构不合法：知识点 {i} 非对象")

        raw_sub_types = item.get("sub_types")
        sub_types = (
            [str(s).strip() for s in raw_sub_types if str(s or "").strip() in SUB_TYPES]
            if isinstance(raw_sub_types, list)
            else []
        )

        raw_tags = item.get("tags")
        tags = (
            [str(t).strip() for t in raw_tags if str(t or "").strip()][:6]
            if isinstance(raw_tags, list)
            else []
        )

        points.append(
            {
                "title": _require_text(item.get("title"), f"知识点 {i} 标题"),
                # ★ 知识点正文要求一定的长度下限,挡住「返回了结构但内容是空壳」的情况
                "content": _require_text(
                    item.get("content_markdown"),
                    f"知识点 {i} 正文",
                    KNOWLEDGE_MIN_CHARS,
                ),
                "sub_types": sub_types,
                "tags": tags,
            }
        )
    return points


def _reject_misplaced_role(item: dict, index: int) -> None:
    """按位置核对角色。漏写或空白按位置兜底；显式写错则整单拒绝。

    产物不保留 ``role``：顺序已经固定，取题接口也不下发这个字段。
    """
    if "role" not in item or item.get("role") is None:
        return
    raw = item.get("role")
    if isinstance(raw, str) and not raw.strip():
        return
    expected = QUIZ_ROLES[index - 1]
    given = str(raw).strip()
    if given != expected:
        raise ValueError(
            f"生成内容结构不合法：第 {index} 题角色应为 {expected}（实际 {given}）"
        )


def _normalize_quiz(raw_list: object) -> list[dict]:
    """归一化小测题目（恰 ``QUIZ_COUNT`` 题，选项恰为 A/B/C/D）。

    Args:
        raw_list: LLM 返回的 quiz 数组。

    Returns:
        ``[{"question", "options": [{"key", "text"}], "answer", "explanation"}, ...]``
        不含 ``role``。

    Raises:
        ValueError: 题数、选项集合、答案域不合法，或显式角色与位置错乱。
    """
    if not isinstance(raw_list, list):
        raise ValueError("生成内容结构不合法：quiz 必须是数组")
    if len(raw_list) != QUIZ_COUNT:
        raise ValueError(
            f"生成内容结构不合法：小测需恰好 {QUIZ_COUNT} 题（当前 {len(raw_list)} 题）"
        )

    quiz: list[dict] = []
    for i, item in enumerate(raw_list, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"生成内容结构不合法：第 {i} 题非对象")
        _reject_misplaced_role(item, i)

        option_map: dict[str, str] = {}
        for opt in item.get("options") or []:
            if not isinstance(opt, dict):
                continue
            key = str(opt.get("key") or "").strip().upper()
            if key:
                option_map[key] = str(opt.get("text") or "").strip()
        if set(option_map.keys()) != set(QUIZ_OPTION_KEYS):
            raise ValueError(
                f"生成内容结构不合法：第 {i} 题选项需为 "
                f"{'/'.join(QUIZ_OPTION_KEYS)} 四项"
            )

        answer = str(item.get("answer") or "").strip().upper()
        if answer not in QUIZ_OPTION_KEYS:
            raise ValueError(
                f"生成内容结构不合法：第 {i} 题答案需为 {'/'.join(QUIZ_OPTION_KEYS)}"
            )

        quiz.append(
            {
                "question": _require_text(item.get("question"), f"第 {i} 题题干"),
                "options": [{"key": k, "text": option_map[k]} for k in QUIZ_OPTION_KEYS],
                "answer": answer,
                "explanation": _require_text(
                    item.get("explanation"), f"第 {i} 题解析"
                ),
            }
        )
    return quiz


def normalize_generated_day(raw: dict, day: int) -> dict:
    """校验并归一化「按需生成的一天课程」。

    Args:
        raw: LLM 解析出的 JSON 对象。
        day: 请求的天数,用于**防串天**校验（模型可能返回别的天）。

    Returns:
        ``{"day": int, "topic": str, "stage": str, "difficulty": str,
        "content_json": {"review": [...], "knowledge": [...],
        "exercise": [...], "strategy": [...]}, "quiz": [...]}``

    Raises:
        ValueError: 结构不合法；调用方应转 502 并把该天标记为生成失败。
    """
    if not isinstance(raw, dict) or "error" in raw:
        raise ValueError("生成内容结构不合法：LLM 未返回合法 JSON")

    # ★ 防串天：模型偶尔会把 day 写成别的天数,会导致「学 Day 5 却拿到 Day 6 的题」
    raw_day = raw.get("day")
    try:
        got_day = int(raw_day)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise ValueError(f"生成内容结构不合法：day 字段缺失或非数字（{raw_day!r}）") from None
    if got_day != day:
        raise ValueError(
            f"生成内容结构不合法：返回的 day={got_day} 与请求的 Day {day} 不一致"
        )

    review = _normalize_blocks(raw.get("review"), "review", REVIEW_MIN, REVIEW_MAX)
    knowledge = _normalize_knowledge(raw.get("knowledge"))
    exercise = _normalize_blocks(raw.get("exercise"), "exercise", 1, 1)
    strategy = _normalize_blocks(raw.get("strategy"), "strategy", 1, 1)
    quiz = _normalize_quiz(raw.get("quiz"))

    # ★ 学习正文不得出现答案线索:答案只能存在于 quiz 的 answer / explanation
    body_text = "\n".join(
        block["content"] for block in (*review, *knowledge, *exercise, *strategy)
    )
    for marker in FORBIDDEN_ANSWER_MARKERS:
        if marker in body_text:
            raise ValueError(
                f"生成内容结构不合法：正文不得包含「{marker}」（答案只能放在 quiz 字段）"
            )

    for field, maximum in (("topic", 400), ("stage", 100), ("difficulty", 20)):
        if len(str(raw.get(field) or "").strip()) > maximum:
            raise ValueError(f"生成内容结构不合法：{field} 超过 {maximum} 字")

    return {
        "day": day,
        "topic": str(raw.get("topic") or "").strip(),
        "stage": str(raw.get("stage") or "").strip(),
        "difficulty": str(raw.get("difficulty") or "").strip(),
        "content_json": {
            "review": review,
            "knowledge": knowledge,
            "exercise": exercise,
            "strategy": strategy,
        },
        "quiz": quiz,
    }
