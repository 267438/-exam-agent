"""
大模型学习解析器单元测试。

运行：
    cd backend && python -m pytest tests/test_ai_learning_parser.py -v
或直接运行（无需 pytest）：
    cd backend && python tests/test_ai_learning_parser.py
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.ai_learning_parser import (
    heading_offsets,
    parse_markdown,
)

# tokenize_zh 属于检索层，这里只测解析
from app.services.retriever import tokenize_zh

# ==================== 测试用最小样本 ====================

SAMPLE_DAY = """# 大模型 Agent 学习路线 — 第 9 天

## 一、学习进度回顾

**当前进度**：Day 8 已完成。

## 二、今日 3 个知识点（Day 9）

### 知识点 1：MCP 协议

#### 概念解释

MCP 是标准化协议。

#### Java 工程中的应用场景

```java
public class McpClient {
    public void call() {
        while (true) {  // 注意这里
            break;
        }
    }
}
```

#### 常见面试题

> **Q：MCP 与 Function Calling 的区别？**

**参考答案**：MCP 是协议，Function Calling 是能力。

### 知识点 2：工具调用安全

#### 概念解释

Schema 验证与权限分级。

## 三、动手练习（20-40 分钟）

### 练习目标：实现一个 MCP 客户端

写代码。

## 四、小测验（3 题）

### 题目 1

以下哪个说法正确？

A. MCP 是私有协议
B. MCP 是标准化协议
C. MCP 只支持 Java
D. MCP 不需要 Schema

### 题目 2

简述权限分级。

## 五、学习策略说明

- **3 题全对**：进入 Day 10

## 六、学习进度记录

```
【学习进度记录】
当前天数：Day 9 / 25
今日日期：2026-09-09
学习主题：MCP 协议 + 工具调用安全
掌握状态：待评估

已学知识点：
- [x] Day 9: MCP 协议
- [x] Day 9: 工具调用安全

薄弱点记录：
- Day 8 题1（错误）：Schema 校验不能只靠 LLM 自觉

待学路线：
- [ ] Day 10: 工具调用安全进阶
```
"""

SAMPLE_LOG = """# 2026-09-09 工作日志

## Agent 学习教练自动化 — Day 9
- Day 8 小测成绩：3/3
- 距上次学习（9月1日）隔8天，遗忘风险中
- 学习者明确要求：学完 Day 9 之后再开启 Day 10（不要提前推进）
"""

SAMPLE_WITH_FENCE_HEADING = """# 大模型 Agent 学习路线 — 第 5 天

## 四、小测验（3 题）

### 题目 1

看下面这段代码，问题在哪？

```java
// ### 这不是标题，只是代码里的注释
public class A {
    void run() {
        // ### 知识点 99：伪造的标题
    }
}
```

### 题目 2

真题目 2。

## 五、学习策略说明

略。
"""


# ==================== 测试用例 ====================


def test_heading_offsets_skips_code_fences() -> None:
    """标题扫描必须跳过代码围栏，否则题目内嵌的 java 代码会破坏切分。"""
    lines = SAMPLE_WITH_FENCE_HEADING.splitlines()
    heads = heading_offsets(lines)
    texts = [t for _ln, _lv, t in heads]
    assert not any("知识点 99" in t for t in texts), f"代码块内的伪标题被误识别: {texts}"
    assert any("题目 1" in t for t in texts)
    assert any("题目 2" in t for t in texts)


def test_day_parsing_counts() -> None:
    """Day 文档的块类型与数量。"""
    doc = parse_markdown(SAMPLE_DAY, "day09.md")
    assert doc.day == 9
    counts: dict[str, int] = {}
    for ch in doc.chunks:
        counts[ch.section_type] = counts.get(ch.section_type, 0) + 1
    assert counts["knowledge"] == 2, f"知识点数量错误: {counts}"
    assert counts["question"] == 2, f"题目数量错误: {counts}"
    assert counts["exercise"] == 1, f"练习数量错误: {counts}"
    assert counts["strategy"] == 1, f"策略章节数量错误: {counts}"


def test_knowledge_chunk_sub_types() -> None:
    """知识点块的 sub_types 应包含全部子锚点，而不是只有第一个。"""
    doc = parse_markdown(SAMPLE_DAY, "day09.md")
    kp1 = next(c for c in doc.chunks if c.anchor == "day09:knowledge:1")
    assert "concept" in kp1.sub_types
    assert "scenario" in kp1.sub_types
    assert "interview" in kp1.sub_types, f"漏掉面试题锚点: {kp1.sub_types}"
    assert kp1.java_code, "应抽取到 java 代码块"
    assert "MCP" in kp1.title


def test_question_options_extracted() -> None:
    """选择题选项应被结构化抽取。"""
    doc = parse_markdown(SAMPLE_DAY, "day09.md")
    q1 = next(c for c in doc.chunks if c.anchor == "day09:question:1")
    assert [o["key"] for o in q1.options] == ["A", "B", "C", "D"]
    assert "标准化协议" in q1.options[1]["text"]


def test_progress_block_fields() -> None:
    """进度记录块应解析出日期、主题、已学点与薄弱点。"""
    doc = parse_markdown(SAMPLE_DAY, "day09.md")
    p = doc.progress
    assert p is not None, "未解析到进度记录"
    assert p.study_date == "2026-09-09"
    assert "MCP" in p.topic
    assert len(p.learned_points) == 2
    assert len(p.weak_points) == 1
    assert "Schema 校验" in p.weak_points[0]
    assert any("Day 10" in r for r in p.pending_route)


def test_pacing_gate_from_log_overrides() -> None:
    """教练日志中的显式约定应作为节奏门控上限。"""
    doc = parse_markdown(SAMPLE_LOG, "log.md")
    assert doc.day == 0
    assert doc.no_advance_after_day == 9, f"门控上限错误: {doc.no_advance_after_day}"


def test_log_hints_parsed() -> None:
    """教练日志应解析出小测成绩。"""
    doc = parse_markdown(SAMPLE_LOG, "log.md")
    assert doc.log_hints.get(8, {}).get("quiz_score") == 3.0
    assert doc.log_hints.get(8, {}).get("quiz_total") == 3


def test_anchor_stability() -> None:
    """同一文档重复解析必须得到完全相同的 anchor 集合（幂等的前提）。"""
    a = {c.anchor for c in parse_markdown(SAMPLE_DAY, "day09.md").chunks}
    b = {c.anchor for c in parse_markdown(SAMPLE_DAY, "day09.md").chunks}
    assert a == b
    assert len(a) == len(parse_markdown(SAMPLE_DAY, "day09.md").chunks), "anchor 出现重复"


def test_tokenize_zh_bigram_and_ascii() -> None:
    """中文分词应产出单字 + bigram，ASCII 词保持完整并小写。"""
    tokens = tokenize_zh("HNSW 与向量检索")
    assert "hnsw" in tokens
    assert "向" in tokens and "量" in tokens
    assert "向量" in tokens, f"缺少 bigram: {tokens}"
    assert "检索" in tokens


def test_tokenize_empty() -> None:
    """空输入不应抛异常，且返回占位 token 避免除零。"""
    assert tokenize_zh("") == []
    assert tokenize_zh("!!!") == ["\u200b"]


def test_review_and_alt_headings_detected() -> None:
    """「复习 N：」与「速查卡」都应识别为 review，并标记为薄弱点。"""
    text = (
        "# 大模型 Agent 学习路线 — 第 3 天\n\n"
        "## 二、间隔复习\n\n"
        "### 复习 1：Few-shot 示例选择策略（Day 1 内容）\n\n内容 A\n\n"
        "### Day 3 速查卡（30 秒自检，遗忘风险中）\n\n内容 B\n\n"
        "## 六、学习进度记录\n\n```\n【学习进度记录】\n当前天数：Day 3 / 25\n```\n"
    )
    doc = parse_markdown(text, "day03.md")
    reviews = [c for c in doc.chunks if c.section_type == "review"]
    assert len(reviews) == 2, f"复习块数量错误: {[c.anchor for c in reviews]}"
    assert all(c.is_weak for c in reviews), "复习块应默认标记为薄弱点"
    assert {c.anchor for c in reviews} == {"day03:review:1", "day03:review:checkcard"}


def test_real_docs_parse_without_loss() -> None:
    """真实笔记文件必须完整解析（这是 P0 的验收项 A1）。"""
    import glob

    docs_dir = os.path.normpath(
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "..", "docs", "ai-learning")
    )
    if not os.path.isdir(docs_dir):
        return  # 目录不存在时跳过（例如独立部署）

    total = 0
    by_day: dict[int, dict[str, int]] = {}
    for path in glob.glob(os.path.join(docs_dir, "*.md")):
        with open(path, encoding="utf-8") as fh:
            doc = parse_markdown(fh.read(), os.path.basename(path))
        total += len(doc.chunks)
        if doc.day:
            counts: dict[str, int] = {}
            for ch in doc.chunks:
                counts[ch.section_type] = counts.get(ch.section_type, 0) + 1
            by_day[doc.day] = counts

    # 每天 3 个知识点 / 3 道题 / 1 个练习 / 1 个策略 —— 缺一即为丢块
    assert set(by_day) == set(range(1, 26)), f"应连续覆盖 Day 1–25，实际 {sorted(by_day)}"
    for day, counts in by_day.items():
        assert counts.get("knowledge") == 3, f"Day{day} 知识点数错误: {counts}"
        assert counts.get("question") == 3, f"Day{day} 题目数错误: {counts}"
        assert counts.get("exercise") == 1, f"Day{day} 练习数错误: {counts}"
        assert counts.get("strategy") == 1, f"Day{day} 策略数错误: {counts}"
    assert total == 226, f"总块数应为 226，实际 {total}"


def _run_all() -> int:
    """不依赖 pytest 的简易运行器。"""
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failed = 0
    for fn in tests:
        try:
            fn()
            print(f"[PASS] {fn.__name__}")
        except AssertionError as exc:
            failed += 1
            print(f"[FAIL] {fn.__name__}: {exc}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"[ERROR] {fn.__name__}: {type(exc).__name__}: {exc}")
    print(f"\n{len(tests) - failed}/{len(tests)} 通过")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(_run_all())
