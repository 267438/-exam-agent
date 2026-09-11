"""
大模型学习检索器单元测试。

运行：
    cd backend && python -m pytest tests/test_retriever.py -v
或直接运行（无需 pytest，需已执行 ingest）：
    cd backend && python -m scripts.ingest_ai_learning && python tests/test_retriever.py
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.retriever import (
    COVERAGE_FLOOR,
    SECTION_WEIGHT,
    SEARCHABLE_SECTIONS,
    _BM25Index,
    _truncate,
    tokenize_zh,
)

# ==================== 纯函数测试（不依赖数据库） ====================


def test_bm25_ranks_term_match_higher() -> None:
    """含查询词的文档应比不含的得分高。"""
    corpus = [
        tokenize_zh("HNSW 是一种分层可导航小世界图索引"),
        tokenize_zh("temperature 控制输出随机性"),
    ]
    idx = _BM25Index(corpus)
    scores = idx.scores(tokenize_zh("HNSW"))
    assert scores[0] > scores[1], f"BM25 排序错误: {scores}"
    assert scores[1] == 0.0


def test_bm25_idf_downweights_common_terms() -> None:
    """在所有文档中都出现的词，IDF 应显著低于只在一篇中出现的稀有词。"""
    corpus = [tokenize_zh(f"Agent 的知识点 {i}") for i in range(5)]
    idx = _BM25Index(corpus)
    common = idx.idf["agent"]   # 5/5 文档出现
    rare = idx.idf["0"]         # 1/5 文档出现
    assert common < rare, f"IDF 未体现稀有度: common={common}, rare={rare}"
    assert common < 0.2, f"全量出现词的 IDF 应接近下限: {common}"


def test_coverage_zero_when_no_terms_match() -> None:
    """完全不相关的查询，覆盖率应为 0。"""
    idx = _BM25Index([tokenize_zh("HNSW 索引"), tokenize_zh("温度参数")])
    cov = idx.coverage(tokenize_zh("完全无关的词汇组合"))
    assert all(c == 0.0 for c in cov), f"覆盖率应为 0: {cov}"


def test_coverage_full_when_all_terms_match() -> None:
    """查询词全部命中时覆盖率为 1。"""
    idx = _BM25Index([tokenize_zh("HNSW 索引结构")])
    cov = idx.coverage(tokenize_zh("HNSW 索引"))
    assert cov[0] == 1.0, f"覆盖率应为 1: {cov}"


def test_coverage_floor_in_range() -> None:
    """覆盖率下限必须落在 (0, 1)，否则会彻底排除候选或失去修正意义。"""
    assert 0.0 < COVERAGE_FLOOR < 1.0


def test_empty_index_scores() -> None:
    """空索引不应抛异常。"""
    idx = _BM25Index([])
    assert idx.scores(tokenize_zh("任意查询")) == []
    assert idx.coverage(tokenize_zh("任意查询")) == []


def test_truncate_short_content_untouched() -> None:
    """未超限的内容不应被改动。"""
    text = "短内容"
    out, truncated = _truncate(text, 100)
    assert out == text
    assert truncated is False


def test_truncate_keeps_interview_section() -> None:
    """
    当「常见面试题」标题落在限额之内时，截断必须保留该段并丢弃中间内容。

    注意：这是有前提的——若面试题段位于限额之后，它不可能被保留，
    截断标记会明确告知内容不完整（见 test_truncate_marks_when_section_too_far）。
    """
    head = "#### 概念解释\n\n" + ("概念内容。" * 10)          # 61 字符
    middle = "#### Java 工程中的应用场景\n\n" + ("代码说明。" * 200)  # 1020 字符
    interview = "#### 常见面试题\n\n> **Q：核心问题？**\n\n**参考答案**：关键结论在此。"
    content = head + "\n\n" + middle + "\n\n" + interview   # 1128 字符
    # limit 需满足：heading_idx(1085) < limit < len(content)(1128)
    limit = 1100

    heading_idx = content.find("#### 常见面试题")
    assert heading_idx < limit, f"测试样本前提不成立: heading@{heading_idx} >= {limit}"
    assert len(content) > limit, f"测试样本必须超长才能触发截断: {len(content)} <= {limit}"

    out, truncated = _truncate(content, limit)
    assert truncated is True
    assert "常见面试题" in out, "截断后丢失了面试题段"
    assert "关键结论在此" in out, "截断后丢失了面试题答案"
    # 中间段应被截断丢弃，而不是把面试题段挤掉
    assert middle not in out, "中间段未被截断"
    assert len(out) < len(content), "截断后长度未减少"
    assert len(out) <= limit + 200, f"截断结果超预算过多: {len(out)} > {limit}+200"


def test_truncate_marks_when_section_too_far() -> None:
    """面试题段位于限额之后时，应截断并明确留下不完整标记。"""
    content = "#### 概念解释\n\n" + ("概念内容。" * 300) + "\n\n#### 常见面试题\n\n答案"
    limit = 400
    out, truncated = _truncate(content, limit)
    assert truncated is True
    assert out.endswith("…（本段因长度限制已截断）")
    assert len(out) <= limit + 200


def test_truncate_cuts_at_paragraph_boundary() -> None:
    """截断应在段落或句读边界收尾，不截出半句话。"""
    content = "\n\n".join(f"第{i}段内容。" * 20 for i in range(50))
    out, truncated = _truncate(content, 300)
    assert truncated is True
    assert out.rstrip().endswith("…（本段因长度限制已截断）")
    assert len(out) < len(content)


def test_section_weight_question_lower_than_knowledge() -> None:
    """题目块用于出题，权重应低于知识点块。"""
    assert SECTION_WEIGHT["knowledge"] > SECTION_WEIGHT["question"]
    assert SECTION_WEIGHT["review"] >= SECTION_WEIGHT["knowledge"]


def test_question_not_searchable_for_qa() -> None:
    """小测题目不参与问答检索（避免把题干当知识答出去）。"""
    assert "question" not in SEARCHABLE_SECTIONS
    assert "knowledge" in SEARCHABLE_SECTIONS


# ==================== 集成测试（依赖已入库数据） ====================


def test_search_raw_bm25_directly() -> None:
    """不经过应用层的 BM25 直接检索，避免误报为应用层 bug。"""
    docs = [
        "HNSW 是一种基于分层可导航小世界图的 ANN 索引，查询复杂度对数级",
        "temperature 控制输出随机性，推理场景应设 0~0.3",
        "ToolRegistry 用注解注册工具，工具数量建议控制在 10-15 个",
    ]
    corpus = [tokenize_zh(d) for d in docs]
    idx = _BM25Index(corpus)
    scores = idx.scores(tokenize_zh("HNSW 和 IVF 区别"))
    assert scores.index(max(scores)) == 0, f"应命中第 1 篇: {scores}"


def _run_all() -> int:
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
