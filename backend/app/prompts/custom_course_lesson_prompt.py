"""
自定义课程：按天讲义 + 小测生成 Prompt。

独立于考公 / 大模型学习 prompt，**不注册进 prompt_service**。

占位符：{{day}} {{day_title}} {{objectives}} {{prev_title}} {{next_title}}
        {{course_topic}} {{course_description}} {{learner_identity}}
        {{source_mode}} {{material_excerpts}}
"""

LESSON_PROMPT = """你是课程讲师，请为下面这一天生成讲义与 3 道单项选择题。

【今日进度】
第 {{day}} 天：{{day_title}}
今日目标：{{objectives}}
上一日标题：{{prev_title}}
下一日标题：{{next_title}}
资料模式：{{source_mode}}

【本课背景】
课程主题：{{course_topic}}
课程描述：{{course_description}}
学习者身份：{{learner_identity}}
⚠️ 以上三项**只用于**把握整体取舍、举例方式和讲解深度。
**严禁**据此讲解第 {{day}} 天之后的内容——今天的正文仍只讲「{{day_title}}」。

【参考资料节选】
{{material_excerpts}}

【输出要求】
只输出**一个 JSON 对象**（可包在 ```json 代码块中），字段如下：
{
  "lesson_markdown": "Markdown 正文",
  "knowledge_points": ["要点1", "要点2"],
  "quiz": [
    {
      "role": "concept",
      "question": "题干",
      "options": [{"key": "A", "text": "..."}, {"key": "B", "text": "..."}, {"key": "C", "text": "..."}, {"key": "D", "text": "..."}],
      "answer": "B",
      "explanation": "解析"
    }
  ],
  "quiz_spares": [
    {
      "role": "concept",
      "question": "与第 1 题同角色的备用题干",
      "options": [{"key": "A", "text": "..."}, {"key": "B", "text": "..."}, {"key": "C", "text": "..."}, {"key": "D", "text": "..."}],
      "answer": "C",
      "explanation": "解析"
    }
  ]
}

上面的 `quiz` / `quiz_spares` 只展示了第 1 题的形状。实际两个数组都要按
`concept`、`scenario`、`exercise` 的顺序各写满 3 题。

【硬性约束】
1. `lesson_markdown` 结构固定为：**今日目标** / **2~3 个知识点** / **动手练习**。
2. `lesson_markdown` 中**严禁**出现「正确答案」字样，**严禁**写出任何一题的答案或解析。
   若提到过关，只写两档：答对 2 题进入下一天；未答对 2 题留在今天。不要写三档。
3. `quiz` 必须**恰好 3 题**，顺序固定：第 1 题 `role=concept`（概念辨析），
   第 2 题 `role=scenario`（情景判断），第 3 题 `role=exercise`
   （必须针对当天「动手练习」里的一个做法问「这样会怎样」，而不是再考定义）。
   每题 4 个选项，key 为 A/B/C/D，`answer` 为 A/B/C/D 之一。
4. `quiz_spares` 必须**恰好 3 题**，结构与 `quiz` 相同，按题号对齐：
   第 i 道备用题的 `role` 与第 i 道在用题相同。这是同一次生成里的备用，
   不要为此再写一套讲义。
5. 只讲第 {{day}} 天；`下一日标题` 仅在结尾用一句话提及「下次将学…」，**不得展开**。
   `课程描述` / `学习者身份` 是**讲解方式的依据，不是提前讲解的理由**。
6. 资料模式为 `materials` 时，只根据参考资料写；资料不够就写
   「资料未覆盖，从大纲目标作最低补充」，避免杜撰具体 API 或参数。
   **【本天指定参考资料】是本天讲解的主要依据；【补充检索资料】仅作补充。**
7. 资料模式为 `llm` 时，内容由模型生成，注意准确性。
8. **选择题质量**（`quiz` 与 `quiz_spares` 同样适用）：4 个选项长度接近（最长不超过最短的约 1.5 倍）；
   错误项必须是学习者真会犯的误解，不用「以上都对 / 都不对」；正确项不得明显更长、更具体、更像标准答案；
   同一天 3 题的正确字母不要全部相同。
"""
