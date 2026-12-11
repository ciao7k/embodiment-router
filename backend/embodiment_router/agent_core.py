"""Provider-neutral, bounded tool loop with server-authoritative outcomes."""
import asyncio
import json
import time
from typing import Protocol
from uuid import uuid4

from fastapi import HTTPException
from pydantic import ValidationError

from .agent_models import (AgentRequest, AgentRun, AgentStatus, Interpretation, ModelAction,
                           PlanConfigurationArgs, QueryHardwareArgs, ToolCallAudit,
                           ValidateConfigurationArgs)
from .models import PlanRequest, ValidateRequest
from .service import PlanningService
from .storage import Repository

MAX_TURNS = 4
MAX_TOOL_CALLS = 4
MAX_OUTPUT_BYTES = 64 * 1024
MODEL_CALL_TIMEOUT_S = 30.0
OVERALL_TIMEOUT_S = 90.0
ALLOWED_TOOLS = frozenset({"query_hardware", "plan_configuration", "validate_configuration"})

SYSTEM_POLICY = (
    "Choose one of the task IDs in the current task catalog below. "
    "The user's budget is a hard cap. You may request a lower budget but cannot raise it. "
    "Use query_hardware before plan_configuration, using the same task_id. "
    "Use at most one tool per turn. The server validates physical constraints. "
    "Do not claim success unless plan_configuration returns a plan. "
    "If the request is ambiguous, ask one concise clarification question. "
    "If outside the listed tasks and overrides, report unsupported. "
    "Set reason to out_of_scope for goals outside the catalog, and missing_information "
    "when clarification is needed. Use constraints_infeasible only when the user's goal "
    "is supported, requirements are clear, and plan_configuration returned infeasible; "
    "in that case report planned (search completed), not unsupported. "
    "Otherwise set reason to null. A plan does not prove the user's actual goal is supported. "
    "Do not invoke execution or arbitrary queries."
)


class AdapterError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class ModelAdapter(Protocol):
    async def status(self) -> AgentStatus: ...
    async def next_action(self, messages: list[dict], *, timeout_s: float,
                          allow_tools: bool) -> ModelAction: ...


class DisabledAdapter:
    def __init__(self, reason: str = "No authorized model provider configured"):
        self.reason = reason

    async def status(self) -> AgentStatus:
        return AgentStatus(provider="disabled", enabled=False, available=False, model=None,
                           billing_mode="disabled", reason=self.reason)

    async def next_action(self, messages: list[dict], *, timeout_s: float,
                          allow_tools: bool) -> ModelAction:
        raise AdapterError("provider_disabled", "No model provider configured")


class AgentCore:
    def __init__(self, repo: Repository, planning: PlanningService, adapter: ModelAdapter):
        self.repo = repo
        self.planning = planning
        self.adapter = adapter

    async def status(self) -> AgentStatus:
        return await self.adapter.status()

    def _persist(self, run: AgentRun) -> AgentRun:
        with self.repo.connection() as conn:
            self.repo.save_agent_run(conn, run.model_dump())
        return run

    async def run(self, request: AgentRequest) -> AgentRun:
        status = await self.adapter.status()
        result = AgentRun(id=str(uuid4()), status="failed", provider=status.provider,
                          model=status.model, summary="", question=None, interpretation=None,
                          plan=None, tool_calls=[], error_code=None)
        if not status.enabled:
            result.summary = status.reason
            result.error_code = "provider_disabled"
            return self._persist(result)
        if not status.available:
            result.summary = status.reason
            result.error_code = "provider_unavailable"
            return self._persist(result)

        with self.repo.connection() as conn:
            catalog = [self.planning.task(conn, row["id"]).model_dump()
                       for row in self.repo.tasks(conn)]
        context = (SYSTEM_POLICY + " Hard budget cap (synthetic USD): " + str(request.budget)
                   + ". Current task catalog: " + json.dumps(catalog, allow_nan=False))
        messages = [{"role": "system", "content": context},
                    {"role": "user", "content": request.prompt}]
        queried_task: str | None = None
        deadline = time.monotonic() + OVERALL_TIMEOUT_S
        try:
            for _ in range(MAX_TURNS):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise AdapterError("agent_timeout", "Agent time limit exceeded")
                try:
                    action = await asyncio.wait_for(
                        self.adapter.next_action(messages, timeout_s=min(MODEL_CALL_TIMEOUT_S, remaining),
                                                 allow_tools=result.plan is None),
                        timeout=min(MODEL_CALL_TIMEOUT_S, remaining),
                    )
                except TimeoutError as exc:
                    raise AdapterError("model_timeout", "Model call timed out") from exc
                if not isinstance(action, ModelAction):
                    try:
                        action = ModelAction.model_validate(action)
                    except ValidationError as exc:
                        raise AdapterError("malformed_model_output", "Model response did not match action schema") from exc
                if len(json.dumps(action.model_dump(), allow_nan=False).encode()) > MAX_OUTPUT_BYTES:
                    raise AdapterError("model_output_too_large", "Model output exceeded 64 KB")
                if action.response_model:
                    result.model = action.response_model
                if action.usage:
                    current = result.usage or {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
                    for key in current:
                        current[key] += int(action.usage.get(key, 0))
                    result.usage = current
                if action.kind == "final":
                    final = action.final
                    assert final is not None
                    if final.status == "planned" and result.plan:
                        # Model completion does not imply that the planner found a feasible assembly.
                        result.status = (
                            "infeasible" if result.plan.status == "infeasible" else "planned"
                        )
                        result.summary = final.summary or "Deterministic plan generated"
                        result.error_code = None
                    elif final.status == "needs_clarification":
                        if not final.question:
                            raise AdapterError("malformed_model_output", "Clarification needs a question")
                        result.status = "needs_clarification"
                        result.summary = final.summary
                        result.question = final.question
                    elif final.status == "unsupported":
                        # Correct a mislabeled constraint failure only with both an
                        # explicit reason and deterministic evidence. Never infer scope
                        # from the existence of a Plan or keywords in the summary.
                        result.status = (
                            "infeasible"
                            if final.reason == "constraints_infeasible"
                            and final.question is None
                            and result.plan is not None
                            and result.plan.status == "infeasible"
                            else "unsupported"
                        )
                        result.summary = final.summary
                    else:
                        raise AdapterError("missing_plan", "Model reported a plan without using planning tools")
                    return self._persist(result)

                tool = action.tool
                assert tool is not None
                start = time.monotonic()
                if len(result.tool_calls) >= MAX_TOOL_CALLS:
                    raise AdapterError("tool_limit", "Tool call limit exceeded")
                try:
                    if tool.name not in ALLOWED_TOOLS:
                        raise AdapterError("tool_not_allowed", f"Tool {tool.name} is not allowed")
                    if result.plan is not None:
                        raise AdapterError("tool_order", "No more tools allowed after planning")
                    if tool.name == "query_hardware":
                        args = QueryHardwareArgs.model_validate(tool.arguments)
                        if queried_task is not None and queried_task != args.task_id:
                            raise AdapterError("task_changed", "Task ID changed after hardware query")
                        tool_result = self.planning.query_hardware(args.task_id)
                        queried_task = args.task_id
                        summary = f"Queried graph for {args.task_id}: {len(tool_result['modules'])} modules"
                    elif tool.name == "plan_configuration":
                        args = PlanConfigurationArgs.model_validate(tool.arguments)
                        if queried_task is None or queried_task != args.task_id:
                            raise AdapterError("tool_order", "Query hardware for the same task first")
                        effective_budget = min(request.budget, args.requested_budget) if args.requested_budget is not None else request.budget
                        plan = self.planning.plan(PlanRequest(task_id=args.task_id,
                                                              budget=effective_budget,
                                                              overrides=args.overrides))
                        result.plan = plan
                        result.interpretation = Interpretation(task_id=args.task_id, overrides=args.overrides)
                        tool_result = {"plan": plan.model_dump(), "effective_budget": effective_budget}
                        summary = f"Plan {plan.status}; validated budget cap {effective_budget:g}"
                    else:
                        args = ValidateConfigurationArgs.model_validate(tool.arguments)
                        if queried_task is None or queried_task != args.task_id:
                            raise AdapterError("tool_order", "Query hardware for the same task first")
                        tool_result = self.planning.validate(ValidateRequest(
                            task_id=args.task_id, module_ids=args.module_ids,
                            budget=request.budget, overrides=args.overrides))
                        summary = f"Validation {'passed' if tool_result['validation']['valid'] else 'failed'}"
                    result.tool_calls.append(ToolCallAudit(name=tool.name, arguments=args.model_dump(),
                                                            status="completed", result_summary=summary,
                                                            duration_ms=int((time.monotonic() - start) * 1000)))
                    if action.history_items:
                        messages.append({"role": "response_items", "items": action.history_items})
                    else:
                        messages.append({"role": "assistant_tool_call", "name": tool.name,
                                         "arguments": tool.arguments, "call_id": tool.call_id,
                                         "item_id": tool.item_id})
                    messages.append({"role": "tool", "name": tool.name, "call_id": tool.call_id,
                                     "content": json.dumps(tool_result, allow_nan=False)})
                except (AdapterError, ValidationError, HTTPException) as exc:
                    code = (exc.code if isinstance(exc, AdapterError) else
                            "invalid_tool_arguments" if isinstance(exc, ValidationError) else "tool_request_failed")
                    result.tool_calls.append(ToolCallAudit(name=tool.name[:100], arguments={},
                                                            status="failed", result_summary=f"Rejected tool call ({code})",
                                                            duration_ms=int((time.monotonic() - start) * 1000)))
                    raise AdapterError(code, f"Tool call failed: {tool.name}") from exc
            raise AdapterError("turn_limit", "Model did not finish within four turns")
        except AdapterError as exc:
            result.status = "failed"
            result.summary = str(exc)
            result.error_code = exc.code
            return self._persist(result)
        except Exception:
            # Do not log raw model output, prompts, or secrets in public audit/error responses.
            result.status = "failed"
            result.summary = "Agent failed unexpectedly"
            result.error_code = "agent_error"
            return self._persist(result)
