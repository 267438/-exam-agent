"""
按需生成内容的强校验单测（纯函数，无需数据库）。

被校验对象是 LLM 的结构化输出。**硬失败**是关键：数量不符、答案域不对、
正文泄漏答案都会立即抛错，从而可以重试或标记 failed，
而不会像 Markdown 解析那样「静默跳过、产出空内容」。

运行：
    cd backend && python tests/test_generated_day_validate.py
"""

from __future__ import annotations

import os
import sys

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_DIR)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

from app.services.ai_learning_generation_validate import (  # noqa: E402
    normalize_generated_day,
)

failures: list[str] = []


def check(name: str, condition, expected=None, actual=None) -> None:
    """记录一条断言结果。"""
    if condition:
        print(f"  [PASS] {name}")
    else:
        detail = "" if expected is None else f" 期望={expected!r} 实际={actual!r}"
        print(f"  [FAIL] {name}{detail}")
        failures.append(name)


def expect_error(name: str, payload, day: int = 5) -> None:
    """断言该 payload 会被拒绝。"""
    try:
        normalize_generated_day(payload, day)
        check(name, False, "ValueError", "未抛错")
    except ValueError as e:
        check(name, True)
        print(f"         ↳ {e}")


def knowledge(i: int, **overrides) -> dict:
    """结构合法的知识点块。"""
    base = {
        "title": f"知识点 {i}",
        "content_markdown": "正文内容。" * 60,
        "sub_types": ["concept", "scenario", "interview"],
        "tags": ["rag"],
    }
    base.update(overrides)
    return base


def quiz(i: int, **overrides) -> dict:
    """结构合法的单选题。"""
    base = {
        "question": f"第 {i} 题",
        "options": [{"key": k, "text": f"选项{k}"} for k in "ABCD"],
        "answer": "B",
        "explanation": f"第 {i} 题解析",
    }
    base.update(overrides)
    return base


def block(title: str, content: str = "简短正文。") -> dict:
    """结构合法的普通块。"""
    return {"title": title, "content": content}


def good(day: int = 5) -> dict:
    """一份完全合法的 LLM 输出。"""
    return {
        "day": day,
        "topic": "Chunking 与 Rerank",
        "stage": "RAG",
        "difficulty": "★★☆",
        "review": [block("Day 4 速查卡")],
        "knowledge": [knowledge(1), knowledge(2), knowledge(3)],
        "exercise": [block("练习目标：实现分块")],
        "strategy": [block("学习策略说明")],
        "quiz": [quiz(1), quiz(2), quiz(3)],
    }


def main() -> int:
    # ==================== 1. 正常路径 ====================
    print("\n--- 1. 合法输出被归一化 ---")
    result = normalize_generated_day(good(5), 5)
    check("day 正确", result["day"] == 5, 5, result["day"])
    check(
        "知识点恰 3 个",
        len(result["content_json"]["knowledge"]) == 3,
        3,
        len(result["content_json"]["knowledge"]),
    )
    check("小测恰 3 题", len(result["quiz"]) == 3, 3, len(result["quiz"]))
    check(
        "答案统一大写",
        result["quiz"][0]["answer"] == "B",
        "B",
        result["quiz"][0]["answer"],
    )
    check(
        "选项固定按 A/B/C/D 排序",
        [o["key"] for o in result["quiz"][0]["options"]] == ["A", "B", "C", "D"],
        ["A", "B", "C", "D"],
        [o["key"] for o in result["quiz"][0]["options"]],
    )
    check("漏写 role 仍通过且产物不含 role", "role" not in result["quiz"][0], True, "role" in result["quiz"][0])
    check(
        "content_json 只含四类正文块",
        set(result["content_json"].keys())
        == {"review", "knowledge", "exercise", "strategy"},
        "{review, knowledge, exercise, strategy}",
        set(result["content_json"].keys()),
    )

    # ==================== 2. 子类型过滤 ====================
    print("\n--- 2. 非法 sub_types 被过滤而非报错 ---")
    payload = good(5)
    payload["knowledge"][0]["sub_types"] = ["concept", "不存在的类型"]
    result = normalize_generated_day(payload, 5)
    check(
        "只保留合法子类型",
        result["content_json"]["knowledge"][0]["sub_types"] == ["concept"],
        ["concept"],
        result["content_json"]["knowledge"][0]["sub_types"],
    )

    # ==================== 3. 各条硬失败 ====================
    print("\n--- 3. 结构与内容不合法一律拒绝 ---")

    expect_error("LLM 返回 error 键", {"error": "上游超时"})

    payload = good(5)
    payload["day"] = 6
    expect_error("串天（day 与请求不一致）", payload, 5)

    payload = good(5)
    del payload["day"]
    expect_error("缺少 day 字段", payload, 5)

    payload = good(5)
    payload["knowledge"] = [knowledge(1), knowledge(2)]
    expect_error("知识点不足 3 个", payload, 5)

    payload = good(5)
    payload["knowledge"] = [knowledge(1), knowledge(2), knowledge(3), knowledge(4)]
    expect_error("知识点超过 3 个", payload, 5)

    payload = good(5)
    payload["exercise"] = []
    expect_error("缺少动手练习", payload, 5)

    payload = good(5)
    payload["strategy"] = [block("策略 A"), block("策略 B")]
    expect_error("策略多于 1 个", payload, 5)

    payload = good(5)
    payload["review"] = []
    expect_error("缺少复习衔接", payload, 5)

    payload = good(5)
    payload["review"] = [block(f"速查卡 {i}") for i in range(3)]
    expect_error("复习衔接多于 2 个", payload, 5)

    payload = good(5)
    payload["knowledge"][2] = knowledge(3, content_markdown="太短")
    expect_error("知识点正文过短（空壳内容）", payload, 5)

    payload = good(5)
    payload["knowledge"][0] = knowledge(1, title="")
    expect_error("知识点缺标题", payload, 5)

    payload = good(5)
    payload["quiz"] = [quiz(1), quiz(2)]
    expect_error("小测不足 3 题", payload, 5)

    payload = good(5)
    payload["quiz"] = [quiz(1), quiz(2), quiz(3), quiz(4)]
    expect_error("小测超过 3 题", payload, 5)

    payload = good(5)
    payload["quiz"][1] = quiz(2, options=[{"key": k, "text": "t"} for k in "ABC"])
    expect_error("选项缺 D", payload, 5)

    payload = good(5)
    payload["quiz"][1] = quiz(
        2, options=[{"key": k, "text": "t"} for k in ("A", "B", "C", "E")]
    )
    expect_error("选项键不在 A/B/C/D 内", payload, 5)

    payload = good(5)
    payload["quiz"][0] = quiz(1, answer="E")
    expect_error("答案越界", payload, 5)

    payload = good(5)
    payload["quiz"][0] = quiz(1, answer="")
    expect_error("答案为空", payload, 5)

    payload = good(5)
    payload["quiz"][2] = quiz(3, explanation="")
    expect_error("缺少解析", payload, 5)

    payload = good(5)
    payload["quiz"][0] = quiz(1, question="")
    expect_error("缺少题干", payload, 5)

    # ==================== 4. 正文不得泄漏答案 ====================
    print("\n--- 4. 学习正文严禁出现答案线索 ---")
    for section in ("review", "knowledge", "strategy", "exercise"):
        payload = good(5)
        if section == "knowledge":
            payload["knowledge"][1] = knowledge(2, content_markdown="正确答案是 B。" * 40)
        else:
            payload[section] = [block("标题", "见正确答案 B。")]
        expect_error(f"{section} 正文含「正确答案」", payload, 5)

    # ==================== 4b. 三题角色按位置兜底，显式错乱才拒绝 ====================
    print("\n--- 4b. 三题角色 ---")
    payload = good(5)
    payload["quiz"] = [
        quiz(1, role="concept"),
        quiz(2, role="scenario"),
        quiz(3, role="exercise"),
    ]
    result = normalize_generated_day(payload, 5)
    check("显式角色与位置一致时通过", len(result["quiz"]) == 3, 3, len(result["quiz"]))
    check("归一化后丢弃 role", all("role" not in item for item in result["quiz"]), True)

    payload = good(5)
    payload["quiz"][2] = quiz(3, role="concept")
    expect_error("第 3 题显式标成 concept", payload, 5)

    payload = good(5)
    payload["quiz"][0] = quiz(1, role="")
    result = normalize_generated_day(payload, 5)
    check("空白 role 按位置兜底", "role" not in result["quiz"][0], True)

    # ==================== 5. 非 dict 输入 ====================
    print("\n--- 5. 非对象输入被拒绝 ---")
    for bad in ([], "字符串", 42, None):
        expect_error(f"输入 {type(bad).__name__} 被拒绝", bad, 5)

    print("\n" + "=" * 60)
    if failures:
        print(f"[FAILED] {len(failures)} 项未通过：")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("[OK] 生成内容校验测试全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
