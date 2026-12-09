"""
首页「今日待办」聚合响应模型（CHG-037）

设计取舍（ADR D25）：
- 后端只返回**语义化 kind + 结构化事实**，**不返回 href**——前端路由是前端职责，
  后端硬编码 ``/courses/{id}`` 会造成跨层耦合。
- 「什么算今日待办」（到期判据、满分门控、2/3 过关、完成边界）必须由后端**单一出处**
  给出，前端复算必然与后端漂移。
"""

from pydantic import BaseModel, Field


# ==================== 分域事实 ====================

class TodayReview(BaseModel):
    """到期复习事实（只读汇总）。"""

    count: int = Field(default=0, description="到期未复习的知识卡张数")
    max_overdue_days: int = Field(default=0, description="最长逾期天数，0 表示今天到期")
    weak_count: int = Field(default=0, description="其中属于薄弱点的张数")


class TodayPlatform(BaseModel):
    """平台课（大模型学习）今日事实。"""

    current_day: int = Field(description="当前应学/待推进的天数")
    max_unlocked_day: int = Field(description="已满分通过的最大天数，无则 0")
    total_days: int = Field(description="课程总天数（TOTAL_DAYS = 25）")
    completed: bool = Field(description="是否已全部学完（max_unlocked_day >= total_days）")
    #: 仅 completed=False 时有值：missing / generating / pending_review / active / failed / rejected
    generation_status: str = Field(default="", description="当前天的内容就绪状态")


class TodayPublicCourse(BaseModel):
    """用户已开始的一门公开课（含已学完）。未打开过的目录课不出现。"""

    course_slug: str = Field(description="公开课 slug")
    title: str = Field(description="课程标题")
    current_day: int = Field(description="当前应学天数")
    max_unlocked_day: int = Field(description="已满分通过的最大天数，无则 0")
    total_days: int = Field(description="门控上限：可生成课为 25，既定课为写好的天数")
    completed: bool = Field(description="是否已学完")
    status: str = Field(default="", description="未完成时的当前天内容状态")
    touched_at: str = Field(default="", description="最近活动时间，用于待办排序")


class TodayCourse(BaseModel):
    """单门自定义课程的今日事实。"""

    course_id: int = Field(description="课程 ID")
    title: str = Field(description="课程标题")
    #: generating / failed / draft / active / completed
    status: str = Field(description="课程状态")
    current_day: int = Field(description="当前应学天数")
    total_days: int = Field(default=0, description="大纲总天数")
    passed_days: int = Field(default=0, description="已通过天数（计数）")
    completed: bool = Field(description="课程是否已学完")
    #: 仅 status=active 且未完成时有值：not_generated / generating / ready / failed
    lesson_status: str = Field(default="", description="当前天讲义的就绪状态")


# ==================== 待办项 ====================

class TodoItem(BaseModel):
    """一条今日待办（语义化行动项，不含 href）。

    ``href`` 与展示文案由前端按 ``kind`` 映射；未使用的字段保持 None / 默认值。
    """

    #: learn_day / course_lesson / wrong_due / recall_due / review_due
    #: learn_day 只在该公开课已开始且未学完时产出
    kind: str = Field(description="待办类型")
    plan_id: int | None = None
    estimated_minutes: int | None = None
    priority: int = Field(description="排序权重，越小越靠前（后端已排序）")
    count: int | None = Field(
        default=None, description="review_due / wrong_due / recall_due：到期条数"
    )
    max_overdue_days: int = Field(default=0, description="review_due：最长逾期天数")
    weak_count: int = Field(default=0, description="review_due：其中薄弱点张数")
    day: int | None = Field(default=None, description="learn_day / course_lesson：目标天数")
    total_days: int | None = Field(default=None, description="目标课程总天数")
    course_id: int | None = Field(
        default=None, description="course_lesson / recall_due：课程 ID"
    )
    course_title: str = Field(
        default="", description="course_lesson / recall_due：课程标题"
    )
    course_slug: str = Field(default="", description="learn_day / review_due：公开课 slug")
    #: learn_day → generation_status；course_lesson → lesson_status
    status: str = Field(default="", description="内容就绪状态")
    #: learn_day / course_lesson：当天讲义主题（公开课=路线表/进度行 topic；自建课=大纲当日标题）
    lesson_title: str = Field(default="", description="当天讲义主题，空表示未知")
    #: learn_day：当天练习目标标题（去前缀）；course_lesson：大纲首条目标
    lesson_summary: str = Field(default="", description="一句话摘要，空表示未知")
    #: learn_day / course_lesson：当天小测题量；0 表示未知或讲义未就绪
    quiz_question_count: int = Field(
        default=0, description="当天小测题量，0 表示未知或讲义未就绪"
    )


class TodayResponse(BaseModel):
    """今日待办聚合响应（★ 纯只读，无任何写入）。"""

    as_of: str = Field(description="服务端本地日期 YYYY-MM-DD，本响应内唯一的日期来源")
    platform: TodayPlatform
    reviews: TodayReview
    courses: list[TodayCourse] = Field(default_factory=list, description="全部自定义课程")
    public_courses: list[TodayPublicCourse] = Field(
        default_factory=list, description="已开始的公开课（含已学完）"
    )
    todos: list[TodoItem] = Field(default_factory=list, description="已排序的待办清单")
