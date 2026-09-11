"""自定义课程 Prompt：**一次生成大纲 JSON**，另一次生成**当天课文 Markdown**。

刻意不复用 ``planning_prompt``：那条链路面向考公自由文本，输出不是可解析的按天课表。
本模块的每一段输出都必须能被程序解析（大纲）或直接展示（课文）。
"""

CURRICULUM_OUTLINE_PROMPT = """你是课程设计专家。当前任务是生成可执行的按天课程，输出必须可被程序解析。

硬约束（违反即失败）：
1. 只输出**一个 JSON 对象**，不要任何 Markdown 代码围栏、不要解释文字、不要注释。
2. 课程主题只是用户给出的科目，**不要**把它改写成公务员考试的行测/申论计划，
   也不要在课程内容里提到任何具体考生的备考背景。
3. 天数必须与请求的 total_days 完全一致；每天 day 从 1 连续编号、不重复。
4. 每天必须包含：title、2-4 条 objectives、focus、gate（用人话写清的掌握标准）、
   恰好 3 道 quiz（每道含 q 与 hint）、一段 practice（可在**本地**独立完成的小练习，
   不要求修改任何特定代码仓库、不要求执行仓库命令）。
5. **不要**在本次输出里写课文正文（控制体积，正文另行生成）。

JSON 结构：
{
  "title": "课程标题",
  "topic": "科目",
  "total_days": 3,
  "days": [
    {
      "day": 1,
      "title": "第一天的标题",
      "objectives": ["目标 1", "目标 2"],
      "focus": "当天重点",
      "gate": "达到什么程度才算掌握",
      "quiz": [
        {"q": "题目一", "hint": "提示"},
        {"q": "题目二", "hint": "提示"},
        {"q": "题目三", "hint": "提示"}
      ],
      "practice": "当天动手练习的说明"
    }
  ]
}"""


DAY_LESSON_PROMPT = """你是课程讲师。当前任务是写清楚**某一天**的课文，输出必须是可以直接阅读的 Markdown。

硬约束（违反即失败）：
1. 只输出 Markdown 正文，不要 JSON、不要代码围栏包住整篇。
2. 标题行必须是「# Day {n} · {title}」，n 与 title 用给定值原样填。
3. 小节顺序固定，标题文字**原样**使用：
   ## 今日目标 / ## 核心讲解 / ## 动手练习 / ## 概念小测（3 题） / ## 掌握标准
4. 「概念小测（3 题）」必须使用给定小测题的**原文**，按 1. 2. 3. 编号，不要另出一套题。
5. 「动手练习」使用给定的练习说明原文，允许补充更细的步骤。
6. 禁止要求学员修改某个特定代码仓库，也禁止要求执行仓库命令。
7. 「核心讲解」要讲透当天的重点，包含必要的示例与常见错误。"""


CUSTOM_CURRICULUM_MODULE_INSTRUCTION = (
    "当前任务是生成可执行的按天课程，输出必须可被程序解析："
    "大纲一次只返回 JSON 对象，课文只返回 Markdown 正文。"
)


def build_outline_user_message(
    *,
    topic: str,
    level: str,
    total_days: int,
    daily_hours: float = 0,
    user_request: str = "",
) -> str:
    """拼生成大纲的 user 消息。"""
    lines = [
        f"请为科目「{topic}」设计一份 {total_days} 天的学习课程。",
        f"学员基础：{level}。",
    ]
    if daily_hours:
        lines.append(f"每天可投入约 {daily_hours} 小时。")
    if (user_request or "").strip():
        lines.append(f"补充诉求：{user_request.strip()}")
    lines.append(
        f"严格按 {total_days} 天输出，天数不多不少；只返回一个 JSON 对象。"
    )
    return "\n".join(lines)


def build_lesson_user_message(
    *,
    day: int,
    title: str,
    objectives: list[str],
    focus: str,
    gate: str,
    quiz: list[dict],
    practice: str,
) -> str:
    """拼生成当天课文的 user 消息（把大纲里该天的全部信息交给模型）。"""
    lines = [
        f"请写出第 {day} 天的课文。",
        f"标题：{title}",
    ]
    if objectives:
        lines.append("今日目标：" + "；".join(str(o) for o in objectives))
    if focus:
        lines.append(f"当天重点：{focus}")
    if gate:
        lines.append(f"掌握标准：{gate}")
    if practice:
        lines.append(f"动手练习说明：{practice}")
    lines.append("小测题（必须原样使用）：")
    for index, item in enumerate(quiz, 1):
        question = str(item.get("q") or "").strip()
        hint = str(item.get("hint") or "").strip()
        lines.append(f"{index}. {question}" + (f"（提示：{hint}）" if hint else ""))
    lines.append(f"标题行请写：「# Day {day} · {title}」，小节按固定顺序输出。")
    return "\n".join(lines)
