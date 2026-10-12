"""
自定义课程检索器：按 ``(user_id, course_id)`` 分桶的 BM25。

★ 与平台课 ``Retriever`` 的关系：
- **只**复用 ``tokenize_zh`` 与 ``_BM25Index`` 两个纯函数 / 类；
- **不**复用 ``Retriever`` 单例——那是「公共课程 ∪ 用户私有」桶，
  两者语料的 idf 不可比，混排会让公共 / 私有卡系统性偏斜（CHG-010）。
- 本器只查 ``custom_course_chunk``，且限定 ``user_id + course_id``，
  绝不并入 ``ai_learning_chunk``。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models.custom_course import CustomCourseChunk
from app.repositories.custom_course_repository import CustomCourseRepository
from app.services.custom_course_constants import SEARCHABLE_SECTIONS
from app.services.retriever import _BM25Index, tokenize_zh

logger = logging.getLogger(__name__)


@dataclass
class _Doc:
    chunk_id: int
    day: int | None
    section_type: str
    title: str
    content: str
    anchor: str
    char_count: int


@dataclass
class _Bucket:
    signature: tuple
    docs: list[_Doc]
    index: _BM25Index


class CustomCourseRetriever:
    """按 ``(user_id, course_id)`` 分桶懒加载内存索引。"""

    def __init__(self) -> None:
        self._buckets: dict[tuple[str, int], _Bucket] = {}

    def invalidate(self, user_id: str, course_id: int | None = None) -> None:
        """
        使索引失效。

        - 指定 ``course_id``：只失效该课桶（写入该课 chunk 后调用）；
        - ``course_id=None``：失效该用户的全部课程桶。
        """
        if course_id is None:
            for key in [k for k in self._buckets if k[0] == user_id]:
                self._buckets.pop(key, None)
        else:
            self._buckets.pop((user_id, course_id), None)

    def _ensure_loaded(
        self, db: Session, user_id: str, course_id: int, sections: tuple[str, ...]
    ) -> None:
        signature = CustomCourseRepository(db).chunk_signature(user_id, course_id)
        key = (user_id, course_id)
        bucket = self._buckets.get(key)
        if bucket is not None and bucket.signature == signature:
            return

        rows = (
            db.query(CustomCourseChunk)
            .filter(
                CustomCourseChunk.course_id == course_id,
                CustomCourseChunk.user_id == user_id,
                CustomCourseChunk.section_type.in_(sections),
            )
            .all()
        )
        docs = [
            _Doc(
                chunk_id=r.id,
                day=r.day,
                section_type=r.section_type,
                title=r.title or "",
                content=r.content or "",
                anchor=r.anchor or "",
                char_count=r.char_count or len(r.content or ""),
            )
            for r in rows
        ]
        # 标题重复两遍参与索引，让标题命中显著加分（与平台课一致）
        corpus = [tokenize_zh(f"{d.title} {d.title} {d.content}") for d in docs]
        self._buckets[key] = _Bucket(
            signature=signature, docs=docs, index=_BM25Index(corpus)
        )
        logger.info(
            "自定义课检索索引已构建：user=%s course=%s，chunk %d 个",
            user_id,
            course_id,
            len(docs),
        )

    def search(
        self,
        db: Session,
        query: str,
        user_id: str,
        course_id: int,
        top_k: int = 5,
        sections: tuple[str, ...] = SEARCHABLE_SECTIONS,
    ) -> list[dict]:
        """
        检索本课 chunk（仅 ``user_id + course_id``，排除 question）。

        Returns:
            按 BM25 分数降序的 ``list[dict]``；空查询或未命中返回 ``[]``。
        """
        query = (query or "").strip()
        if not query:
            return []

        self._ensure_loaded(db, user_id, course_id, sections)
        bucket = self._buckets.get((user_id, course_id))
        if bucket is None or not bucket.docs:
            return []

        query_tokens = tokenize_zh(query)
        raw = bucket.index.scores(query_tokens)
        allow = set(sections)

        scored: list[tuple[float, _Doc]] = [
            (score, doc)
            for doc, score in zip(bucket.docs, raw)
            if doc.section_type in allow and score > 0
        ]
        scored.sort(key=lambda x: x[0], reverse=True)

        return [
            {
                "chunk_id": doc.chunk_id,
                "day": doc.day,
                "section_type": doc.section_type,
                "title": doc.title,
                "content": doc.content,
                "anchor": doc.anchor,
                "score": round(score, 4),
                "char_count": doc.char_count,
            }
            for score, doc in scored[:top_k]
        ]


# 模块级单例
custom_course_retriever = CustomCourseRetriever()
