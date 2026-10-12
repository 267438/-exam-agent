"""既定公开课目录（只读）：读 docs/public-courses/catalog.yaml。

不引入 PyYAML：目录结构封闭（mapping / list / 标量），用最小子集解析。
程序不得回写该文件（ADR D5）。
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from functools import lru_cache

DEFAULT_COURSE_SLUG = "agent-learning"
# agent-learning 既定 4 天 + 按需生成到 Day 25（与现网 TOTAL_DAYS 同口径）
AGENT_GENERATED_TOTAL_DAYS = 25


@dataclass(frozen=True)
class CourseSpec:
    """一门既定公开课的契约。"""

    slug: str
    title: str
    title_pattern: str
    total_days: int
    allow_generated_days: bool
    require_progress_block: bool
    docs_dir: str
    expected_per_day: dict[str, int | None] = field(default_factory=dict)
    content_version: int = 1
    source: str = ""

    def unlock_ceiling(self) -> int:
        """门控上限：允许生成的课沿用 25；既定课写到第几天就学到第几天。"""
        if self.allow_generated_days:
            return AGENT_GENERATED_TOTAL_DAYS
        return self.total_days


class CatalogError(ValueError):
    """目录缺失或 slug 未知。"""


def _repo_root() -> str:
    """backend/app/services/this.py → 仓库根。"""
    return os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "..")
    )


def catalog_yaml_path() -> str:
    """catalog.yaml 的绝对路径。"""
    return os.path.join(_repo_root(), "docs", "public-courses", "catalog.yaml")


def resolve_course_docs_dir(spec: CourseSpec) -> str:
    """把 catalog 里的 docs_dir 解析成绝对路径。"""
    raw = spec.docs_dir
    if os.path.isabs(raw):
        return raw
    return os.path.normpath(os.path.join(_repo_root(), raw))


def _parse_scalar(raw: str):
    text = raw.strip()
    if not text:
        return ""
    if text[0] in "\"'" and text[-1] == text[0] and len(text) >= 2:
        inner = text[1:-1]
        return inner.replace("\\\\", "\\")
    lowered = text.lower()
    if lowered == "true":
        return True
    if lowered == "false":
        return False
    if lowered == "null" or lowered == "~":
        return None
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    return text


def _parse_simple_yaml(text: str) -> dict:
    """解析本仓库 catalog.yaml 用到的 YAML 子集（缩进 2 空格）。"""
    lines: list[tuple[int, str]] = []
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        lines.append((indent, raw.strip()))

    def parse_block(index: int, indent: int):
        mapping: dict = {}
        sequence: list = []
        is_list = False
        while index < len(lines):
            cur_indent, content = lines[index]
            if cur_indent < indent:
                break
            if cur_indent > indent:
                raise CatalogError(f"YAML 缩进异常：{content}")
            if content.startswith("- "):
                is_list = True
                item_raw = content[2:]
                index += 1
                if ":" in item_raw and not item_raw.startswith("{"):
                    key, _, rest = item_raw.partition(":")
                    item: dict = {}
                    rest = rest.strip()
                    if rest:
                        item[key.strip()] = _parse_scalar(rest)
                    if index < len(lines) and lines[index][0] > cur_indent:
                        nested, index = parse_block(index, lines[index][0])
                        if isinstance(nested, dict):
                            item.update(nested)
                        else:
                            raise CatalogError("列表项嵌套必须是 mapping")
                    sequence.append(item)
                else:
                    sequence.append(_parse_scalar(item_raw))
                continue
            key, _, rest = content.partition(":")
            key = key.strip()
            rest = rest.strip()
            index += 1
            if rest:
                mapping[key] = _parse_scalar(rest)
            elif index < len(lines) and lines[index][0] > cur_indent:
                nested, index = parse_block(index, lines[index][0])
                mapping[key] = nested
            else:
                mapping[key] = None
        return (sequence if is_list else mapping), index

    doc, _ = parse_block(0, lines[0][0] if lines else 0)
    if not isinstance(doc, dict):
        raise CatalogError("catalog.yaml 根必须是 mapping")
    return doc


def _spec_from_dict(raw: dict) -> CourseSpec:
    expected = raw.get("expected_per_day") or {}
    if not isinstance(expected, dict):
        expected = {}
    pattern = str(raw.get("title_pattern") or re.escape(str(raw.get("title") or "")))
    return CourseSpec(
        slug=str(raw["slug"]),
        title=str(raw["title"]),
        title_pattern=pattern,
        total_days=int(raw["total_days"]),
        allow_generated_days=bool(raw.get("allow_generated_days", False)),
        require_progress_block=bool(raw.get("require_progress_block", False)),
        docs_dir=str(raw.get("docs_dir") or ""),
        expected_per_day={k: v for k, v in expected.items()},
        content_version=int(raw.get("content_version") or 1),
        source=str(raw.get("source") or ""),
    )


@lru_cache(maxsize=1)
def load_catalog() -> tuple[CourseSpec, ...]:
    """读取并缓存目录。测试里改文件后需 ``load_catalog.cache_clear()``。"""
    path = catalog_yaml_path()
    if not os.path.isfile(path):
        raise CatalogError(f"找不到公开课目录：{path}")
    with open(path, encoding="utf-8") as fh:
        data = _parse_simple_yaml(fh.read())
    courses = data.get("courses") or []
    if not isinstance(courses, list) or not courses:
        raise CatalogError("catalog.yaml 缺少 courses 列表")
    return tuple(_spec_from_dict(item) for item in courses)


def list_courses() -> list[CourseSpec]:
    """全部既定公开课。"""
    return list(load_catalog())


def get_course(slug: str) -> CourseSpec:
    """按 slug 取课；未知则 CatalogError。"""
    key = (slug or "").strip() or DEFAULT_COURSE_SLUG
    for spec in load_catalog():
        if spec.slug == key:
            return spec
    raise CatalogError(f"未知公开课：{key}")


def require_course(slug: str) -> CourseSpec:
    """API 用：未知 slug 原样抛出，由调用方转 404。"""
    return get_course(slug)
