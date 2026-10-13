"""实战剧场请求体。客户端不能提交分数、后果或解锁状态。"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class DecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    choice_id: str = Field(min_length=1, max_length=40)
    reason: str = Field(default="", max_length=2000)
    expected_revision: int = Field(ge=1)
    client_request_id: str = Field(min_length=8, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")


class AdvanceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(ge=1)
    client_request_id: str = Field(min_length=8, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")


class FinishInput(AdvanceInput):
    pass


class EventInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["evidence_opened", "hint_used"]
    evidence_id: str | None = Field(default=None, max_length=8)
    scene_id: str | None = Field(default=None, max_length=40)
    client_request_id: str = Field(min_length=8, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
