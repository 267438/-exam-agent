#!/usr/bin/env python3
"""学习进度翻页脚本（exam-agent-repair track）。

实现已收敛到 ``backend/app/services/learning_progress_service.py``。
本文件只做 CLI 入口，并再导出单测仍在用的符号。

用法::

    python scripts/advance_learning_day.py                      # 校验门槛，达标则翻页
    python scripts/advance_learning_day.py --allow-quiz-only    # 过渡豁免：只要求小测一关
    python scripts/advance_learning_day.py --record-quiz docs/ai-learning/logs/day04-attempt.md
    python scripts/advance_learning_day.py --repo-check-passed
    python scripts/advance_learning_day.py --sync               # 只重写 README，不翻页

退出码：

* ``0`` 已翻页（或 ``--sync`` 成功）
* ``1`` 门槛未过 —— **不修改 current_day**
* ``2`` 参数 / 文件错误
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.services.learning_progress_service import (  # noqa: E402
    DAY_SPECS,
    DEFAULT_DOCS_DIR,
    LAST_DAY,
    STATUS_COMPLETED,
    STATUS_IN_PROGRESS,
    STATUS_READY,
    GateNotPassed,
    ProgressError,
    RepoCheckFailed,
    advance,
    build_parser,
    ensure_day_doc,
    execute_repo_check,
    find_day_doc,
    gate_missing,
    load_progress,
    main,
    record_quiz,
    render_readme,
    save_progress,
    write_readme,
)

__all__ = [
    "DAY_SPECS",
    "DEFAULT_DOCS_DIR",
    "LAST_DAY",
    "STATUS_COMPLETED",
    "STATUS_IN_PROGRESS",
    "STATUS_READY",
    "GateNotPassed",
    "ProgressError",
    "RepoCheckFailed",
    "advance",
    "build_parser",
    "ensure_day_doc",
    "execute_repo_check",
    "find_day_doc",
    "gate_missing",
    "load_progress",
    "main",
    "record_quiz",
    "render_readme",
    "save_progress",
    "write_readme",
]


if __name__ == "__main__":
    raise SystemExit(main())
