"""学习进度状态机：达标翻页、保证下一天课文存在、渲染入口。

权威进度源：``docs/ai-learning/progress.json``
唯一入口：``docs/ai-learning/README.md``（由本模块生成）

CLI（``scripts/advance_learning_day.py``）与 ``/api/learning/*`` 都走这里，
禁止在 Agent 里写文件或改 ``current_day``。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

# backend/app/services/this.py → 仓库根
REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DOCS_DIR = REPO_ROOT / "docs" / "ai-learning"
DOCS_DIR_ENV = "LEARNING_DOCS_DIR"

TRACK = "exam-agent-repair"
PROGRESS_NAME = "progress.json"
README_NAME = "README.md"
LOGS_DIRNAME = "logs"

STATUS_IN_PROGRESS = "in_progress"
STATUS_READY = "ready_for_next"  # 旧值，读入时归一成 in_progress
STATUS_COMPLETED = "completed"
LOCK_NAME = ".progress.lock"
QUIZ_MIN_ANSWERS = 3
CHECK_TIMEOUT_SEC = 120
ALLOW_QUIZ_ONLY_DAY = 4
_QUIZ_NUMBERED = re.compile(r"(?m)^\s*(?:第\s*)?\d+\s*[\.、\)）\:：]\s*")

STATUS_LABEL = {
    STATUS_IN_PROGRESS: "当天未达标",
    STATUS_READY: "上一课门槛已过，下一天文件应存在",
    STATUS_COMPLETED: "该 track 全部完成",
}

# 每天必须有「掌握门槛」和「验收命令」，否则不算完成。
# check 给课文展示；check_cwd + check_code/check_args 给 subprocess 真跑（避免 Windows 上 cd && 失败）。
DAY_SPECS: dict[int, dict] = {
    1: {
        "slug": "ai-learning-day01",
        "title": "Day 1 · LLM 基础 + Agent 核心概念 + Prompt Engineering",
        "gate": "能指出 Token、温度、Zero-shot/Few-shot/CoT 在本仓库对应的位置",
        "check": 'cd backend && python -c "from app.services.prompt_service import build_system_prompt; print(\'ok\')"',
        "check_cwd": "backend",
        "check_code": "from app.services.prompt_service import build_system_prompt; print('ok')",
        "focus": "Prompt 组装与公共/模块 prompt 分层（对照 bridge-day01-04.md）",
    },
    2: {
        "slug": "ai-learning-day02",
        "title": "Day 2 · Token / 上下文窗口 / API 调用与采样参数",
        "gate": "能说明 max_history_turns 截断策略，以及 TASK_TEMPERATURE 按模块分档",
        "check": 'cd backend && python -c "from app.services.llm_service import resolve_temperature; print(resolve_temperature(\'行测\'))"',
        "check_cwd": "backend",
        "check_code": "from app.services.llm_service import resolve_temperature; print(resolve_temperature('行测'))",
        "focus": "router_service 历史裁剪 + llm_service 温度路由与错误分类",
    },
    3: {
        "slug": "ai-learning-day03",
        "title": "Day 3 · Agent 架构全景：感知→推理→行动→记忆",
        "gate": "能指出 orchestrator 如何分发，以及 runtime 共用执行路径",
        "check": 'cd backend && python -c "from app.agents.orchestrator_agent import orchestrator; print(\'ok\')"',
        "check_cwd": "backend",
        "check_code": "from app.agents.orchestrator_agent import orchestrator; print('ok')",
        "focus": "orchestrator_agent 分发 + agents/runtime.py 共用调用",
    },
    4: {
        "slug": "ai-learning-day04",
        "title": "Day 4 · Embedding 与向量检索基础（对照本仓库资料模块）",
        "gate": "能指出 material_service 仍是占位，并说明一期为什么不上向量库",
        "check": 'cd backend && python -c "from app.services.material_service import material_service; print(\'ok\')"',
        "check_cwd": "backend",
        "check_code": "from app.services.material_service import material_service; print('ok')",
        "focus": "material_service 占位；对照 bridge 表的 Embedding/RAG 行",
    },
    5: {
        "slug": "day05-shared-runtime",
        "title": "Day 5 · 共用 Agent 运行时与温度路由",
        "gate": "能指出修改前六份 run() 的重复行，并说明温度路由表为什么这样分档",
        "check": 'cd backend && python -c "from app.agents.orchestrator_agent import orchestrator; print(\'ok\')"',
        "check_cwd": "backend",
        "check_code": "from app.agents.orchestrator_agent import orchestrator; print('ok')",
        "focus": "六份复制逻辑收敛到 agents/runtime.py；llm_service 按 module 取温度；LLM 错误分成 401/503/500 三类",
    },
    6: {
        "slug": "day06-profile-memory",
        "title": "Day 6 · 档案持久化与 Prompt 注入",
        "gate": "先 PUT /api/profile 写入「省考 / 数量关系薄弱」，再问 /api/chat「今天学什么」，回复必须出现数量关系或等价表述",
        "check": 'cd backend && python -c "from app.main import create_app; print(len(create_app().routes))"',
        "check_cwd": "backend",
        "check_code": "from app.main import create_app; print(len(create_app().routes))",
        "focus": "user_profiles 落库；build_system_prompt 注入【学习者档案】；无档案时明确声明不知道",
    },
    7: {
        "slug": "day07-plan-and-review",
        "title": "Day 7 · 计划与错题闭环",
        "gate": "/api/plan/generate 与 /api/review/analyze 各落库一行，且 GET /list 能查出来",
        "check": "cd backend && python tests/test_plan_review_api.py",
        "check_cwd": "backend",
        "check_args": ["tests/test_plan_review_api.py"],
        "focus": "两个 API 接真实 LLM 并落库；Agent 只返回文本，保存动作留在 service；聊天按模块注入最近计划 / 错因",
    },
    8: {
        "slug": "day08-eval-and-next",
        "title": "Day 8 · 黄金集与课程收口",
        "gate": "test_prompt_service + test_plan_review_api 全通过；黄金集冒烟 8/8 非空（有 key 时）",
        "check": "cd backend && python tests/test_prompt_service.py",
        "check_cwd": "backend",
        "check_args": ["tests/test_prompt_service.py"],
        "focus": "8 条黄金题 + 冒烟脚本；冻结清单（Day 9 前不上 MCP / 多 Agent / LangGraph）",
    },
}

LAST_DAY = max(DAY_SPECS)


class ProgressError(Exception):
    """progress.json 缺失或不可解析。"""


class GateNotPassed(Exception):
    """门槛未过，禁止翻页。"""

    def __init__(self, missing: list[str], current_day: int):
        self.missing = missing
        self.current_day = current_day
        super().__init__(
            f"Day {current_day} 还不能翻页：" + "；".join(missing)
        )


class RepoCheckFailed(Exception):
    """当天验收命令退出码非 0。"""

    def __init__(self, current_day: int, command: str, returncode: int, log: str):
        self.current_day = current_day
        self.command = command
        self.returncode = returncode
        self.log = log
        super().__init__(f"Day {current_day} 仓库验收未通过（退出码 {returncode}）")


class _ProgressFileLock:
    """跨进程互斥，避免 CLI / API / Streamlit 同时改 progress.json。"""

    def __init__(self, path: Path):
        self.path = path
        self._fh = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = open(self.path, "a+b")
        if self._fh.tell() == 0:
            self._fh.write(b"0")
            self._fh.flush()
        self._fh.seek(0)
        if sys.platform == "win32":
            import msvcrt

            msvcrt.locking(self._fh.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(self._fh.fileno(), fcntl.LOCK_EX)
        return self

    def __exit__(self, *exc):
        if self._fh is None:
            return False
        try:
            self._fh.seek(0)
            if sys.platform == "win32":
                import msvcrt

                msvcrt.locking(self._fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._fh.fileno(), fcntl.LOCK_UN)
        finally:
            self._fh.close()
            self._fh = None
        return False


def progress_lock(docs_dir: Path) -> _ProgressFileLock:
    """对 docs 目录下的进度文件加排他锁。"""
    return _ProgressFileLock(docs_dir / LOCK_NAME)


# --------------------------------------------------------------------------- #
# 路径
# --------------------------------------------------------------------------- #
def resolve_docs_dir(docs_dir: Path | str | None = None) -> Path:
    """解析学习文档目录：显式参数 > 环境变量 > 仓库默认路径。"""
    if docs_dir is not None:
        return Path(docs_dir).resolve()
    env = os.environ.get(DOCS_DIR_ENV, "").strip()
    if env:
        return Path(env).resolve()
    return DEFAULT_DOCS_DIR


def day_pad(day: int) -> str:
    """把天数格式化成两位，如 5 -> '05'。"""
    return f"{int(day):02d}"


def rel_to_repo(path: Path) -> str:
    """转成仓库根相对路径（posix 分隔符），便于在 Markdown 里贴。"""
    try:
        return path.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return path.as_posix()


# --------------------------------------------------------------------------- #
# 读写
# --------------------------------------------------------------------------- #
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
    status = data.get("status") or STATUS_IN_PROGRESS
    if status == STATUS_READY:
        status = STATUS_IN_PROGRESS
    data["status"] = status
    data.setdefault("next_artifact", "")
    data.setdefault("updated_at", "")
    return data


def save_progress(docs_dir: Path, progress: dict) -> Path:
    """写回 progress.json（updated_at 由脚本盖章）。"""
    progress["updated_at"] = date.today().isoformat()
    path = docs_dir / PROGRESS_NAME
    path.write_text(
        json.dumps(progress, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return path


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
    """生成下一天课文的骨架（正文可由教练补全，但文件必须存在）。"""
    pad = day_pad(day)
    return f"""# {spec['title']}

> 本文件由学习进度服务生成的**骨架**，正文可由教练在同一次会话中补全。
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
    """确保第 day 天课文存在；已有文件不覆盖，缺失则写骨架。返回 (路径, 是否新建)。"""
    spec = DAY_SPECS.get(day)
    if spec is None:
        raise ProgressError(f"课程表里没有 Day {day}，无法生成课文骨架")

    for candidate in sorted(docs_dir.glob(f"day{day_pad(day)}-*.md")):
        return candidate, False
    legacy = docs_dir / f"ai-learning-day{day_pad(day)}.md"
    if legacy.exists():
        return legacy, False

    path = docs_dir / f"{spec['slug']}.md"
    if path.exists():
        return path, False
    path.write_text(build_skeleton(day, spec), encoding="utf-8")
    return path, True


def _title_from_content(content: str, day: int) -> str:
    """从课文首个一级标题取标题，否则回落到课程表。"""
    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            return stripped[2:].strip()
    spec = DAY_SPECS.get(day) or {}
    return spec.get("title") or f"Day {day}"


def build_lesson_view(docs_dir: Path, day: int, created: bool = False) -> dict:
    """组装给前端/API 的当天课文视图。"""
    spec = DAY_SPECS.get(day) or {}
    path = find_day_doc(docs_dir, day)
    exists = bool(path and path.exists())
    content = path.read_text(encoding="utf-8") if exists else ""
    title = _title_from_content(content, day) if exists else spec.get("title", f"Day {day}")
    return {
        "day": day,
        "title": title,
        "path": rel_to_repo(path) if path else "",
        "content": content,
        "exists": exists,
        "created": created,
    }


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


def split_quiz_answers(text: str) -> list[str]:
    """拆成小题答案：优先 1. / 1、 编号，其次空行分段。"""
    raw = (text or "").strip()
    if not raw:
        return []
    numbered = [part.strip() for part in _QUIZ_NUMBERED.split(raw) if part.strip()]
    if len(numbered) >= QUIZ_MIN_ANSWERS:
        return numbered
    blocks = [block.strip() for block in re.split(r"\n\s*\n", raw) if block.strip()]
    return blocks


def require_quiz_answers(text: str) -> str:
    """校验至少 3 题作答，否则抛 ProgressError。"""
    cleaned = (text or "").strip()
    if not cleaned:
        raise ProgressError("小测作答不能为空")
    parts = split_quiz_answers(cleaned)
    if len(parts) < QUIZ_MIN_ANSWERS:
        raise ProgressError(
            f"小测至少作答 {QUIZ_MIN_ANSWERS} 题（用 1. 2. 3. 编号或空行分隔），"
            f"当前识别到 {len(parts)} 题"
        )
    return cleaned


def record_quiz_text(docs_dir: Path, progress: dict, answers: str) -> Path:
    """把作答正文落盘到 logs/dayNN-attempt.md，并置 quiz_submitted=true。"""
    cleaned = require_quiz_answers(answers)
    logs_dir = docs_dir / LOGS_DIRNAME
    logs_dir.mkdir(parents=True, exist_ok=True)
    dest = logs_dir / f"day{day_pad(progress['current_day'])}-attempt.md"
    dest.write_text(cleaned, encoding="utf-8")
    progress["quiz_submitted"] = True
    return dest


def record_quiz(docs_dir: Path, progress: dict, src: Path) -> Path:
    """把作答文件落盘到 logs/dayNN-attempt.md，并置 quiz_submitted=true。"""
    return record_quiz_text(docs_dir, progress, src.read_text(encoding="utf-8"))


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
        progress["status"] = STATUS_IN_PROGRESS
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


def execute_repo_check(day: int) -> dict:
    """真正跑当天 DAY_SPECS 里的验收命令（不信调用方口头声明）。"""
    spec = DAY_SPECS.get(day)
    if spec is None:
        raise ProgressError(f"课程表里没有 Day {day}，无法运行验收命令")
    cwd = REPO_ROOT / spec.get("check_cwd", "backend")
    if not cwd.is_dir():
        raise ProgressError(f"验收工作目录不存在：{cwd}")
    if spec.get("check_code"):
        cmd = [sys.executable, "-c", str(spec["check_code"])]
    else:
        cmd = [sys.executable, *[str(a) for a in (spec.get("check_args") or [])]]
    if len(cmd) < 2:
        raise ProgressError(f"Day {day} 没有可执行的验收命令")
    display = str(spec.get("check") or " ".join(cmd))
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=CHECK_TIMEOUT_SEC,
            encoding="utf-8",
            errors="replace",
        )
    except subprocess.TimeoutExpired as exc:
        return {
            "passed": False,
            "command": display,
            "returncode": -1,
            "log": f"验收命令超时（{CHECK_TIMEOUT_SEC}s）\n{exc}",
        }
    log = ((proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")).strip()
    return {
        "passed": proc.returncode == 0,
        "command": display,
        "returncode": proc.returncode,
        "log": log[-4000:],
    }


def resolve_allow_quiz_only(progress: dict, allow_quiz_only: bool) -> bool:
    """allow_quiz_only 只对旧 Day 4 生效；其它天传入则报错。"""
    if not allow_quiz_only:
        return False
    day = int(progress["current_day"])
    if day != ALLOW_QUIZ_ONLY_DAY:
        raise ProgressError(
            f"allow_quiz_only 仅适用于旧 Day {ALLOW_QUIZ_ONLY_DAY}，当前是 Day {day}"
        )
    return True


def _progress_payload(
    docs_dir: Path,
    progress: dict,
    *,
    created: bool = False,
    advanced: bool = False,
    repo_check_log: str = "",
    repo_check_command: str = "",
) -> dict:
    """把 progress.json 转成 API / UI 共用的响应字典。"""
    day = progress["current_day"]
    status = progress["status"]
    lesson = None
    if status != STATUS_COMPLETED:
        lesson = build_lesson_view(docs_dir, day, created=created)
    return {
        "track": progress.get("track", TRACK),
        "current_day": day,
        "status": status,
        "quiz_submitted": bool(progress["quiz_submitted"]),
        "repo_check_passed": bool(progress["repo_check_passed"]),
        "completed_days": list(progress["completed_days"]),
        "next_artifact": progress.get("next_artifact") or "",
        "updated_at": progress.get("updated_at") or "",
        "lesson": lesson,
        "advanced": advanced,
        "created_next": created,
        "repo_check_log": repo_check_log,
        "repo_check_command": repo_check_command,
    }


def get_current(docs_dir: Path | str | None = None) -> dict:
    """读取当前课指针与课文正文。第二次进入只看这个结果。"""
    docs = resolve_docs_dir(docs_dir)
    with progress_lock(docs):
        progress = load_progress(docs)
        return _progress_payload(docs, progress)


def submit_quiz(answers: str, docs_dir: Path | str | None = None) -> dict:
    """提交当天小测作答并落盘。"""
    docs = resolve_docs_dir(docs_dir)
    with progress_lock(docs):
        progress = load_progress(docs)
        record_quiz_text(docs, progress, answers)
        save_progress(docs, progress)
        write_readme(progress, docs)
        return _progress_payload(docs, progress)


def mark_repo_check(passed: bool = True, docs_dir: Path | str | None = None) -> dict:
    """运行当天验收命令并记结果。``passed`` 参数忽略，以命令退出码为准。"""
    del passed
    docs = resolve_docs_dir(docs_dir)
    with progress_lock(docs):
        progress = load_progress(docs)
        outcome = execute_repo_check(progress["current_day"])
        progress["repo_check_passed"] = bool(outcome["passed"])
        save_progress(docs, progress)
        write_readme(progress, docs)
        payload = _progress_payload(
            docs,
            progress,
            repo_check_log=outcome["log"],
            repo_check_command=outcome["command"],
        )
    if not outcome["passed"]:
        raise RepoCheckFailed(
            progress["current_day"],
            outcome["command"],
            outcome["returncode"],
            outcome["log"],
        )
    return payload


def advance_if_ready(
    docs_dir: Path | str | None = None,
    allow_quiz_only: bool = False,
) -> dict:
    """门槛通过则翻页并返回新课；未通过抛 ``GateNotPassed``，不改 current_day。"""
    docs = resolve_docs_dir(docs_dir)
    with progress_lock(docs):
        progress = load_progress(docs)
        allowed = resolve_allow_quiz_only(progress, allow_quiz_only)
        missing = gate_missing(progress, allow_quiz_only=allowed)
        if missing:
            raise GateNotPassed(missing, progress["current_day"])
        result = advance(docs, progress)
        progress = load_progress(docs)
        return _progress_payload(
            docs,
            progress,
            created=bool(result.get("created")),
            advanced=True,
        )


def current_day_note(docs_dir: Path | str | None = None) -> str | None:
    """给聊天注入的短指针；进度文件缺失时返回 None，不影响主链路。"""
    try:
        payload = get_current(docs_dir)
    except ProgressError:
        return None
    day = payload["current_day"]
    status = payload["status"]
    if status == STATUS_COMPLETED:
        return "【当前 Agent 学习课】本 track 已全部完成，不要再把旧课文当今天的作业。"
    title = ""
    lesson = payload.get("lesson") or {}
    if lesson.get("title"):
        title = f"：{lesson['title']}"
    return (
        f"【当前 Agent 学习课】Day {day}{title}，状态 `{status}`。"
        "辅导以这一天为准，不要把已完成天数的旧课文当成今天的作业。"
    )


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="学习进度翻页（唯一权威源 docs/ai-learning/progress.json）"
    )
    parser.add_argument("--docs", default="", help="学习文档目录（缺省用仓库默认路径）")
    parser.add_argument("--sync", action="store_true", help="只重写 README，不校验门槛、不翻页")
    parser.add_argument(
        "--allow-quiz-only",
        action="store_true",
        help="过渡豁免：只要求小测，不要求仓库验收（仅用于旧 Day 4）",
    )
    parser.add_argument("--record-quiz", metavar="PATH", help="把作答文件落盘到 logs/ 并置 quiz_submitted=true")
    parser.add_argument(
        "--repo-check-passed",
        action="store_true",
        help="运行当天验收命令，通过则置 repo_check_passed=true",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    docs_dir = resolve_docs_dir(args.docs or None)

    try:
        with progress_lock(docs_dir):
            return _main_locked(args, docs_dir)
    except ProgressError as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        return 2


def _main_locked(args: argparse.Namespace, docs_dir: Path) -> int:
    try:
        progress = load_progress(docs_dir)
    except ProgressError as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        return 2

    try:
        allowed = resolve_allow_quiz_only(progress, args.allow_quiz_only)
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
        outcome = execute_repo_check(progress["current_day"])
        progress["repo_check_passed"] = bool(outcome["passed"])
        changed = True
        if outcome["passed"]:
            print(f"[记录] 验收通过：{outcome['command']}")
        else:
            print(f"[未通过] 验收失败：{outcome['command']}", file=sys.stderr)
            print(outcome["log"] or "(无输出)", file=sys.stderr)
            save_progress(docs_dir, progress)
            write_readme(progress, docs_dir)
            return 1

    if args.sync:
        save_progress(docs_dir, progress)
        path = write_readme(progress, docs_dir)
        print(f"[同步] 已重写入口：{rel_to_repo(path)}")
        return 0

    missing = gate_missing(progress, allow_quiz_only=allowed)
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
