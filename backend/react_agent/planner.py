"""Model-facing actions and the stored scientific plan."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue


class PlanInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=120)
    source: Literal["request", "current_file", "history_file", "step"]
    ref: str = Field(min_length=1, max_length=1500)


class Checks(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    artifact_kinds: list[Literal["png", "csv", "json"]] = Field(default_factory=list, max_length=8)
    metadata: dict[str, JsonValue] = Field(default_factory=dict, max_length=16)
    table_columns: list[str] = Field(default_factory=list, max_length=24)


class PlanStep(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    id: str = Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_-]{0,31}$")
    goal: str = Field(min_length=1, max_length=240)
    tool: str = Field(min_length=1, max_length=80)
    inputs: list[PlanInput] = Field(max_length=24)
    depends_on: list[str] = Field(max_length=12)
    arguments: dict[str, JsonValue] | None = None
    expected: str = Field(min_length=1, max_length=300)
    checks: Checks = Field(default_factory=Checks)
    science_check: str = Field(default="", max_length=320)
    reuse_run_id: str | None = None


class SubmitPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["submit_plan"]
    steps: list[PlanStep] = Field(min_length=1, max_length=12)
    revision_reason: str = Field(default="", max_length=400)
    invalidate: list[str] = Field(default_factory=list, max_length=12)


class UpgradeToPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    action: Literal["upgrade_to_plan"]
    reason: str = Field(min_length=1, max_length=400)


class VerifyStep(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    action: Literal["verify_step"]
    step_id: str
    run_id: str
    passed: bool
    evidence: str = Field(min_length=1, max_length=600)
