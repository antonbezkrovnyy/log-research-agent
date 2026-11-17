"""Shared schemas (imported by both workflow and activities)."""

from typing import Literal

from pydantic import BaseModel, Field


class AgentStep(BaseModel):
    reasoning: str = Field(min_length=1)
    action: Literal["ask_human", "final"]
    question: str | None = None
    answer: str | None = None
