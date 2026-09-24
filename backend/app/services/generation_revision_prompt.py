"""
按审查意见修订：把「当前原文 + 审查结论」渲染成主模型的修订指令（纯函数）。

与审查（generation_review_prompt）刻意分离：审查 prompt 给**第二家模型**、
产出「意见」；本模块把**意见回喂给主模型**、产出「修订后的新稿」。
两者方向相反，混在一个文件里会让人误以为审查模型能改稿。

★ 走主模型的 JSON Output（``response_format=json_object``），因此渲染产物
必须出现 "JSON" 字样并要求只输出一个 JSON 对象（CHG-024 同名约束）。
"""

from __future__ import annotations

import json


def render_revision_instruction(payload: object, review: object) -> str:
    """
    渲染「原文 + 审查意见」的修订 user_prompt，供主模型针对性修订。

    Args:
        payload: 当前生成物原文（大纲 dict / 讲义三件套 dict / Day 的 content_json+quiz dict）。
        review: 审查结论，可为 dict（含 ``issues`` 数组，结构见 generation_review_validation）；
            非 dict 时按空审查处理（渲染为「审查未给出可定位的问题」占位行，不抛异常）。

    Returns:
        可直接作为 ``complete_json(system, user_prompt)`` 的 user_prompt 字符串。

    说明:
        - ``target`` / ``problem`` 为空的条目直接跳过（与 normalize_review 的丢弃判据一致）；
        - ``suggestion`` 为空时只陈述问题，不编造建议；
        - issues 全部无效时给占位行（正常情况下入口已保证非空，这里是防御）。
    """
    issues = review.get("issues") if isinstance(review, dict) else None
    lines: list[str] = []
    seq = 0
    for item in issues or []:
        if not isinstance(item, dict):
            continue
        target = str(item.get("target") or "").strip()
        problem = str(item.get("problem") or "").strip()
        if not target or not problem:
            continue
        seq += 1
        severity = str(item.get("severity") or "medium").strip()
        category = str(item.get("category") or "").strip()
        suggestion = str(item.get("suggestion") or "").strip()
        head = f"{seq}. [{severity}" + (f"/{category}" if category else "") + f"] {target}：{problem}"
        lines.append(head + (f" → 建议：{suggestion}" if suggestion else ""))
    body = "\n".join(lines) or "（审查未给出可定位的问题）"
    original = json.dumps(payload, ensure_ascii=False, indent=2, default=str)
    return (
        "下面是已生成内容的原文（JSON）：\n\n"
        f"{original}\n\n"
        "另一家审查模型对这份内容指出了以下问题：\n\n"
        f"{body}\n\n"
        "请针对上述问题修订这份内容，并输出修订后的**完整新稿**。\n"
        "修订纪律（必须遵守）：\n"
        "1. 只修改被明确指出的问题点；未被提及的部分一律保持原样、原文照搬。\n"
        "2. 保持原 JSON 结构不变：字段名、数组长度约束（天数 / 知识点数 / 题目数）不得改变。\n"
        "   讲义的 `quiz` 与 `quiz_spares` 都必须恰好 3 题；原文若没有备用题，按系统要求补齐，并与在用题按题号对齐。\n"
        "3. 不要新增或删除天、知识点或小测题目（除非问题明确要求）。\n"
        "4. 只输出一个 JSON 对象（可包在 ```json 代码块中），不要输出任何解释性文字。\n"
    )
