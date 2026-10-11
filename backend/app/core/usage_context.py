"""
请求级用量上下文（CHG-033）。

LLMService 不持有数据库会话（Agent 禁止碰库）。付费入口用 ``usage_scope``
把 ``user_id`` / ``purpose`` 绑到 ContextVar；LLM 客户端只读这个钩子。

SSE 每次迭代与 BackgroundTasks 可能跑在别的线程。
流式迭代通过 ``iter_with_usage_scope`` 逐次绑定，后台任务自行绑定 ``usage_scope``。
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Iterable, Iterator, TypeVar

#: 把 token 折成「还能生成几讲」的分母。锚点是一次讲义生成实测约 1.2 万 token
#: （CHG-024），向上取 1.5 万，避免把剩余讲数说高。前端 ``lib/quota.ts`` 必须同值。
TOKENS_PER_LESSON = 15_000


def approx_lessons_remaining(quota: int, used: int) -> int:
    """剩余额度能覆盖几讲；用尽或不足一讲时为 0。"""
    remaining = max(0, int(quota) - int(used))
    return remaining // TOKENS_PER_LESSON


@dataclass(frozen=True)
class UsageScope:
    """当前请求绑定的用量主体。"""

    user_id: str
    purpose: str


class QuotaExceededError(Exception):
    """本月额度已用尽，应映射为 HTTP 429。"""

    def __init__(self, used: int, quota: int, next_month: str):
        self.used = used
        self.quota = quota
        self.next_month = next_month
        lessons = approx_lessons_remaining(quota, used)
        super().__init__(
            f"本月额度已用尽（大约还能生成 {lessons} 讲；已用 {used} / 上限 {quota}），"
            f"将于 {next_month} 重置"
        )


class UsageAccountingError(Exception):
    """A completed model call could not be accounted; safe public error."""

    def __init__(self):
        super().__init__("模型用量记账失败，请联系管理员核对；请勿自动重发模型请求")


_current: ContextVar[UsageScope | None] = ContextVar("usage_scope", default=None)


def get_usage_scope() -> UsageScope | None:
    """读取当前线程/任务绑定的用量上下文；未绑定返回 None。"""
    return _current.get()


@contextmanager
def usage_scope(user_id: str, purpose: str) -> Iterator[UsageScope]:
    """绑定用量上下文。无钩子时 LLM 调用不检查、不记账（脚本与单测）。"""
    scope = UsageScope(user_id=user_id, purpose=purpose)
    token = _current.set(scope)
    try:
        yield scope
    finally:
        _current.reset(token)


_StreamItem = TypeVar("_StreamItem")


def iter_with_usage_scope(
    stream: Iterable[_StreamItem], user_id: str, purpose: str,
) -> Iterator[_StreamItem]:
    """Bind each stream step separately; threadpool next() contexts may differ."""
    iterator = iter(stream)
    try:
        while True:
            with usage_scope(user_id, purpose):
                try:
                    item = next(iterator)
                except StopIteration:
                    return
            yield item
    finally:
        with usage_scope(user_id, purpose):
            close = getattr(iterator, "close", None)
            if close is not None:
                close()
