"""
自定义课程切块：把资料原文与讲义 Markdown 切成可检索的 chunk。

切块规则（规格 §4.3 / 计划任务 3）：
- 资料：有 ``##`` / ``###`` 标题按标题切；否则按空行分段后打包成
  目标 500–800 字的窗口，保证单块不超过 MAX_WINDOW（超长段落硬切）。
- 讲义：按 ``##`` / ``###`` 切知识点；标题含「动手练习」归 exercise；
  每道小测单独成卡，**正文只含题干与选项、绝不含答案**。
"""

from __future__ import annotations

import re

# 资料 / 讲义里作为切分依据的二级、三级标题
_HEADING_RE = re.compile(r"^(#{2,3})\s+(.+?)\s*$", re.MULTILINE)

# 无标题长文的打包窗口
_MIN_WINDOW = 500
_MAX_WINDOW = 800


def _pack_paragraphs(text: str) -> list[str]:
    """
    把无标题长文按空行分段并贪心打包成 ≤ MAX_WINDOW 的块。

    超长段落先硬切成 ≤ MAX_WINDOW 的片段，保证「单块不会超过上限」。
    """
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]

    pieces: list[str] = []
    for para in paragraphs:
        if len(para) <= _MAX_WINDOW:
            pieces.append(para)
            continue
        for i in range(0, len(para), _MAX_WINDOW):
            pieces.append(para[i : i + _MAX_WINDOW])

    blocks: list[str] = []
    buf = ""
    for piece in pieces:
        if buf and len(buf) + 2 + len(piece) > _MAX_WINDOW:
            blocks.append(buf)
            buf = piece
        else:
            buf = f"{buf}\n\n{piece}" if buf else piece
    if buf:
        blocks.append(buf)
    return blocks


def chunk_material(name: str, text: str) -> list[dict]:
    """
    切分一份用户资料。

    返回 ``list[dict]``，每条含 ``origin="material"`` / ``day=None`` /
    ``section_type="material"`` / ``seq`` / ``title`` / ``content``。
    锚点 ``material:{material_id}:{seq}`` 由 service 在拿到 material.id 后补写。
    """
    cleaned = (text or "").strip()
    if not cleaned:
        return []

    matches = list(_HEADING_RE.finditer(cleaned))
    blocks: list[tuple[str, str]] = []

    if matches:
        first = matches[0].start()
        if cleaned[:first].strip():
            blocks.append(("", cleaned[:first].strip()))
        for i, m in enumerate(matches):
            start = m.start()
            end = matches[i + 1].start() if i + 1 < len(matches) else len(cleaned)
            blocks.append((m.group(2).strip(), cleaned[start:end].strip()))
    else:
        for packed in _pack_paragraphs(cleaned):
            blocks.append(("", packed))

    out: list[dict] = []
    for seq, (title, content) in enumerate(blocks, start=1):
        out.append(
            {
                "origin": "material",
                "day": None,
                "section_type": "material",
                "seq": seq,
                "title": title or f"{name} · 第 {seq} 段",
                "content": content,
            }
        )
    return out


def chunk_lesson(day: int, markdown: str, quiz: list[dict]) -> list[dict]:
    """
    切分某天讲义与小测。

    - 知识块：``section_type="knowledge"``，``anchor=day{N}:knowledge:{seq}``
    - 练习块：标题含「动手练习」→ ``exercise``，``anchor=day{N}:exercise:{seq}``
    - 小测题：``section_type="question"``，正文只含题干 + 选项，锚点
      ``day{N}:question:{seq}``（入库但不参与问答检索）
    """
    md = (markdown or "").strip()
    sections: list[tuple[str, str, str]] = []

    matches = list(_HEADING_RE.finditer(md))
    if not matches:
        if md:
            sections.append((f"Day {day} 知识点", md, "knowledge"))
    else:
        first = matches[0].start()
        if md[:first].strip():
            sections.append(("概览", md[:first].strip(), "knowledge"))
        for i, m in enumerate(matches):
            start = m.start()
            end = matches[i + 1].start() if i + 1 < len(matches) else len(md)
            title = m.group(2).strip()
            stype = "exercise" if "动手练习" in title else "knowledge"
            sections.append((title, md[start:end].strip(), stype))

    out: list[dict] = []
    k_seq = 0
    e_seq = 0
    for title, content, stype in sections:
        if stype == "exercise":
            e_seq += 1
            anchor = f"day{day}:exercise:{e_seq}"
        else:
            k_seq += 1
            anchor = f"day{day}:knowledge:{k_seq}"
        out.append(
            {
                "origin": "lesson",
                "day": day,
                "section_type": stype,
                "seq": k_seq if stype == "knowledge" else e_seq,
                "title": title,
                "content": content,
                "anchor": anchor,
            }
        )

    # 小测题：正文只含题干 + 选项，绝不写入 answer / explanation
    for i, q in enumerate(quiz or [], start=1):
        question = str(q.get("question") or "").strip()
        lines = [question] if question else []
        for opt in q.get("options") or []:
            lines.append(f"{opt.get('key', '')}. {opt.get('text', '')}")
        out.append(
            {
                "origin": "lesson",
                "day": day,
                "section_type": "question",
                "seq": i,
                "title": f"第 {i} 题",
                "content": "\n".join(lines).strip(),
                "anchor": f"day{day}:question:{i}",
            }
        )
    return out
