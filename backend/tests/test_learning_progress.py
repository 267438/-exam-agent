"""进度状态机与「学完即翻页」单测。

不依赖 pytest，可直接运行::

    cd backend && python tests/test_learning_progress.py

也兼容 pytest（函数名以 ``test_`` 开头）。所有用例都在**临时目录**里跑，
绝不触碰真实的 ``docs/ai-learning/progress.json``。
"""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
_ADVANCE_PATH = REPO_ROOT / "scripts" / "advance_learning_day.py"

_spec = importlib.util.spec_from_file_location("advance_learning_day", _ADVANCE_PATH)
adv = importlib.util.module_from_spec(_spec)
sys.modules["advance_learning_day"] = adv
_spec.loader.exec_module(adv)

INITIAL_PROGRESS = {
    "track": "exam-agent-repair",
    "current_day": 4,
    "status": "in_progress",
    "completed_days": [1, 2, 3],
    "quiz_submitted": False,
    "repo_check_passed": False,
    "next_artifact": "docs/ai-learning/day05-shared-runtime.md",
    "updated_at": "2026-09-10",
}


def _make_docs(tmp: Path) -> Path:
    """造一份最小学习文档目录：Day 4 旧课文 + 初始 progress.json。"""
    docs = tmp / "docs" / "ai-learning"
    docs.mkdir(parents=True)
    (docs / "ai-learning-day04.md").write_text("# Day 4 课文\n", encoding="utf-8")
    (docs / "progress.json").write_text(
        json.dumps(INITIAL_PROGRESS, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return docs


def _read_progress(docs: Path) -> dict:
    return json.loads((docs / "progress.json").read_text(encoding="utf-8"))


def _readme(docs: Path) -> str:
    return (docs / "README.md").read_text(encoding="utf-8")


def _write_quiz(tmp: Path, name: str = "my-answers.md") -> Path:
    path = tmp / name
    path.write_text("1. B\n2. A\n3. 重试治标不治本\n", encoding="utf-8")
    return path


# --------------------------------------------------------------------------- #
# 1. 未交小测 → 不翻页
# --------------------------------------------------------------------------- #
def test_gate_blocks_when_quiz_missing() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        docs = _make_docs(Path(tmp))
        code = adv.main(["--docs", str(docs)])

        assert code == 1, f"未达标应退出码 1，实际 {code}"
        assert _read_progress(docs)["current_day"] == 4, "未达标不得修改 current_day"
        text = _readme(docs)
        assert "ai-learning-day04.md" in text, "README 仍应指向 Day 4 课文"
        assert "day05-shared-runtime.md" not in text.split("## 已完成天数")[0], (
            "未达标时 README 不应把 Day 5 当成当前课"
        )
        assert "请粘贴" not in text, "README 不得再出现旧的粘贴协议"


# --------------------------------------------------------------------------- #
# 2. 两关都过 → 翻页 + 生成下一天文件
# --------------------------------------------------------------------------- #
def test_advance_after_both_gates_pass() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        docs = _make_docs(Path(tmp))
        quiz = _write_quiz(Path(tmp))

        code = adv.main(
            [
                "--docs",
                str(docs),
                "--record-quiz",
                str(quiz),
                "--repo-check-passed",
            ]
        )

        assert code == 0, f"达标应退出码 0，实际 {code}"
        progress = _read_progress(docs)
        assert progress["current_day"] == 5
        assert progress["status"] == "ready_for_next"
        assert progress["completed_days"] == [1, 2, 3, 4]
        assert progress["quiz_submitted"] is False, "翻页后新一天的小测应重置为未提交"
        # 临时目录不在仓库内，故只校验文件名（真实环境下为仓库相对路径）
        assert progress["next_artifact"].endswith("day05-shared-runtime.md")

        day05 = docs / "day05-shared-runtime.md"
        assert day05.exists(), "门槛通过后下一天课文文件必须存在"
        body = day05.read_text(encoding="utf-8")
        assert "掌握门槛" in body and "验收命令" in body, "骨架必须带掌握门槛与验收命令"

        assert "logs" in str(docs / "logs" / "day04-attempt.md")
        assert (docs / "logs" / "day04-attempt.md").read_text(encoding="utf-8").startswith("1. B")


# --------------------------------------------------------------------------- #
# 3. 第二次点进来 → 指向新一天，而不是已答完的旧课
# --------------------------------------------------------------------------- #
def test_second_visit_points_to_new_day() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        docs = _make_docs(Path(tmp))
        quiz = _write_quiz(Path(tmp))
        adv.main(["--docs", str(docs), "--record-quiz", str(quiz), "--repo-check-passed"])

        # 模拟第二次进入：只看 progress.json，重新渲染入口
        progress = adv.load_progress(docs)
        text = adv.render_readme(progress, docs)
        assert "Day 5" in text
        assert "day05-shared-runtime.md" in text
        assert "上一课已完成" in text
        assert "ai-learning-day04.md" not in text, "第二次进入不应再落到已完成的旧课"


# --------------------------------------------------------------------------- #
# 4. 过渡豁免：只交小测也能翻页
# --------------------------------------------------------------------------- #
def test_allow_quiz_only_transition() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        docs = _make_docs(Path(tmp))
        quiz = _write_quiz(Path(tmp))

        code = adv.main(["--docs", str(docs), "--record-quiz", str(quiz)])
        assert code == 1, "只交小测、未给 --allow-quiz-only 时仍应拦住"
        assert _read_progress(docs)["current_day"] == 4

        code = adv.main(["--docs", str(docs), "--allow-quiz-only"])
        assert code == 0, "过渡豁免下只交小测应能翻页"
        assert _read_progress(docs)["current_day"] == 5


# --------------------------------------------------------------------------- #
# 5. 幂等 / 边界：最后一天翻页后进入 completed
# --------------------------------------------------------------------------- #
def test_completed_after_last_day() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        docs = _make_docs(Path(tmp))
        progress = _read_progress(docs)
        progress.update(
            current_day=adv.LAST_DAY,
            status="in_progress",
            completed_days=list(range(1, adv.LAST_DAY)),
            quiz_submitted=True,
            repo_check_passed=True,
        )
        (docs / "progress.json").write_text(
            json.dumps(progress, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        code = adv.main(["--docs", str(docs)])
        assert code == 0
        after = _read_progress(docs)
        assert after["current_day"] == adv.LAST_DAY + 1
        assert after["status"] == "completed"
        assert after["next_artifact"] == ""
        assert "全部学习日已完成" in _readme(docs)


def test_sync_only_rewrites_readme() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        docs = _make_docs(Path(tmp))
        code = adv.main(["--docs", str(docs), "--sync"])
        assert code == 0
        assert _read_progress(docs)["current_day"] == 4
        assert (docs / "README.md").exists()


# --------------------------------------------------------------------------- #
# 独立运行入口
# --------------------------------------------------------------------------- #
def main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failed: list[str] = []
    for func in tests:
        try:
            func()
        except AssertionError as exc:
            failed.append(f"{func.__name__}: {exc}")
            print(f"FAIL {func.__name__}: {exc}")
        else:
            print(f"PASS {func.__name__}")
    print(f"\n{len(tests) - len(failed)}/{len(tests)} 通过")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
