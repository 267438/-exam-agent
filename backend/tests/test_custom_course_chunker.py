"""
自定义课程切块单元测试（不连库、不调 LLM）。

运行：
    cd backend && python tests/test_custom_course_chunker.py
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

from app.services.custom_course_chunker import chunk_lesson, chunk_material  # noqa: E402

FAILURES: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    print(f"{'PASS' if condition else 'FAIL'} | {label}{('  ' + detail) if detail and not condition else ''}")
    if not condition:
        FAILURES.append(label)


def main() -> int:
    # 1. 资料含 ## 标题 → 至少切成 2 块
    md = """## 第一节 变量

变量是存储数据的容器。

## 第二节 循环

循环用于重复执行。
"""
    blocks = chunk_material("笔记.md", md)
    check("资料按 ## 切成 ≥2 块", len(blocks) >= 2, f"实际 {len(blocks)}")
    check(
        "资料块元信息正确",
        all(
            b["origin"] == "material"
            and b["day"] is None
            and b["section_type"] == "material"
            for b in blocks
        ),
    )
    check("资料 seq 从 1 连续", [b["seq"] for b in blocks] == list(range(1, len(blocks) + 1)))

    # 2. 无标题长文 → 打包且单块 ≤ 800
    long_text = "\n\n".join(f"这是第 {i} 段内容。" + "啊" * 120 for i in range(1, 21))
    packed = chunk_material("长文.txt", long_text)
    check("无标题长文被切块", len(packed) >= 2, f"实际 {len(packed)}")
    check(
        "单块 ≤800 字（允许末块更短）",
        all(len(b["content"]) <= 800 for b in packed),
        f"最大 {max(len(b['content']) for b in packed)}",
    )

    # 3. 讲义小测题卡不含答案
    lesson_md = """## 今日目标

掌握变量。

## 知识点一：变量

内容...

## 动手练习

写一个变量。
"""
    quiz = [
        {
            "question": "下列哪个是变量声明？",
            "options": [
                {"key": "A", "text": "int a;"},
                {"key": "B", "text": "if"},
                {"key": "C", "text": "for"},
                {"key": "D", "text": "while"},
            ],
            "answer": "A",
            "explanation": "A 是变量声明。",
        }
    ]
    lesson_chunks = chunk_lesson(3, lesson_md, quiz)
    question_chunks = [c for c in lesson_chunks if c["section_type"] == "question"]
    knowledge_chunks = [c for c in lesson_chunks if c["section_type"] == "knowledge"]
    exercise_chunks = [c for c in lesson_chunks if c["section_type"] == "exercise"]

    check("讲义含 knowledge 块", len(knowledge_chunks) >= 1)
    check("「动手练习」归 exercise", len(exercise_chunks) == 1)
    check("小测题单独成卡", len(question_chunks) == 1)
    check(
        "题卡不含「正确答案」与解析",
        all(
            "正确答案" not in c["content"] and "A 是变量声明。" not in c["content"]
            for c in question_chunks
        ),
        question_chunks[0]["content"] if question_chunks else "",
    )
    check(
        "knowledge 锚点格式",
        knowledge_chunks[0]["anchor"] == "day3:knowledge:1",
        knowledge_chunks[0]["anchor"] if knowledge_chunks else "",
    )
    check(
        "question 锚点格式",
        question_chunks[0]["anchor"] == "day3:question:1",
        question_chunks[0]["anchor"] if question_chunks else "",
    )

    print()
    if FAILURES:
        print(f"❌ {len(FAILURES)} 项失败: {FAILURES}")
        return 1
    print("[OK] 全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
