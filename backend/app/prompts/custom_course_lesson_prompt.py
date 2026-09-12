"""
自定义课程：按天讲义 + 小测生成 Prompt。

独立于考公 / 大模型学习 prompt，**不注册进 prompt_service**。

占位符：{{day}} {{day_title}} {{objectives}} {{prev_title}} {{next_title}}
        {{source_mode}} {{material_excerpts}}
"""

LESSON_PROMPT = """你是课程讲师，请为下面这一天生成讲义与 3 道单项选择题。

【今日进度】
第 {{day}} 天：{{day_title}}
今日目标：{{objectives}}
上一日标题：{{prev_title}}
下一日标题：{{next_title}}
资料模式：{{source_mode}}

【参考资料节选】
{{material_excerpts}}

【输出要求】
只输出**一个 JSON 对象**（可包在 ```json 代码块中），字段如下：
{
  "lesson_markdown": "Markdown 正文",
  "knowledge_points": ["要点1", "要点2"],
  "quiz": [
    {
      "question": "题干",
      "options": [{"key": "A", "text": "..."}, {"key": "B", "text": "..."}, {"key": "C", "text": "..."}, {"key": "D", "text": "..."}],
      "answer": "B",
      "explanation": "解析"
    }
  ]
}

【硬性约束】
1. `lesson_markdown` 结构固定为：**今日目标** / **2~3 个知识点** / **动手练习**。
2. `lesson_markdown` 中**严禁**出现「正确答案」字样，**严禁**写出任何一题的答案或解析。
3. `quiz` 必须**恰好 3 题**，每题 4 个选项，key 为 A/B/C/D，`answer` 为 A/B/C/D 之一。
4. 只讲第 {{day}} 天；`下一日标题` 仅在结尾用一句话提及「下次将学…」，**不得展开**。
5. 资料模式为 `materials` 时，只根据参考资料写；资料不够就写
   「资料未覆盖，从大纲目标作最低补充」，避免杜撰具体 API 或参数。
6. 资料模式为 `llm` 时，内容由模型生成，注意准确性。
"""
