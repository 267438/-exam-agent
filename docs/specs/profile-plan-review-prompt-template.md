# 个人画像 + 学习计划 + 错题智能复盘 Prompt 模板

## 使用场景

这个模板用于公务员备考软件的第一条核心闭环：

1. 根据用户输入建立或更新个人备考画像。
2. 根据画像、考试目标、近期表现生成动态学习计划。
3. 根据错题信息完成结构化复盘，并给出下一轮训练安排。

后端可直接使用 `backend/app/prompts/profile_plan_review_prompt.py` 中的
`PROFILE_PLAN_REVIEW_PROMPT_TEMPLATE`。

## 变量占位

- `{{current_date}}`：当前日期，建议格式为 `YYYY-MM-DD`。
- `{{user_profile}}`：已有用户画像 JSON；没有则传 `{}`。
- `{{exam_goal}}`：目标考试、地区、岗位方向、考试日期等。
- `{{recent_performance}}`：近期模考、正确率、耗时、学习时长、计划完成情况。
- `{{wrong_questions}}`：错题列表；没有则传 `[]`。
- `{{user_request}}`：用户本次自然语言请求。

## 推荐输入示例

```json
{
  "current_date": "2026-06-18",
  "user_profile": {
    "target_exam": "省考",
    "target_region": "山东",
    "exam_date": "2026-12-15",
    "daily_available_minutes": 150,
    "current_stage": "基础学习",
    "weaknesses": ["资料分析", "申论小题"]
  },
  "exam_goal": {
    "target_score": 140,
    "target_position": "基层综合岗"
  },
  "recent_performance": {
    "mock_scores": [112, 118],
    "accuracy_by_module": {
      "资料分析": 0.58,
      "言语理解": 0.72,
      "判断推理": 0.68
    },
    "avg_daily_minutes_last_7_days": 95
  },
  "wrong_questions": [
    {
      "id": 12,
      "question": "某资料分析增长率题……",
      "user_answer": "B",
      "correct_answer": "D",
      "module": "资料分析"
    }
  ],
  "user_request": "帮我生成这周计划，并复盘这道错题"
}
```

## 推荐输出用途

- `profile_update`：保存到用户画像表。
- `study_plan.today`：展示在首页今日任务。
- `study_plan.seven_day_plan`：展示在学习计划页。
- `wrong_question_review.items`：写入错题本的 AI 分析、错因、避免方法和复习时间。
- `daily_execution`：展示“现在开始做什么”。
- `follow_up_question`：信息不足时只追问一个关键问题。

