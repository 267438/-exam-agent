"""
Agent 学习进度 Schema：当前课指针、小测提交、仓库验收、翻页。
"""

from pydantic import BaseModel, Field


class LessonPayload(BaseModel):
    """当天课文视图。"""

    day: int
    title: str = ""
    path: str = ""
    content: str = ""
    exists: bool = False
    created: bool = False


class LearningProgressResponse(BaseModel):
    """当前学习进度 + 当天课文。第二次进入只看这一份。"""

    track: str
    current_day: int
    status: str
    quiz_submitted: bool
    repo_check_passed: bool
    completed_days: list[int]
    next_artifact: str = ""
    updated_at: str = ""
    lesson: LessonPayload | None = None
    advanced: bool = False
    created_next: bool = False
    repo_check_log: str = ""
    repo_check_command: str = ""


class QuizSubmitRequest(BaseModel):
    """提交当天小测作答。"""

    answers: str = Field(..., min_length=1, description="小测作答正文")


class RepoCheckRequest(BaseModel):
    """触发当天仓库验收（真正跑命令）。``passed`` 已废弃，忽略。"""

    passed: bool = Field(
        default=True,
        description="已废弃：服务端始终执行验收命令，不再采信客户端布尔值",
    )


class AdvanceRequest(BaseModel):
    """翻页请求。未过门槛时接口返回 409，不改 current_day。"""

    allow_quiz_only: bool = Field(
        default=False,
        description="过渡豁免：只要求小测。仅旧 Day 4 允许，其它天返回 400",
    )
