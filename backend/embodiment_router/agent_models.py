"""Typed public agent API and provider-neutral model actions."""
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .models import Overrides, Plan


class AgentModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class AgentStatus(AgentModel):
    provider: Literal["disabled", "codex_cli", "openai_responses", "ollama"]
    enabled: bool
    available: bool
    model: str | None
    billing_mode: Literal["disabled", "subscription", "api", "local"]
    reason: str


class AgentRequest(AgentModel):
    prompt: str = Field(min_length=1, max_length=2000)
    budget: float = Field(ge=0)


class Interpretation(AgentModel):
    task_id: str
    overrides: Overrides = Field(default_factory=Overrides)


class ToolCallAudit(AgentModel):
    name: str
    arguments: dict[str, Any]
    status: Literal["completed", "failed"]
    result_summary: str
    duration_ms: int = Field(ge=0)


class AgentRun(AgentModel):
    id: str
    status: Literal["planned", "infeasible", "needs_clarification", "unsupported", "failed"]
    provider: str
    model: str | None
    summary: str
    question: str | None
    interpretation: Interpretation | None
    plan: Plan | None
    tool_calls: list[ToolCallAudit]
    error_code: str | None
    usage: dict[str, int] | None = None


class ModelToolCall(AgentModel):
    name: str
    arguments: dict[str, Any]
    call_id: str | None = None
    item_id: str | None = None


class ModelFinal(AgentModel):
    status: Literal["planned", "needs_clarification", "unsupported"]
    summary: str = Field(max_length=1000)
    question: str | None = Field(default=None, max_length=500)
    # Missing reasons from older adapters must not authorize status correction.
    reason: Literal["constraints_infeasible", "out_of_scope", "missing_information"] | None = None


class ModelAction(AgentModel):
    kind: Literal["tool", "final"]
    tool: ModelToolCall | None = None
    final: ModelFinal | None = None
    history_items: list[dict[str, Any]] = Field(default_factory=list)
    response_model: str | None = None
    usage: dict[str, int] | None = None

    @model_validator(mode="after")
    def one_payload(self):
        if self.kind == "tool" and (self.tool is None or self.final is not None):
            raise ValueError("A tool action needs exactly one tool call")
        if self.kind == "final" and (self.final is None or self.tool is not None):
            raise ValueError("A final action needs exactly one final message")
        return self


class QueryHardwareArgs(AgentModel):
    task_id: str = Field(min_length=1, max_length=100)


class PlanConfigurationArgs(QueryHardwareArgs):
    overrides: Overrides = Field(default_factory=Overrides)
    requested_budget: float | None = Field(default=None, ge=0)


class ValidateConfigurationArgs(QueryHardwareArgs):
    module_ids: list[str] = Field(max_length=16)
    overrides: Overrides = Field(default_factory=Overrides)
