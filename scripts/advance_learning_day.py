#!/usr/bin/env python3
"""学习进度翻页脚本（exam-agent-repair track）。

唯一权威进度源：``docs/ai-learning/progress.json``
唯一入口文件：``docs/ai-learning/README.md``（由本脚本生成）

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

import argparse
import json
import shutil
import sys
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DOCS_DIR = REPO_ROOT / "docs" / "ai-learning"

TRACK = "exam-agent-repair"
PROGRESS_NAME = "progress.json"
README_NAME = "README.md"
LOGS_DIRNAME = "logs"

STATUS_IN_PROGRESS = "in_progress"
STATUS_READY = "ready_for_next"
STATUS_COMPLETED = "completed"

STATUS_LABEL = {
    STATUS_IN_PROGRESS: "当天未达标",
    STATUS_READY: "上一课门槛已过，下一天文件应存在",
    STATUS_COMPLETED: "该 track 全部完成",
}

# 修复期课程表：每天必须有「掌握门槛」和「验收命令」，否则不算完成。
DAY_SPECS: dict[int, dict[str, str]] = {
    5: {
        "slug": "day05-shared-runtime",
        "title": "Day 5 · 共用 Agent 运行时与温度路由",
        "gate": "能指出修改前六份 run() 的重复行，并说明温度路由表为什么这样分档",
        "check": 'cd backend && python -c "from app.agents.orchestrator_agent import orchestrator; print(\'ok\')"',
        "focus": "六份复制逻辑收敛到 agents/runtime.py；llm_service 按 module 取温度；LLM 错误分成 401/503/500 三类",
    },
    6: {
        "slug": "day06-profile-memory",
        "title": "Day 6 · 档案持久化与 Prompt 注入",
        "gate": "先 PUT /api/profile 写入「省考 / 数量关系薄弱」，再问 /api/chat「今天学什么」，回复必须出现数量关系或等价表述",
        "check": 'cd backend && python -c "from app.main import create_app; print(len(create_app().routes))"',
        "focus": "user_profiles 落库；build_system_prompt 注入【学习者档案】；无档案时明确声明不知道",
    },
    7: {
        "slug": "day07-plan-and-review",
        "title": "Day 7 · 计划与错题闭环",
        "gate": "/api/plan/generate 与 /api/review/analyze 各落库一行，且 GET /list 能查出来",
        "check": "cd backend && python tests/test_plan_review_api.py",
        "focus": "两个 API 接真实 LLM 并落库；Agent 只返回文本，保存动作留在 service；聊天按模块注入最近计划 / 错因",
    },
    8: {
        "slug": "day08-eval-and-next",
        "title": "Day 8 · 黄金集与课程收口",
        "gate": "test_prompt_service + test_plan_review_api 全通过；黄金集冒烟 8/8 非空（有 key 时）",
        "check": "cd backend && python tests/test_prompt_service.py",
        "focus": "8 条黄金题 + 冒烟脚本；冻结清单（Day 9 前不上 MCP / 多 Agent / LangGraph）",
    },
}

LAST_DAY = max(DAY_SPECS)


class ProgressError(Exception):
    """progress.json 缺失或不可解析。"""


# --------------------------------------------------------------------------- #
# 读写
# --------------------------------------------------------------------------- #
def day_pad(day: int) -> str:
    """把天数格式化成两位，如 5 -> '05'。"""
    return f"{int(day):02d}"


def load_progress(docs_dir: Path) -> dict:
    """读取并归一化 progress.json。"""
    path = docs_dir / PROGRESS_NAME
    if not path.exists():
        raise ProgressError(f"找不到进度文件：{path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:  # pragma: no cover - 防御性
        raise ProgressError(f"{path} 不是合法 JSON：{exc}") from exc
    return normalize_progress(raw)


def normalize_progress(raw: dict) -> dict:
    """补齐缺省字段，保证后续代码可以放心取键。"""
    data = dict(raw)
    data.setdefault("track", TRACK)
    data["current_day"] = int(data.get("current_day", 1))
    data["completed_days"] = sorted({int(d) for d in data.get("completed_days", [])})
    data["quiz_submitted"] = bool(data.get("quiz_submitted", False))
    data["repo_check_passed"] = bool(data.get("repo_check_passed", False))
    data.setdefault("status", STATUS_IN_PROGRESS)
    data.setdefault("next_artifact", "")
    return data


def save_progress(docs_dir: Path, progress: dict) -> Path:
    """写回 progress.json（updated_at 由脚本盖章）。"""
    progress["updated_at"] = date.today().isoformat()
    path = docs_dir / PROGRESS_NAME
    path.write_text(
        json.dumps(progress, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return path


def rel_to_repo(path: Path) -> str:
    """转成仓库根相对路径（posix 分隔符），便于在 Markdown 里贴。"""
    try:
        return path.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return path.as_posix()


# --------------------------------------------------------------------------- #
# 课文定位与骨架
# --------------------------------------------------------------------------- #
def find_day_doc(docs_dir: Path, day: int) -> Path | None:
    """定位第 day 天的课文。

    优先级：新式 ``dayNN-*.md`` > 旧式 ``ai-learning-dayNN.md`` > 课程表里的预期文件名。
    返回的路径**不保证存在**（Day N+1 尚未生成时即为不存在），由调用方判断。
    """
    for candidate in sorted(docs_dir.glob(f"day{day_pad(day)}-*.md")):
        return candidate
    legacy = docs_dir / f"ai-learning-day{day_pad(day)}.md"
    if legacy.exists():
        return legacy
    spec = DAY_SPECS.get(day)
    if spec:
        return docs_dir / f"{spec['slug']}.md"
    return None


def build_skeleton(day: int, spec: dict) -> str:
    """生成下一天课文的骨架（正文由教练补全，但文件必须存在）。"""
    pad = day_pad(day)
    return f"""# {spec['title']}

> 本文件由 `scripts/advance_learning_day.py` 生成的**骨架**，正文由教练在同一次会话中补全。
> 规则见 `docs/ai-learning/00-learning-contract.md`。

## 一、今天要修的问题

（待补全：先写清「哪个文件现在是什么样、为什么不合适」）

## 二、动手改动

{spec['focus']}

（待补全：文件级改动清单）

## 三、验收命令

```bash
{spec['check']}
```

## 四、小测（3 题）

1. （待补全）
2. （待补全）
3. （待补全）

## 五、掌握门槛

- {spec['gate']}

## 六、达标后翻页

```bash
python scripts/advance_learning_day.py --record-quiz docs/ai-learning/logs/day{pad}-attempt.md --repo-check-passed
```
"""


def ensure_day_doc(docs_dir: Path, day: int) -> tuple[Path, bool]:
    """确保第 day 天课文存在；缺失则写骨架。返回 (路径, 是否新建)。"""
    spec = DAY_SPECS.get(day)
    if spec is None:
        raise ProgressError(f"课程表里没有 Day {day}，无法生成课文骨架")
    path = docs_dir / f"{spec['slug']}.md"
    if path.exists():
        return path, False
    path.write_text(build_skeleton(day, spec), encoding="utf-8")
    return path, True


# --------------------------------------------------------------------------- #
# README 渲染
# --------------------------------------------------------------------------- #
def render_readme(progress: dict, docs_dir: Path) -> str:
    """按 progress.json 渲染唯一入口 README。"""
    day = progress["current_day"]
    status = progress["status"]
    completed = progress["completed_days"]

    lines: list[str] = [
        "# 大模型 Agent 学习入口",
        "",
        "> 本文件由 `scripts/advance_learning_day.py` 依据 `progress.json` **自动生成**，请勿手工编辑。",
        "> 第二次进入学习**只看这一页**，不要打开上一篇已答完的课文。",
        "",
        f"- 当前天数：**Day {day} / {LAST_DAY}**",
        f"- 状态：`{status}`（{STATUS_LABEL.get(status, status)}）",
        f"- 累计完成：{len(completed)} 天",
    ]

    if status == STATUS_COMPLETED:
        lines += [
            "",
            "## 全部学习日已完成",
            "",
            "本 track 的每一天都已通过门槛，没有新课。下一期候选（工具调用 / 资料切块检索 / 流式 SSE / 间隔重复）见 `docs/ai-learning/day08-eval-and-next.md`。",
        ]
    else:
        doc = find_day_doc(docs_dir, day)
        if status == STATUS_READY:
            lines += ["", f"## 上一课已完成，请打开下一天：Day {day}"]
        else:
            lines += ["", f"## 今天要学：Day {day}"]
        lines.append("")
        if doc is None:
            lines.append("- 课文：尚未生成，请先运行 `python scripts/advance_learning_day.py`")
        else:
            lines.append(f"- 课文：`{rel_to_repo(doc)}`")
            if not doc.exists():
                lines.append(
                    "  - ⚠️ 该文件当前不存在，运行 `python scripts/advance_learning_day.py` 生成骨架"
                )
        lines += [
            "",
            "## 门槛（两关都过才能翻页）",
            f"- 小测作答：{'✅ 已提交' if progress['quiz_submitted'] else '❌ 未提交'}",
            f"- 仓库验收：{'✅ 已通过' if progress['repo_check_passed'] else '❌ 未通过'}",
            "",
            "## 翻页命令",
            "",
            "```bash",
            f"python scripts/advance_learning_day.py --record-quiz docs/ai-learning/{LOGS_DIRNAME}/day{day_pad(day)}-attempt.md --repo-check-passed",
            "```",
        ]

    lines += [
        "",
        "## 已完成天数",
        "",
        "- " + ("、".join(f"Day {d}" for d in completed) if completed else "（无）"),
        "",
        "## 相关文档",
        "",
        "- 规则（掌握门槛 / 进度字段 / 已废除的旧协议）：`docs/ai-learning/00-learning-contract.md`",
        "- 旧课 → 本仓库对照：`docs/ai-learning/bridge-day01-04.md`",
    ]
    return "\n".join(lines) + "\n"


def write_readme(progress: dict, docs_dir: Path) -> Path:
    """重写 README.md。"""
    path = docs_dir / README_NAME
    path.write_text(render_readme(progress, docs_dir), encoding="utf-8")
    return path


# --------------------------------------------------------------------------- #
# 门槛与翻页
# --------------------------------------------------------------------------- #
def gate_missing(progress: dict, allow_quiz_only: bool = False) -> list[str]:
    """返回未满足的门槛描述；空列表代表已达标。"""
    missing: list[str] = []
    if not progress["quiz_submitted"]:
        missing.append("小测未作答（quiz_submitted=false）")
    if not allow_quiz_only and not progress["repo_check_passed"]:
        missing.append("仓库验收命令未跑通（repo_check_passed=false）")
    return missing


def record_quiz(docs_dir: Path, progress: dict, src: Path) -> Path:
    """把作答文件落盘到 logs/dayNN-attempt.md，并置 quiz_submitted=true。"""
    logs_dir = docs_dir / LOGS_DIRNAME
    logs_dir.mkdir(parents=True, exist_ok=True)
    dest = logs_dir / f"day{day_pad(progress['current_day'])}-attempt.md"
    if src.resolve() != dest.resolve():
        shutil.copyfile(src, dest)
    progress["quiz_submitted"] = True
    return dest


def advance(docs_dir: Path, progress: dict) -> dict:
    """门槛已过后的翻页：记完成、天数 +1、确保下一天课文存在、重写 README。"""
    day = progress["current_day"]
    progress["completed_days"] = sorted(set(progress["completed_days"]) | {day})
    progress["quiz_submitted"] = False
    progress["repo_check_passed"] = False

    next_day = day + 1
    progress["current_day"] = next_day
    created = False
    doc_path: Path | None = None
    if next_day > LAST_DAY:
        progress["status"] = STATUS_COMPLETED
        progress["next_artifact"] = ""
    else:
        progress["status"] = STATUS_READY
        doc_path, created = ensure_day_doc(docs_dir, next_day)
        progress["next_artifact"] = rel_to_repo(doc_path)

    save_progress(docs_dir, progress)
    write_readme(progress, docs_dir)
    return {
        "completed_day": day,
        "current_day": next_day,
        "status": progress["status"],
        "doc": rel_to_repo(doc_path) if doc_path else "",
        "created": created,
    }


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="学习进度翻页（唯一权威源 docs/ai-learning/progress.json）"
    )
    parser.add_argument("--docs", default=str(DEFAULT_DOCS_DIR), help="学习文档目录")
    parser.add_argument("--sync", action="store_true", help="只重写 README，不校验门槛、不翻页")
    parser.add_argument(
        "--allow-quiz-only",
        action="store_true",
        help="过渡豁免：只要求小测，不要求仓库验收（仅用于旧 Day 4）",
    )
    parser.add_argument("--record-quiz", metavar="PATH", help="把作答文件落盘到 logs/ 并置 quiz_submitted=true")
    parser.add_argument("--repo-check-passed", action="store_true", help="标记当天仓库验收命令已跑通")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    docs_dir = Path(args.docs).resolve()

    try:
        progress = load_progress(docs_dir)
    except ProgressError as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        return 2

    changed = False
    if args.record_quiz:
        src = Path(args.record_quiz)
        if not src.exists():
            print(f"[错误] 作答文件不存在：{src}", file=sys.stderr)
            return 2
        dest = record_quiz(docs_dir, progress, src)
        print(f"[记录] 作答已落盘：{rel_to_repo(dest)}（quiz_submitted=true）")
        changed = True
    if args.repo_check_passed:
        progress["repo_check_passed"] = True
        print("[记录] repo_check_passed=true")
        changed = True

    if args.sync:
        save_progress(docs_dir, progress)
        path = write_readme(progress, docs_dir)
        print(f"[同步] 已重写入口：{rel_to_repo(path)}")
        return 0

    missing = gate_missing(progress, allow_quiz_only=args.allow_quiz_only)
    if missing:
        if changed:
            save_progress(docs_dir, progress)
        write_readme(progress, docs_dir)
        day = progress["current_day"]
        print(f"[未达标] Day {day} 还不能翻页，缺少：")
        for item in missing:
            print(f"  - {item}")
        print(f"[未达标] current_day 保持 {day}，入口仍指向该天课文。")
        return 1

    result = advance(docs_dir, progress)
    print(
        f"[已翻页] Day {result['completed_day']} 达标 → 当前课 Day {result['current_day']}"
        f"（status={result['status']}）"
    )
    if result["doc"]:
        mark = "已新建骨架" if result["created"] else "文件已存在"
        print(f"[已翻页] 下一天课文：{result['doc']}（{mark}）")
    print(f"[已翻页] 入口已重写：{rel_to_repo(docs_dir / README_NAME)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
