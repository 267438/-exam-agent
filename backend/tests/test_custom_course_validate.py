"""
自定义课程校验器与进度推导单元测试（不连库、不调 LLM）。

运行：
    cd backend && python tests/test_custom_course_validate.py
"""

from __future__ import annotations

import os
import sys
from types import SimpleNamespace

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_DIR)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

from app.services.custom_course_errors import CustomCourseError  # noqa: E402
from app.services.custom_course_validate import (  # noqa: E402
    derive_progress,
    normalize_lesson,
    normalize_outline,
    validate_create_payload,
)

FAILURES: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    print(f"{'PASS' if condition else 'FAIL'} | {label}{('  ' + detail) if detail and not condition else ''}")
    if not condition:
        FAILURES.append(label)


def make_outline(total: int = 3) -> dict:
    return {
        "title": "测试课程",
        "total_days": total,
        "days": [
            {
                "day": i,
                "title": f"Day {i}",
                "objectives": [f"目标 {i}"],
                "estimated_minutes": 45,
            }
            for i in range(1, total + 1)
        ],
        "assumptions": [],
    }


def raises(fn, expected_status: int) -> tuple[bool, str]:
    """返回 (是否抛出期望状态码的 CustomCourseError, 消息)。"""
    try:
        fn()
    except CustomCourseError as e:
        return e.status_code == expected_status, e.message
    except Exception as e:  # noqa: BLE001
        return False, f"未预期的异常 {type(e).__name__}: {e}"
    return False, "未抛出异常"


def make_create_payload(target_days: int | None) -> SimpleNamespace:
    """构造一份最小创建请求（字段齐全，仅天数可变）。"""
    return SimpleNamespace(
        topic="测试主题",
        level=None,
        target_days=target_days,
        daily_minutes=None,
        description="",
        learner_identity="",
        materials=[],
    )


def main() -> int:
    # 4. days 不连续 → 失败
    bad = make_outline(3)
    bad["days"][2]["day"] = 4
    ok, msg = raises(lambda: normalize_outline(bad, None), 502)
    check("days 不连续 → 502", ok, msg)

    # 5. total_days=2（低于 MIN）→ 失败
    ok, msg = raises(lambda: normalize_outline(make_outline(2), None), 502)
    check("total_days 低于 3 → 502", ok, msg)

    # 5b. 天数边界（CHG-034）：用户显式填写的上限放宽到 30
    for days in (3, 29, 30):
        try:
            validate_create_payload(make_create_payload(days))
            check(f"创建 target_days={days} 通过", True)
        except Exception as e:  # noqa: BLE001
            check(f"创建 target_days={days} 通过", False, str(e))

    ok, msg = raises(lambda: validate_create_payload(make_create_payload(31)), 422)
    check("创建 target_days=31 → 422", ok, msg)

    # 5c. 未指定天数时模型自选**仍限 14**（本次不放宽自选区间，防回归）
    ok, msg = raises(lambda: normalize_outline(make_outline(15), None), 502)
    check("自选 total_days=15 → 502（沿用 14 上限）", ok, msg)

    try:
        out = normalize_outline(make_outline(30), 30)
        check("指定 30 天大纲归一成功", out["total_days"] == 30 and len(out["days"]) == 30)
    except Exception as e:  # noqa: BLE001
        check("指定 30 天大纲归一成功", False, str(e))

    # 正常大纲通过
    try:
        out = normalize_outline(make_outline(3), 3)
        check("合法大纲归一成功", out["total_days"] == 3 and len(out["days"]) == 3)
    except Exception as e:  # noqa: BLE001
        check("合法大纲归一成功", False, str(e))

    # 6. 无进度 → max_unlocked_day=0，current_day=1
    outline = normalize_outline(make_outline(3), 3)
    p = derive_progress(outline, [], "active")
    check("无进度 current_day=1", p["current_day"] == 1 and p["max_unlocked_day"] == 0)
    check("无进度 Day1 解锁", p["days"][0]["status"] == "unlocked")
    check("无进度 Day2 锁定", p["days"][1]["status"] == "locked")

    # 7. Day1 passed → current_day=2
    rows = [SimpleNamespace(day=1, passed=True, quiz_score=2, quiz_total=3)]
    p = derive_progress(outline, rows, "active")
    check("Day1 通过 current_day=2", p["current_day"] == 2 and p["max_unlocked_day"] == 1)
    check("Day1 done / Day2 unlocked", p["days"][0]["status"] == "done" and p["days"][1]["status"] == "unlocked")

    # 8. 全部通过 → current_day=total
    rows = [
        SimpleNamespace(day=d, passed=True, quiz_score=3, quiz_total=3)
        for d in (1, 2, 3)
    ]
    p = derive_progress(outline, rows, "completed")
    check("全部通过 current_day=total", p["current_day"] == 3 and p["passed_days"] == 3)
    check("全部通过无锁定", all(d["status"] == "done" for d in p["days"]))

    # 讲义：正文含「正确答案」→ 失败
    def quiz_list() -> list[dict]:
        return [
            {
                "question": f"题目 {i}",
                "options": [
                    {"key": k, "text": f"{k} 选项"} for k in ("A", "B", "C", "D")
                ],
                "answer": "B",
                "explanation": "因为 B",
            }
            for i in (1, 2, 3)
        ]

    ok, msg = raises(
        lambda: normalize_lesson(
            {"lesson_markdown": "正确答案是 B", "quiz": quiz_list()}
        ),
        502,
    )
    check("讲义含「正确答案」→ 502", ok, msg)

    ok, msg = raises(
        lambda: normalize_lesson({"lesson_markdown": "正文", "quiz": quiz_list()[:2]}),
        502,
    )
    check("小测非 3 题 → 502", ok, msg)

    try:
        norm = normalize_lesson({"lesson_markdown": "今日目标\n正文", "quiz": quiz_list()})
        check("合法讲义归一成功", len(norm["quiz"]) == 3 and norm["quiz"][0]["answer"] == "B")
    except Exception as e:  # noqa: BLE001
        check("合法讲义归一成功", False, str(e))

    print()
    if FAILURES:
        print(f"❌ {len(FAILURES)} 项失败: {FAILURES}")
        return 1
    print("[OK] 全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
