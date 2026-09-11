"""
登录限流（CHG-010）

动机：PBKDF2 600k 迭代意味着**一次登录尝试就要几百毫秒 CPU**。
不限流时，开放注册 + 无限尝试既能把弱口令爆破掉，也能把进程打满（DoS）。

实现：进程内存滑动窗口。明确局限——多 worker 各自计数、重启即重置。
个人/内网项目可接受，不为此引入 Redis。
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict

from app.core.config import settings


class LoginThrottle:
    """按 (用户名, 客户端 IP) 计数的失败限流器。"""

    def __init__(self) -> None:
        self._failures: dict[tuple[str, str], list[float]] = defaultdict(list)
        self._locked_until: dict[tuple[str, str], float] = {}
        self._lock = threading.Lock()

    # ---------- 内部 ----------

    def _key(self, username: str, client_ip: str) -> tuple[str, str]:
        return ((username or "").strip().lower(), client_ip or "unknown")

    def _prune(self, key: tuple[str, str], now: float) -> list[float]:
        """丢弃窗口外的失败记录。"""
        window = settings.login_attempt_window_seconds
        kept = [t for t in self._failures.get(key, []) if now - t < window]
        self._failures[key] = kept
        return kept

    # ---------- 对外 ----------

    def check(self, username: str, client_ip: str) -> int:
        """
        检查是否处于锁定状态。

        Returns:
            剩余锁定秒数；0 表示未锁定。
        """
        key = self._key(username, client_ip)
        now = time.time()
        with self._lock:
            until = self._locked_until.get(key, 0.0)
            if until > now:
                return int(until - now) + 1
            # 锁定已过期，清理
            if until:
                self._locked_until.pop(key, None)
                self._failures.pop(key, None)
        return 0

    def record_failure(self, username: str, client_ip: str) -> int:
        """
        记录一次失败。

        Returns:
            触发锁定时返回锁定秒数，否则 0。
        """
        key = self._key(username, client_ip)
        now = time.time()
        with self._lock:
            attempts = self._prune(key, now)
            attempts.append(now)
            self._failures[key] = attempts
            if len(attempts) >= settings.login_max_attempts:
                lock_seconds = settings.login_lockout_seconds
                self._locked_until[key] = now + lock_seconds
                self._failures.pop(key, None)
                return lock_seconds
        return 0

    def reset(self, username: str, client_ip: str) -> None:
        """登录成功时清零计数。"""
        key = self._key(username, client_ip)
        with self._lock:
            self._failures.pop(key, None)
            self._locked_until.pop(key, None)

    def clear_all(self) -> None:
        """清空全部状态（测试用）。"""
        with self._lock:
            self._failures.clear()
            self._locked_until.clear()


# 全局单例
login_throttle = LoginThrottle()
