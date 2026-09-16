"""
生成内容 AI 审查：输出归一化与内容指纹（纯函数）。

本模块**只做纯数据变换**，不碰数据库、不碰 LLM、不涉及 HTTP 语义：
- ``normalize_review`` 把第二家模型返回的 JSON 收敛成前端可直接渲染的结构；
- ``content_fingerprint`` 给「实际送进审查模型的待审内容」算稳定哈希。

为什么归一化要「能修的修、不能用的丢」而不是整份失败：
审查输出是**建议**，个别字段不合法（少写一个 severity、多给几条问题）
不该让用户白等一次付费调用。只有「根本不是 dict」或「带 error 键」
才视为调用失败（由调用方转 502，且**不落库**，保留上一次成功结论）。
"""

from __future__ import annotations

import hashlib
import json

#: 合法判定值。``pass`` 可用；``warn`` 有小问题仍可用；``fail`` 有明显问题。
VERDICTS = ("pass", "warn", "fail")

#: 合法严重度。前端按 high → low 排序。
SEVERITIES = ("high", "medium", "low")

#: 合法问题分类。``correctness``（正确性疑问）在讲义质检区默认折叠——
#: 它可能剧透小测答案，与「先自己作答」的门控意图冲突。
CATEGORIES = (
    "correctness",
    "coverage",
    "progression",
    "difficulty",
    "consistency",
    "clarity",
)

#: 问题清单最多保留条数，超出截断（避免审查模型一次吐几十条把界面淹没）。
MAX_ISSUES = 10

#: 总评缺失时的占位文案。有 issue 时也要给总评位，便于前端布局稳定。
EMPTY_SUMMARY = "（无总评）"


def normalize_review(raw: object) -> dict:
    """
    把审查模型的原始输出归一化。

    Args:
        raw: LLM 解析出的对象（通常是 dict）。

    Returns:
        ``{"verdict": str, "score": int, "summary": str, "issues": [...]}``；
        ``issues`` 每项为 ``{"severity", "category", "target", "problem", "suggestion"}``。

    Raises:
        ValueError: ``raw`` 不是 dict，或含 ``error`` 键（调用方应转 502 且不落库）。
    """
    if not isinstance(raw, dict) or "error" in raw:
        raise ValueError("审查输出不是合法 JSON 对象")

    verdict = str(raw.get("verdict") or "").strip().lower()
    if verdict not in VERDICTS:
        # 非法判定按最保守的可读值处理：报「可疑」而不是「通过」，
        # 避免因为模型少写一个枚举就让用户以为内容没问题。
        verdict = "warn"

    issues = _normalize_issues(raw.get("issues"))

    # ★ 一致性修正必须在「丢弃无效条目」**之后**执行：
    # 否则一份「问题全缺 target 被丢光」的 fail 会被原样展示成红牌，
    # 用户点开却看不到任何一条可定位的问题。
    if not issues and verdict == "fail":
        verdict = "warn"
    if verdict == "pass" and any(i["severity"] == "high" for i in issues):
        verdict = "warn"

    return {
        "verdict": verdict,
        "score": _normalize_score(raw.get("score")),
        "summary": str(raw.get("summary") or "").strip() or EMPTY_SUMMARY,
        "issues": issues,
    }


def _normalize_score(value: object) -> int:
    """
    取 0~100 的整数分值，越界钳制、非数字按 0。

    分值**仅用于展示**，不参与任何判定（判定只看 verdict），
    因此对脏值做宽容处理是安全的。
    """
    try:
        # 模型常把分值写成 "82" 或 82.0，两种都要能收
        score = int(float(value))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0
    return max(0, min(100, score))


def _normalize_issues(raw_issues: object) -> list[dict]:
    """
    归一化问题清单：逐条修正枚举、丢弃无法定位的条目、截断到 ``MAX_ISSUES``。

    丢弃判据是 ``target`` / ``problem`` 为空——**无法定位的条目没有展示价值**，
    而 ``suggestion`` 允许为空（只指出问题、不给建议是合理的）。
    """
    if not isinstance(raw_issues, list):
        return []

    issues: list[dict] = []
    for item in raw_issues:
        if not isinstance(item, dict):
            continue
        target = str(item.get("target") or "").strip()
        problem = str(item.get("problem") or "").strip()
        if not target or not problem:
            continue

        severity = str(item.get("severity") or "").strip().lower()
        category = str(item.get("category") or "").strip().lower()
        issues.append(
            {
                "severity": severity if severity in SEVERITIES else "medium",
                "category": category if category in CATEGORIES else "consistency",
                "target": target,
                "problem": problem,
                "suggestion": str(item.get("suggestion") or "").strip(),
            }
        )
        if len(issues) >= MAX_ISSUES:
            break
    return issues


def content_fingerprint(payload: object) -> str:
    """
    计算待审内容的指纹（UTF-8 JSON 的 SHA-256 hex）。

    ★ 必须对**实际送进审查模型的同一份数据**取指纹：
    审查是「先调 LLM、后落库」的长事务，期间用户可能点了「重新生成」。
    落库前重算一次指纹，不一致即 409 且不写库——
    否则「上一版内容的审查结论配新内容」比没有审查更误导。
    这与「前端按钮 loading」互补：loading 只能防同一按钮连点。

    ``sort_keys=True`` + 紧凑分隔符保证**键序无关**：同一份内容
    经过不同路径（ORM 往返 / 手工拼装）构造出的 dict 得到相同哈希。

    Args:
        payload: 任意可 JSON 序列化的对象（dict / list / str 皆可）。

    Returns:
        64 位十六进制字符串。
    """
    canonical = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
