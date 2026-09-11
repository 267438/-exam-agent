#!/usr/bin/env python3
"""黄金集冒烟脚本：只验证「请求 → 非空回复」，**不自动判分**。

``must_include`` 只作为人工对照提示（命中与否会标在表格里），不代表正确性。

用法::

    cd backend
    python tests/eval/run_smoke.py
    python tests/eval/run_smoke.py --ids GC-01,GC-05
    python tests/eval/run_smoke.py --with-db --user-id default   # 附带档案/历史注入

退出码：

* ``0`` 全部非空
* ``1`` 存在空回复
* ``2`` 未配置 LLM_API_KEY —— **直接退出，不假装通过**
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND_ROOT = HERE.parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

GOLDEN_SET = HERE / "golden_set.json"


def load_cases(ids: list[str] | None) -> list[dict]:
    """读取黄金集，按需过滤。"""
    data = json.loads(GOLDEN_SET.read_text(encoding="utf-8"))
    cases = data["cases"]
    if ids:
        wanted = {i.strip() for i in ids}
        cases = [c for c in cases if c["id"] in wanted]
    return cases


def snippet(text: str, limit: int = 40) -> str:
    """压成单行，便于塞进 Markdown 表格。"""
    clean = " ".join((text or "").split()).replace("|", "\\|")
    return clean if len(clean) <= limit else clean[:limit] + "…"


def keyword_hint(reply: str, must_include: list[str] | None) -> str:
    """人工对照提示：命中任一关键词标 ✅，未命中标 —（不参与退出码）。"""
    if not must_include:
        return "—"
    return "✅" if any(k in reply for k in must_include) else "—"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="黄金集冒烟")
    parser.add_argument("--ids", default="", help="只跑指定 id，逗号分隔，如 GC-01,GC-05")
    parser.add_argument("--limit", type=int, default=0, help="只跑前 N 条")
    parser.add_argument("--with-db", action="store_true", help="带上持久化注入（档案/历史计划/错因）")
    parser.add_argument("--user-id", default="default", help="用户标识（配合 --with-db）")
    args = parser.parse_args(argv)

    from app.core.config import settings

    if not settings.llm_api_key or settings.llm_api_key.startswith("your-"):
        print("[退出码 2] 未配置 LLM_API_KEY，冒烟需要真实 key，不做假装通过的输出。", file=sys.stderr)
        return 2

    from app.services.router_service import route_chat

    cases = load_cases([i for i in args.ids.split(",") if i.strip()] or None)
    if args.limit:
        cases = cases[: args.limit]
    if not cases:
        print("[错误] 没有匹配的用例", file=sys.stderr)
        return 2

    db = None
    if args.with_db:
        from app.core.database import SessionLocal

        db = SessionLocal()

    print(f"模型：{settings.llm_model_name}　用例数：{len(cases)}　持久化注入：{'开' if args.with_db else '关'}\n")
    print("| id | module | 非空 | 耗时(s) | 关键词 | 回复首行 |")
    print("|---|---|---|---|---|---|")

    empty: list[str] = []
    try:
        for case in cases:
            start = time.time()
            try:
                reply = route_chat(
                    module=case["module"],
                    stage=case.get("stage"),
                    user_input=case["message"],
                    history=[],
                    db=db,
                    user_id=args.user_id,
                )
                error = ""
            except Exception as exc:  # noqa: BLE001 - 失败不掩盖，打印异常类型
                reply, error = "", f"{type(exc).__name__}: {exc}"
            elapsed = time.time() - start

            non_empty = bool(reply.strip())
            if not non_empty:
                empty.append(case["id"])
            flag = "是" if non_empty else "**否**"
            print(
                f"| {case['id']} | {case['module']} | {flag} | {elapsed:.1f} | "
                f"{keyword_hint(reply, case.get('must_include'))} | "
                f"{snippet(error or reply) or '(空)'} |"
            )
    finally:
        if db is not None:
            db.close()

    if empty:
        print(f"\n[退出码 1] 非空失败：{', '.join(empty)}")
        return 1
    print(f"\n[退出码 0] {len(cases)}/{len(cases)} 非空")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
