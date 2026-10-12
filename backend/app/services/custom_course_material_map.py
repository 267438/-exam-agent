"""
自定义课程：资料块索引（「资料地图」）构建。

规格：``docs/specs/2026-09-17-custom-course-material-map-design.md`` §3.1。

大纲阶段不再把资料**顺序截断**塞给模型，而是注入：
1. **块索引**：每块一行 ``[anchor] title | preview``，让模型掌握资料全貌；
2. **开头节选**：第一份资料开头的原文，供模型贴合措辞与详略风格。

模型在大纲里回填 ``days[].material_refs``（只允许引用索引中出现过的 anchor），
讲义阶段据此「按图索骥」精确取块。

纯函数、无 DB 依赖，便于脱库单测。
"""

from __future__ import annotations

import re

from app.services.custom_course_constants import (
    MATERIAL_HEAD_EXCERPT,
    MATERIAL_INDEX_BUDGET,
    MATERIAL_PREVIEW_CHARS,
    MATERIAL_PREVIEW_COMPACT_CHARS,
)

# 无标题块的标题形如「{资料名} · 第 N 段」（见 custom_course_chunker.chunk_material）
_TITLE_FALLBACK_RE = re.compile(r"· 第 \d+ 段$")
_WHITESPACE_RE = re.compile(r"\s+")
_MATERIAL_ANCHOR_RE = re.compile(r"^material:(\d+):(\d+)$")


def _collapse(text: str) -> str:
    """把任意空白折叠成单个空格并去首尾，便于做单行预览。"""
    return _WHITESPACE_RE.sub(" ", text or "").strip()


def _preview(content: str, limit: int) -> str:
    """单行预览：空白折叠后取前 ``limit`` 字符。"""
    return _collapse(content)[:limit]


def _build_lines(
    blocks: list[dict], *, titled_preview: int, plain_preview: int
) -> list[tuple[str, str]]:
    """产出 ``(anchor, 索引行)``；无 anchor 的块丢弃。"""
    lines: list[tuple[str, str]] = []
    for b in blocks or []:
        anchor = str(b.get("anchor") or "").strip()
        if not anchor:
            continue
        title = str(b.get("title") or "").strip()
        limit = plain_preview if _TITLE_FALLBACK_RE.search(title) else titled_preview
        preview = _preview(str(b.get("content") or ""), limit)
        lines.append((anchor, f"[{anchor}] {title} | {preview}"))
    return lines


def _too_long(texts: list[str], budget: int) -> bool:
    return len("\n".join(texts)) > budget


def sort_material_blocks(blocks: list[dict]) -> list[dict]:
    """按 ``material:{id}:{seq}`` 排成资料顺序；无法解析的锚点排到最后。"""

    def key(block: dict) -> tuple[int, int]:
        match = _MATERIAL_ANCHOR_RE.match(str(block.get("anchor") or "").strip())
        if match:
            return (int(match.group(1)), int(match.group(2)))
        try:
            seq = int(block.get("seq") or 0)
        except (TypeError, ValueError):
            seq = 0
        return (10**9, seq)

    return sorted(blocks or [], key=key)


def format_mapped_block(anchor: str, title: str, content: str) -> str:
    """讲义注入用：块原文前带锚点与标题，让模型知道出处。"""
    header = f"[{anchor}] {title}".strip()
    body = (content or "").strip()
    if not body:
        return header
    return f"{header}\n{body}"


def build_material_index(
    blocks: list[dict],
    *,
    head_excerpt: str = "",
    budget: int = MATERIAL_INDEX_BUDGET,
    head_chars: int = MATERIAL_HEAD_EXCERPT,
    preview_chars: int = MATERIAL_PREVIEW_CHARS,
    compact_preview_chars: int = MATERIAL_PREVIEW_COMPACT_CHARS,
) -> tuple[str, set[str]]:
    """
    构建注入大纲 prompt 的「块索引 + 开头节选」。

    Args:
        blocks: 每项含 ``anchor`` / ``title`` / ``seq`` / ``content``（来自已落库 chunk）。
        head_excerpt: 第一份资料的原文（内部去空白后按 ``head_chars`` 截断）。

    Returns:
        ``(注入文本, 合法 ref 集合)``。文本为空表示无资料；被预算丢弃的块**不**进合法集合。
    """
    ordered = sort_material_blocks(blocks)
    lines = _build_lines(
        ordered, titled_preview=preview_chars, plain_preview=preview_chars
    )

    if _too_long([text for _, text in lines], budget):
        # 先压缩无标题块的预览，再不够就从**末尾**整行丢弃（开头资料优先可见）
        lines = _build_lines(
            ordered, titled_preview=preview_chars, plain_preview=compact_preview_chars
        )
        while lines and _too_long([text for _, text in lines], budget):
            lines.pop()

    valid_refs = {anchor for anchor, _ in lines}
    index_text = "\n".join(text for _, text in lines)

    head = (head_excerpt or "").strip()[:head_chars]

    parts: list[str] = []
    if index_text:
        parts.append(index_text)
    if head:
        parts.append("【资料开头节选】\n" + head)
    return "\n\n".join(parts), valid_refs
