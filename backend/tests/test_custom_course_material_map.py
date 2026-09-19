"""
自定义课程「资料块索引（资料地图）」纯函数单元测试（不连库、不调 LLM）。

运行：
    cd backend && python tests/test_custom_course_material_map.py
"""

from __future__ import annotations

import os
import sys

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_DIR)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

from app.services.custom_course_material_map import (  # noqa: E402
    build_material_index,
    format_mapped_block,
    sort_material_blocks,
)

FAILURES: list[str] = []


def check(label: str, actual, expected) -> None:
    ok = actual == expected
    print(f"{'PASS' if ok else 'FAIL'} | {label}: {actual!r} (期望 {expected!r})")
    if not ok:
        FAILURES.append(label)


def check_true(label: str, condition: bool, hint: str = "") -> None:
    print(f"{'PASS' if condition else 'FAIL'} | {label}{(' — ' + hint) if hint else ''}")
    if not condition:
        FAILURES.append(label)


def block(anchor: str, title: str, content: str) -> dict:
    return {"anchor": anchor, "title": title, "seq": 1, "content": content}


def main() -> int:
    # 1. 常规：索引行含 anchor / title / preview，节选独立成段
    text, refs = build_material_index(
        [
            block("material:1:1", "集合概述", "内容甲" * 3),
            block("material:1:2", "泛型", "内容乙"),
        ],
        head_excerpt="开头原文",
    )
    check("1.1 合法 refs 全集", refs, {"material:1:1", "material:1:2"})
    check_true("1.2 索引行含锚点与标题", "[material:1:1] 集合概述 |" in text)
    check_true("1.3 预览为空白折叠后的内容", "[material:1:2] 泛型 | 内容乙" in text)
    check_true("1.4 节选独立成段", "【资料开头节选】\n开头原文" in text)

    # 2. 预览截断到 preview_chars（默认 80）
    text, _ = build_material_index([block("material:1:1", "t", "A" * 300)])
    check_true("2.1 预览保留前 80", "| " + "A" * 80 in text)
    check_true("2.2 预览不超过 80", "A" * 81 not in text)

    # 3. 超预算：无标题块预览压到紧凑值（默认 40）
    plain = [block(f"material:1:{i}", f"笔记 · 第 {i} 段", "B" * 200) for i in (1, 2, 3)]
    text, refs = build_material_index(plain, budget=280, head_excerpt="")
    check("3.1 压缩后全部块仍在", refs, {"material:1:1", "material:1:2", "material:1:3"})
    check_true("3.2 无标题块预览压到 40", "B" * 40 in text and "B" * 41 not in text)

    # 4. 仍超预算：从末尾整行丢弃，被丢的 anchor 不进 valid_refs
    text, refs = build_material_index(plain, budget=80, head_excerpt="")
    check("4.1 只保留首块", refs, {"material:1:1"})
    check_true("4.2 被丢块不出现在文本", "material:1:2" not in text and "material:1:3" not in text)

    # 5. 空输入
    check("5.1 空块空节选 → 空文本", build_material_index([]), ("", set()))
    check("5.2 空块空节选（显式）", build_material_index([], head_excerpt=""), ("", set()))

    # 6. 节选按 head_chars 截断（默认 2000）
    head = "".join(str(i % 10) for i in range(5000))
    text, _ = build_material_index([], head_excerpt=head)
    check_true("6.1 节选保留前 2000", head[:2000] in text)
    check_true("6.2 节选截断到 2000", head[:2001] not in text)
    check_true("6.3 节选段有标题", text.startswith("【资料开头节选】\n"))

    # 7. 无 anchor 的块被丢弃
    _, refs = build_material_index(
        [block("", "空锚点", "x"), block("material:1:1", "有锚点", "y")]
    )
    check("7.1 无锚点块不产生 ref", refs, {"material:1:1"})

    # 8. 乱序块按 material_id / seq 排序后再丢尾
    shuffled = [
        block("material:2:1", "笔记 · 第 1 段", "B" * 200),
        block("material:1:2", "笔记 · 第 2 段", "A" * 200),
        block("material:1:1", "笔记 · 第 1 段", "C" * 200),
    ]
    ordered = sort_material_blocks(shuffled)
    check(
        "8.1 排序为资料1再资料2",
        [b["anchor"] for b in ordered],
        ["material:1:1", "material:1:2", "material:2:1"],
    )
    text, refs = build_material_index(shuffled, budget=80, head_excerpt="")
    check("8.2 超预算保留阅读顺序开头", refs, {"material:1:1"})
    check_true("8.3 被丢的是后面的资料", "material:2:1" not in text)

    # 9. 讲义映射块带锚点标题
    labeled = format_mapped_block("material:1:3", "集合概述", "内容甲")
    check("9.1 映射块格式", labeled, "[material:1:3] 集合概述\n内容甲")

    # 10. 大资料：索引受预算约束，开头块仍在合法集合
    huge = [block(f"material:1:{i}", f"笔记 · 第 {i} 段", "正文" * 80) for i in range(1, 201)]
    text, refs = build_material_index(huge, head_excerpt="")
    check_true("10.1 大资料索引不超过预算", len(text) <= 12_000)
    check_true("10.2 开头块仍合法", "material:1:1" in refs)
    check_true("10.3 末尾块被丢弃", "material:1:200" not in refs)
    check_true("10.4 合法集合小于全量", len(refs) < 200)

    print()
    if FAILURES:
        print(f"❌ {len(FAILURES)} 项失败: {FAILURES}")
        return 1
    print("[OK] 全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
