"""
``parse_llm_json`` 的解析契约单测（纯函数，不联网、不碰数据库）。

背景：2026-09-15 修完「生成 Day 5」的截断问题后暴露出第三个既有缺陷——
**剥 Markdown 围栏的正则会误吃 JSON 字符串内部的代码块**。
Day 生成的知识点正文里必然含 ```java 示例，一旦模型把整份 JSON 直接输出
（不带外层围栏），旧逻辑用 ``re.search`` 非贪婪匹配，会把内层 ```java 当成
外层包裹，整份 JSON 被替换成那段 Java 代码，报
``Expecting value: line 1 column 1 (char 0)``（真实探测日志里「原始内容」以 ``java`` 开头）。

本测试锁住三条契约：
1. 纯 JSON 直接解析成功；
2. JSON 字符串内含 ```java 代码块时仍解析成功（无论外层是否还有围栏）；
3. **真非法的 JSON（未转义引号）必须仍然报错**——不能被"容错"成成功。

运行：
    cd backend && python tests/test_llm_json_parse.py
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

from app.services.llm_plan_helper import parse_llm_json  # noqa: E402

failures: list[str] = []


def check(name: str, condition, expected=None, actual=None) -> None:
    """记录一条断言结果。"""
    if condition:
        print(f"  [PASS] {name}")
    else:
        detail = "" if expected is None else f" 期望={expected!r} 实际={actual!r}"
        print(f"  [FAIL] {name}{detail}")
        failures.append(name)


# 知识点正文里的代码块（与 Day 生成 prompt 要求的结构一致）。
# ⚠️ JSON 字符串内不能出现裸换行，因此文本形态里是 `\n` 转义序列，
# 解析后得到的才是带真实换行的 JAVA_CODE。
JAVA_CODE = "```java\npublic class RagService {\n    // 非生产代码\n}\n```"
JAVA_IN_JSON = JAVA_CODE.replace("\n", "\\n")

# 含内层代码块的裸 JSON（模型不套外层围栏时的常见形态）
PLAIN_JSON_WITH_FENCE = (
    '{"day": 5, "knowledge": [{"title": "知识点 1", '
    '"content_markdown": "#### 概念解释\\n\\n' + JAVA_IN_JSON + '"}]}'
)

# 整份被 ```json 围栏包裹、内部又含代码块
WRAPPED_JSON_WITH_FENCE = "```json\n" + PLAIN_JSON_WITH_FENCE + "\n```"

# 整份被 ``` 围栏包裹（不带 json 标注）
WRAPPED_PLAIN_FENCE = "```\n" + PLAIN_JSON_WITH_FENCE + "\n```"

# 未转义英文双引号：2026-09-15 真实报错的形态（必须继续报错）
UNESCAPED_QUOTES = (
    '{"day": 5, "review": [{"title": "Day 4 速查卡", '
    '"content": "1. **Embedding 是"语义坐标系"**：把文本映射成向量。"}]}'
)


def main() -> int:
    print("1) 纯 JSON")
    parsed = parse_llm_json('{"day": 5, "topic": "向量检索"}')
    check("解析成功", parsed.get("day") == 5, 5, parsed.get("day"))

    print("2) ★ JSON 字符串内含 ```java 代码块")
    parsed = parse_llm_json(PLAIN_JSON_WITH_FENCE)
    check("无外层围栏时解析成功", "error" not in parsed, "无 error", parsed.get("error"))
    check(
        "内层代码块内容完整保留",
        JAVA_CODE in parsed.get("knowledge", [{}])[0].get("content_markdown", ""),
    )

    print("3) 整份被 ```json 围栏包裹 + 内含代码块")
    parsed = parse_llm_json(WRAPPED_JSON_WITH_FENCE)
    check("解析成功", "error" not in parsed, "无 error", parsed.get("error"))
    check(
        "内层代码块内容完整保留",
        JAVA_CODE in parsed.get("knowledge", [{}])[0].get("content_markdown", ""),
    )

    print("4) 整份被 ``` 围栏包裹 + 内含代码块")
    parsed = parse_llm_json(WRAPPED_PLAIN_FENCE)
    check("解析成功", "error" not in parsed, "无 error", parsed.get("error"))

    print("5) 围栏前后带说明文字（模型的常见客套话）")
    parsed = parse_llm_json("好的，以下是本日内容：\n" + WRAPPED_JSON_WITH_FENCE + "\n希望对你有帮助。")
    check("解析成功", "error" not in parsed, "无 error", parsed.get("error"))
    check(
        "内层代码块内容完整保留",
        JAVA_CODE in parsed.get("knowledge", [{}])[0].get("content_markdown", ""),
    )

    print("6) 真非法的 JSON 必须继续报错（不能被容错成成功）")
    parsed = parse_llm_json(UNESCAPED_QUOTES)
    check("返回 error", "error" in parsed, "有 error", parsed.get("error"))
    print(f"         ↳ {parsed.get('error')}")
    check("raw 保留原始文本", parsed.get("raw") == UNESCAPED_QUOTES.strip())

    print("7) 空返回")
    check("空字符串报错", "error" in parse_llm_json(""))
    check("纯空白报错", "error" in parse_llm_json("   \n  "))

    print()
    if failures:
        print(f"失败 {len(failures)} 项：{failures}")
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
