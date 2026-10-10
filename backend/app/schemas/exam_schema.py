"""专项写接口只接收用户输入；拒绝额外身份、题版本和分数字段。"""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Target(StrictInput):
    exam: Literal["河南省考"] = "河南省考"
    year: int | None = Field(default=None, ge=2026, le=2100)
    position: Literal["未知", "市级以上", "县级以下"] = "未知"
    daily_minutes: int = Field(default=60, ge=20, le=120)
    weekly_minutes: list[int] | None = Field(default=None, min_length=7, max_length=7)
    experience: Literal["刚开始", "学过一些"] = "刚开始"


class PlanConfirm(StrictInput):
    target: Target
    basis: str = Field(min_length=64, max_length=64)
    idempotency_key: str = Field(min_length=8, max_length=100)


class DiagnosticInput(StrictInput):
    idempotency_key: str = Field(min_length=8, max_length=100)
    count: Literal[3, 12] = 12


class AttemptInput(StrictInput):
    submission_id: str = Field(min_length=8, max_length=100)
    question_id: str = Field(min_length=1, max_length=80)
    answer: Literal["A", "B", "C", "D"] | None = None
    skipped: bool = False
    reasoning: str = Field(default="", max_length=2000)
    confidence: Literal["确定", "不太确定", "猜测"] | None = None
    elapsed_seconds: int | None = Field(default=None, ge=0, le=7200)
    timing_valid: bool = False
    error_reason: Literal["知识缺口", "方法问题", "审题失误", "时间问题", "计算失误", "待确认"] = "待确认"


class HintInput(StrictInput):
    question_id: str = Field(min_length=1, max_length=80)
    level: int = Field(ge=1, le=3)


class ActionInput(StrictInput):
    action: Literal["pause", "resume", "recall", "complete"]
    text: str = Field(default="", max_length=2000)


class AdjustInput(StrictInput):
    mode: Literal["preview", "confirm"]
    reason: Literal["time", "recover", "next_week"]
    daily_minutes: int = Field(default=60, ge=20, le=120)
    expected_revision: int = Field(ge=1)
    basis: str = ""
    idempotency_key: str = Field(default="", max_length=100)


class CoachInput(StrictInput):
    question_id: str = Field(min_length=1, max_length=80)
    message: str = Field(min_length=1, max_length=1000)


class ReflectionInput(StrictInput):
    error_reason: Literal["知识缺口", "方法问题", "审题失误", "时间问题", "计算失误", "待确认"]
