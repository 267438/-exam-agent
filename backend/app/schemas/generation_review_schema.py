"""
生成内容 AI 审查的响应模型（CHG-026）。

三个审查 POST 共用 ``GenerationReviewResponse``；
讲义另有只读的 ``GET .../lessons/{day}/ai-review``，在同样的三个字段之外
再带**配置投影**（是否已配置审查模型 / 模型名），供质检面板刷新后仍在。

⚠️ 配置投影读的是 ``settings``（进程级配置），与具体行无关：
「能不能审」是部署事实，「审没审过」才在行上。前端据此决定是否渲染按钮，
这样用户在未配置时**根本看不到按钮**，而不是点下去才吃 503。

★ 字段名一律 ``ai_review*``，**不得**用 ``review``：
``GeneratedDayResponse.review`` 与前端 ``GeneratedDay.review``
已经是「复习衔接块数组」，二者混用会让复习衔接块被审查结论覆盖。
"""

from pydantic import BaseModel, Field


class ReviewIssue(BaseModel):
    """一条审查意见。"""

    severity: str = Field(default="medium", description="high / medium / low")
    category: str = Field(
        default="consistency",
        description="correctness / coverage / progression / difficulty / consistency / clarity",
    )
    target: str = Field(default="", description="定位信息，如「Day 3 / 第 2 题」")
    problem: str = Field(default="", description="问题描述")
    suggestion: str = Field(default="", description="修改建议，可为空")


class GenerationReview(BaseModel):
    """一次审查的结论（仅建议，不门控、不自动重生成）。"""

    verdict: str = Field(default="warn", description="pass / warn / fail")
    score: int = Field(default=0, description="0~100，仅展示，不参与判定")
    summary: str = Field(default="", description="一句话总评")
    issues: list[ReviewIssue] = Field(default_factory=list, description="问题清单，最多 10 条")


class GenerationReviewResponse(BaseModel):
    """审查 POST 的统一响应体。"""

    review: GenerationReview = Field(
        default_factory=GenerationReview, description="审查结论；从未审查时为空结论"
    )
    reviewed_at: str = Field(default="", description="审查时刻（ISO 字符串）")
    model: str = Field(default="", description="执行审查的模型名")


class LessonAiReviewResponse(BaseModel):
    """讲义审查的只读响应（质检面板刷新专用）。

    ★ 该接口**不经过** ``GET /lessons/{day}``：学习视图的契约是「quiz 无答案」，
    把审查结论（可能引用答案）塞进去会破坏该契约。

    ★ ``review`` 刻意是 **裸 dict 而不是 ``GenerationReview``**（CHG-026 修复）：
    服务层「从未审查」时返回 ``{}``，若声明成带默认值的模型，
    Pydantic 会把空对象**补齐成完整结论**（``verdict`` 默认 ``"warn"``），
    于是刚生成完、一次都没审过的讲义会被序列化成「有可疑点 / 评分 0」——
    前端看到的是一份**凭空的审查结论**。裸 dict 让「空」保持为空。
    这与 ``GeneratedDayResponse.ai_review`` 的类型口径一致。
    """

    review: dict = Field(default_factory=dict, description="无结论时为空对象 {}")
    reviewed_at: str = ""
    model: str = ""
    ai_review_available: bool = Field(
        default=False, description="是否已配置审查模型（读 settings，与行无关）"
    )
    ai_review_model_name: str = Field(
        default="", description="审查模型名（读 settings），供按钮旁明示"
    )
