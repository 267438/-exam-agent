"""
大模型学习知识检索：中文 BM25 + 结构先验加权。

设计要点（对齐实施方案 5.3 / 5.4）：
- 中文无空格，标准 BM25 的按空格切分会退化为整段匹配，因此用「CJK 单字 + bigram」
  自建分词，ASCII 按 \\w+ 切分。bigram 让「向量检索」「余弦相似度」这类术语可精确命中，
  单字兜底召回。
- 单一 BM25 分数不足以保证质量，叠加结构先验做重排：
      final = bm25 * section_weight * sub_type_weight * recency_weight
- 检索层自带实现，不依赖第三方包（离线可用）。`rank_bm25` 并非必需——
  它同样需要外部传入已分词的语料，无法省掉自建分词这一步。
- 接口固定为 search(query, top_k) -> list[RetrievedChunk]，
  后续切换向量检索时只需替换实现，调用方不变。

★ 多用户隔离（CHG-010 / 方案 L1）——本模块最关键的约束
------------------------------------------------------------
索引缓存**按用户分桶**：每个用户一份索引 = 公共课程卡 ∪ 该用户私有卡。

为什么不能做成「公共桶 + 用户桶」两个索引再合并排序：
    BM25 的 idf 是**相对于各自语料**计算的，两个独立索引的分数**不可比**。
    按 raw 分数混排会让公共卡与私有卡系统性偏斜（语料越小，idf 越极端）。
    因此必须把「公共 ∪ 私有」放进**同一个语料**里算 idf。

缓存失效判据必须能反映「该用户可见集合」的变化：
    旧实现只看全表 chunk 总行数，与用户无关。一旦按用户过滤，
    A 构建索引后 B 会因行数未变而命中 A 的索引 → A 的私有资料被注入 B 的 prompt。
    新实现按用户分桶，且签名包含 (公共卡版本, 该用户私有卡版本, 该用户 review 版本)。
"""

from __future__ import annotations

import logging
import math
import re
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.ai_learning import (
    DEFAULT_COURSE_SLUG,
    PUBLIC_OWNER,
    AiLearningChunk,
    AiLearningReview,
)
from app.repositories.ai_learning_repository import current_course_content_filter

logger = logging.getLogger(__name__)

# BM25 参数（面向中文短块的常用取值）
BM25_K1 = 1.5
BM25_B = 0.75

# 参与问答检索的块类型（question 用于出题，不参与问答；route/strategy 为元信息）
SEARCHABLE_SECTIONS = ("knowledge", "review", "exercise")

# 结构先验权重：块类型
SECTION_WEIGHT = {
    "knowledge": 1.0,
    "review": 1.1,   # 复习卡 = 教练判定的高遗忘风险点，优先
    "exercise": 0.4,
    "question": 0.2,
    "strategy": 0.1,
    "route": 0.1,
}

# 结构先验权重：子类型锚点（取块内命中的最高值）
SUB_TYPE_WEIGHT = {
    "interview": 1.3,  # 面试题即用户真实提问形态
    "terms": 1.2,      # 关键术语 = 术语密集段
    "concept": 1.0,
    "scenario": 0.9,
    "tool": 0.8,
}
DEFAULT_SUB_TYPE_WEIGHT = 1.0

# 查询词覆盖率修正的下限（见 _BM25Index.coverage）。
# 取 0.6 的含义：完全无覆盖的块权重降至 0.6 倍，仍保留被召回的可能，
# 避免因分词粒度问题把正确答案彻底排除。
COVERAGE_FLOOR = 0.6

# 完整性标记：截断后追加，提示调用方（及 LLM）内容不完整
TRUNCATE_MARK = "\n\n…（本段因长度限制已截断）"

# 截断时优先保留的段落锚点：面试题最贴合用户真实提问形态
INTERVIEW_HEADING = "#### 常见面试题"

_TOKEN_RE = re.compile(r"[\u4e00-\u9fff]+|[a-zA-Z0-9_]+")


@dataclass
class RetrievedChunk:
    """检索结果。"""

    chunk_id: int
    day: int
    section_type: str
    sub_types: list[str]
    title: str
    content: str
    anchor: str
    source_file: str
    is_weak: bool
    score: float
    char_count: int
    truncated: bool = False
    score_parts: dict[str, float] = field(default_factory=dict)
    # 所有者：PUBLIC_OWNER 或用户名（便于调用方区分公共/私有来源）
    owner_user_id: str = PUBLIC_OWNER
    # is_weak 的来源拆分（见 L2）：课程「复习块」标记 / 用户薄弱点
    weak_from: list[str] = field(default_factory=list)

    @property
    def citation(self) -> str:
        """来源标注，如「Day 4 · 知识点 2 · 向量检索的"数据库原理"」。"""
        return f"Day {self.day} · {self.title}"


def tokenize_zh(text: str) -> list[str]:
    """
    中文友好的分词：CJK 单字 + 双字 bigram，ASCII 按单词切分。

    Examples:
        >>> tokenize_zh("HNSW 与 IVF 区别")
        ['hnsw', '与', 'ivf', '区别', '与i', 'if'...]  # 实际为顺序相关的 bigram 集合
    """
    if not text:
        return []
    text = text.lower()
    tokens: list[str] = []
    for run in _TOKEN_RE.findall(text):
        if "\u4e00" <= run[0] <= "\u9fff":
            # 单字：保证召回
            tokens.extend(run)
            # bigram：提升术语命中精度
            for i in range(len(run) - 1):
                tokens.append(run[i : i + 2])
        else:
            tokens.append(run)
    return tokens or ["\u200b"]


class _BM25Index:
    """自实现的 BM25（Okapi）索引，纯 Python，无第三方依赖。"""

    def __init__(self, docs_tokens: list[list[str]], boost: list[float] | None = None) -> None:
        self.n = len(docs_tokens)
        self.doc_len = [len(t) for t in docs_tokens]
        # 标题权重放大：把标题重复两遍参与索引，让标题命中显著加分
        # （由调用方在语料里实现，这里只做长度归一）
        self.avgdl = (sum(self.doc_len) / self.n) if self.n else 0.0
        self.freqs: list[dict[str, int]] = []
        df: dict[str, int] = {}
        for tokens in docs_tokens:
            f: dict[str, int] = {}
            for tok in tokens:
                f[tok] = f.get(tok, 0) + 1
            self.freqs.append(f)
            for tok in f:
                df[tok] = df.get(tok, 0) + 1
        self.idf = {
            tok: math.log(1.0 + (self.n - d + 0.5) / (d + 0.5))
            for tok, d in df.items()
        }

    def scores(self, query_tokens: list[str]) -> list[float]:
        """返回每个文档的 BM25 分数。"""
        out = [0.0] * self.n
        if not self.n or not self.avgdl:
            return out
        for tok in query_tokens:
            idf = self.idf.get(tok)
            if idf is None:
                continue
            for i, f in enumerate(self.freqs):
                tf = f.get(tok)
                if not tf:
                    continue
                denom = tf + BM25_K1 * (1 - BM25_B + BM25_B * self.doc_len[i] / self.avgdl)
                out[i] += idf * (tf * (BM25_K1 + 1)) / denom
        return out

    def coverage(self, query_tokens: list[str]) -> list[float]:
        """
        查询词覆盖率：命中的去重查询词数 / 去重查询词总数。

        BM25 对长文档存在偏好（长文档更容易偶然命中若干词），
        在本语料上表现为「泛泛的 Agent 概念块」压过「真正含 HNSW 的块」。
        覆盖率是「词袋模型」类检索器的标准改进项，用于修正这一偏差。
        """
        uniq = set(query_tokens)
        if not uniq:
            return [0.0] * self.n
        out = [0.0] * self.n
        for i, f in enumerate(self.freqs):
            out[i] = sum(1 for tok in uniq if tok in f) / len(uniq)
        return out


@dataclass
class _Doc:
    """索引中的一条文档。"""

    chunk_id: int
    day: int
    section_type: str
    sub_types: list[str]
    title: str
    content: str
    anchor: str
    source_file: str
    # 课程结构属性：该块是教练预设的「复习块」（与用户无关）
    is_curated_review: bool
    # 该用户是否在此卡上薄弱（来自 ai_learning_review.is_weak）
    is_weak_user: bool
    owner_user_id: str


@dataclass
class _Bucket:
    """某个用户可见语料的索引桶。"""

    signature: tuple
    docs: list[_Doc]
    index: _BM25Index


class Retriever:
    """
    知识检索器：**按用户分桶**懒加载内存索引，支持精确失效。

    用法：
        retriever.search(db, "HNSW 和 IVF 区别", user_id="alice", top_k=3)
    """

    def __init__(self) -> None:
        # 桶键：(user_id, course_slug)——每课一份「公共 ∪ 私有」语料，idf 只在本课内可比
        self._buckets: dict[tuple[str, str], _Bucket] = {}

    @staticmethod
    def _key(user_id: str, course_slug: str | None) -> tuple[str, str]:
        slug = (course_slug or "").strip() or DEFAULT_COURSE_SLUG
        return (user_id, slug)

    # ---------- 索引管理 ----------

    def invalidate(
        self, user_id: str | None = None, course_slug: str | None = None,
    ) -> None:
        """
        使索引失效。

        Args:
            user_id: 只失效该用户的桶（私有资料写入后调用）。
            course_slug: 只失效该课的桶（ingest 后调用）。
            两者都缺省表示失效**全部**桶。
        """
        if user_id is None and course_slug is None:
            self._buckets.clear()
            return
        slug = (course_slug or "").strip() or None
        drop = []
        for key in self._buckets:
            uid, cslug = key
            if user_id is not None and uid != user_id:
                continue
            if slug is not None and cslug != slug:
                continue
            drop.append(key)
        for key in drop:
            self._buckets.pop(key, None)

    def _visible_signature(
        self, db: Session, user_id: str, course_slug: str,
    ) -> tuple:
        """
        计算某用户可见集合的版本签名。

        包含三部分，缺一不可：
        1. 公共课程卡的 (行数, 最大 id, 最大 updated_at)
        2. 该用户私有卡的 (行数, 最大 id, 最大 updated_at)
        3. 该用户 review 的 (行数, 最大 updated_at)  ← 因为 is_weak 会影响结果展示
        """
        public_rows = (
            db.query(AiLearningChunk)
            .filter(
                AiLearningChunk.owner_user_id == PUBLIC_OWNER,
                AiLearningChunk.course_slug == course_slug,
            )
            .all()
        )
        private_rows = (
            db.query(AiLearningChunk)
            .filter(
                AiLearningChunk.owner_user_id == user_id,
                AiLearningChunk.course_slug == course_slug,
            )
            .all()
        )
        review_rows = (
            db.query(AiLearningReview).filter(AiLearningReview.user_id == user_id).all()
        )

        def _sig(rows) -> tuple:
            if not rows:
                return (0, 0, None)
            max_id = max(r.id for r in rows)
            max_updated = max((getattr(r, "updated_at", None) for r in rows), default=None)
            if isinstance(max_updated, str):
                max_updated = max_updated  # 字符串可直接比较
            return (len(rows), max_id, max_updated)

        return (_sig(public_rows), _sig(private_rows), _sig(review_rows))

    def _ensure_loaded(self, db: Session, user_id: str, course_slug: str) -> None:
        """
        按需构建该用户该课的索引；可见集合变化时自动重建。

        ★ 隔离要点：缓存键是 (user_id, course_slug)，绝不复用其它用户或其它课的索引。
        """
        key = self._key(user_id, course_slug)
        signature = self._visible_signature(db, user_id, key[1])
        bucket = self._buckets.get(key)
        if bucket is not None and bucket.signature == signature:
            return

        rows = (
            db.query(AiLearningChunk)
            .filter(
                AiLearningChunk.section_type.in_(SEARCHABLE_SECTIONS),
                AiLearningChunk.owner_user_id.in_([PUBLIC_OWNER, user_id]),
                AiLearningChunk.course_slug == key[1],
                current_course_content_filter(key[1]),
            )
            .all()
        )
        # 该用户标为薄弱的卡（权威来源：ai_learning_review.is_weak）
        weak_ids = {
            r.chunk_id
            for r in db.query(AiLearningReview)
            .filter(
                AiLearningReview.user_id == user_id,
                AiLearningReview.is_weak.is_(True),
            )
            .all()
        }

        docs = [
            _Doc(
                chunk_id=r.id,
                day=r.day,
                section_type=r.section_type,
                sub_types=list(r.sub_types or []),
                title=r.title,
                content=r.content,
                anchor=r.anchor,
                source_file=r.source_file,
                # 课程复习块：公共卡上的静态标记
                is_curated_review=bool(r.is_weak) and r.owner_user_id == PUBLIC_OWNER,
                is_weak_user=r.id in weak_ids,
                owner_user_id=r.owner_user_id,
            )
            for r in rows
        ]
        # 标题权重放大：把标题重复两遍参与索引，让标题命中显著加分
        corpus = [tokenize_zh(f"{d.title} {d.title} {d.content}") for d in docs]
        self._buckets[key] = _Bucket(
            signature=signature,
            docs=docs,
            index=_BM25Index(corpus),
        )
        logger.info(
            "检索索引已构建：user=%s course=%s，可见知识卡 %d 个（公共 %d / 私有 %d），薄弱点 %d 个",
            user_id,
            key[1],
            len(docs),
            sum(1 for d in docs if d.owner_user_id == PUBLIC_OWNER),
            sum(1 for d in docs if d.owner_user_id != PUBLIC_OWNER),
            len(weak_ids),
        )

    # ---------- 检索 ----------

    def search(
        self,
        db: Session,
        query: str,
        user_id: str,
        top_k: int | None = None,
        sections: tuple[str, ...] | None = None,
        course_slug: str = DEFAULT_COURSE_SLUG,
        max_day: int | None = None,
    ) -> list[RetrievedChunk]:
        """
        检索与 query 最相关的知识卡（仅限该用户可见范围）。

        Args:
            db: 数据库会话
            query: 用户问题
            user_id: ★ 当前用户（决定可见集合与缓存桶；必填，无默认值）
            top_k: 返回数量，默认取配置 ai_learning_top_k
            sections: 限定块类型，默认全部可检索类型

        Returns:
            按最终得分降序排列的 RetrievedChunk 列表（空查询返回空列表）
        """
        query = (query or "").strip()
        if not query:
            return []

        self._ensure_loaded(db, user_id, course_slug)
        bucket = self._buckets.get(self._key(user_id, course_slug))
        if bucket is None or not bucket.docs:
            return []

        top_k = top_k or settings.ai_learning_top_k
        allow = set(sections) if sections else set(SEARCHABLE_SECTIONS)

        # 分词一次，供 BM25 与覆盖率复用（README/方案中曾记为待优化项）
        query_tokens = tokenize_zh(query)
        raw = bucket.index.scores(query_tokens)
        cov = bucket.index.coverage(query_tokens)

        scored: list[tuple[float, _Doc, dict[str, float]]] = []
        for doc, bm, c in zip(bucket.docs, raw, cov):
            # 在同一 BM25 桶评分后、Top-K 截取前过滤，不改变公共/私有分数口径。
            if max_day is not None and doc.day > max_day:
                continue
            if doc.section_type not in allow or bm <= 0:
                continue
            sec_w = SECTION_WEIGHT.get(doc.section_type, 1.0)
            sub_w = max(
                (SUB_TYPE_WEIGHT.get(s, DEFAULT_SUB_TYPE_WEIGHT) for s in doc.sub_types),
                default=DEFAULT_SUB_TYPE_WEIGHT,
            )
            # 新内容在同等相关时略优先，但封顶 1.2，不足以压过相关性
            rec_w = 1.0 + min(0.2, 0.05 * max(0, doc.day - 1))
            # 覆盖率修正：命中更多不同查询词的块优先，压制长文档的偶然命中
            cov_w = COVERAGE_FLOOR + (1.0 - COVERAGE_FLOOR) * c
            score = bm * sec_w * sub_w * rec_w * cov_w
            scored.append(
                (
                    score,
                    doc,
                    {
                        "bm25": round(bm, 4),
                        "coverage": round(c, 3),
                        "section": sec_w,
                        "sub_type": sub_w,
                        "recency": round(rec_w, 3),
                    },
                )
            )

        scored.sort(key=lambda x: x[0], reverse=True)

        results: list[RetrievedChunk] = []
        for score, doc, parts in scored[:top_k]:
            content, truncated = _truncate(doc.content, settings.ai_learning_max_chunk_chars)
            # ★ L2：is_weak 取两个来源的并集，并标注来源，避免课程复习块标记丢失
            weak_from: list[str] = []
            if doc.is_curated_review:
                weak_from.append("course")
            if doc.is_weak_user:
                weak_from.append("user")
            results.append(
                RetrievedChunk(
                    chunk_id=doc.chunk_id,
                    day=doc.day,
                    section_type=doc.section_type,
                    sub_types=doc.sub_types,
                    title=doc.title,
                    content=content,
                    anchor=doc.anchor,
                    source_file=doc.source_file,
                    is_weak=bool(weak_from),
                    score=round(score, 4),
                    char_count=len(content),
                    truncated=truncated,
                    score_parts=parts,
                    owner_user_id=doc.owner_user_id,
                    weak_from=weak_from,
                )
            )
        return results

    # ---------- 调试 ----------

    def stats(
        self, db: Session, user_id: str, course_slug: str = DEFAULT_COURSE_SLUG,
    ) -> dict[str, Any]:
        """返回某用户该课索引的统计，便于排查。"""
        self._ensure_loaded(db, user_id, course_slug)
        bucket = self._buckets.get(self._key(user_id, course_slug))
        if bucket is None:
            return {"indexed_chunks": 0, "by_section": {}, "avgdl": 0, "vocab": 0}
        by_section: dict[str, int] = {}
        for d in bucket.docs:
            by_section[d.section_type] = by_section.get(d.section_type, 0) + 1
        return {
            "user_id": user_id,
            "indexed_chunks": len(bucket.docs),
            "public_chunks": sum(1 for d in bucket.docs if d.owner_user_id == PUBLIC_OWNER),
            "private_chunks": sum(1 for d in bucket.docs if d.owner_user_id != PUBLIC_OWNER),
            "by_section": by_section,
            "avgdl": round(bucket.index.avgdl, 1) if bucket.index.n else 0,
            "vocab": len(bucket.index.idf) if bucket.index else 0,
            "cached_buckets": len(self._buckets),
        }


def _truncate(content: str, limit: int) -> tuple[str, bool]:
    """
    超长块截断：保留首部 + 「常见面试题」段（面试题段最贴合提问形态）。

    实现要点：
    1. 在首部预算之内寻找 `#### 常见面试题` 标题，而不是在全文里找。
       否则该标题位于 limit 之后时条件永不成立，面试题段会被整个丢弃。
    2. 面试题段的预算取「其自然长度」与「限额一半」的较小值。
       只用固定的一半会把问答截成半句话——只剩 Q 没有 A 的面试题毫无价值。
    3. 首部拿走剩余预算，因此优先保证面试题段完整。

    Returns:
        (截断后的内容, 是否发生截断)
    """
    if len(content) <= limit:
        return content, False

    half = limit // 2
    head_budget = limit - half

    # 只在首部预算范围内找锚点，保证与尾部所取的区间不重叠
    idx = content.rfind(INTERVIEW_HEADING, 0, head_budget)
    if idx < 0:
        idx = content.find(INTERVIEW_HEADING, head_budget, limit)

    if idx < 0:
        return _cut(content[:limit]) + TRUNCATE_MARK, True

    tail_natural = len(content) - idx
    tail_budget = min(tail_natural, half)
    tail = _cut(content[idx : idx + tail_budget], limit=tail_budget)
    if not tail.startswith(INTERVIEW_HEADING):
        tail = INTERVIEW_HEADING + "\n" + tail

    # 首部拿走剩余预算，确保两段合计贴近 limit（允许截断标记的少量超出）
    head_budget = max(80, limit - len(tail))
    head = _cut(content[:idx].rstrip(), limit=head_budget)

    return f"{head}{TRUNCATE_MARK}\n{tail}", True


def _cut(text: str, limit: int | None = None) -> str:
    """
    在段落/句读边界处收尾，避免截出半句话；未找到合适边界则硬截。

    注意：
    - 文本已经在预算内时直接原样返回。否则「为了找边界而截断」会把完整内容切残
      （曾在面试题段上表现为只剩 Q、丢掉 A）。
    - 边界必须落在 text 内部（0 < idx < len(window) - len(sep)），
      否则 `text[: idx + len(sep)]` 等于全文，截断会静默失效。
    """
    if limit is None or len(text) <= limit:
        return text.rstrip()

    window = text[:limit]
    best = -1
    for sep in ("\n\n", "\n", "。", "；", "，", " "):
        idx = window.rfind(sep)
        if 0 < idx < len(window) - len(sep):
            best = max(best, idx)
    if best > 0 and best > len(window) * 0.3:
        return window[: best + 1].rstrip()
    return window.rstrip()


# 全局单例
retriever = Retriever()
