# Phase 2 implementation contract

Owner: Astra. Date: 2026-11-15 JST. Runtime provider: OpenAI Responses, explicitly selected and authorized by the user; real inference requires their local API key. See [ADR 0003](adr/0003-bounded-language-agent.md).

## HTTP contract

Implemented providers are `disabled | openai_responses`. Unknown/unimplemented providers fail closed. The default model is `gpt-5.4-mini` with reasoning disabled. Checked-in configuration is disabled; the user-authorized local `.env` may enable paid use after the key is pasted.

`GET /api/agent/status` returns:

```json
{
  "provider": "disabled",
  "enabled": false,
  "available": false,
  "model": null,
  "billing_mode": "disabled",
  "reason": "Natural-language planning is disabled; structured tasks remain available."
}
```

Billing modes are `disabled | api`. This endpoint performs no inference and does not disclose credentials or account details. For the API route, `available` means local prerequisites permit an attempt, not that a key or model has passed remote verification. The reason must make this distinction clear until a real request succeeds; no status read triggers billed inference.

`POST /api/agent/plan` accepts `{prompt: string, budget: number}`. Prompt length 1–2,000, budget finite/nonnegative, extra fields forbidden. Client never selects a provider, endpoint URL, model or process command. Return:

```text
{
  id: string,
  status: "planned" | "needs_clarification" | "unsupported" | "failed",
  provider: string,
  model: string | null,
  summary: string,
  question: string | null,
  interpretation: {task_id: string, overrides: Overrides} | null,
  plan: Plan | null,
  tool_calls: [{name, arguments, status: "completed" | "failed", result_summary, duration_ms}],
  error_code: string | null
}
```

`planned` may contain a Plan whose status is `infeasible`; that is a real planning result, not an inference failure. `failed` carries an actionable sanitized error code (disabled, unavailable, timeout, malformed_output, refused, tool_rejected, limits_exceeded). Preserve request-validation HTTP 422; operational responses may consistently use a non-2xx status with a structured body if frontend and tests agree.

`GET /api/agent/runs/{id}` returns the persisted result; unknown IDs return 404. A successful agent plan continues to use the existing `/api/execute {plan_id}` endpoint and execution button. No model execution authorization exists.

## Effective task interpretation

The model gets current graph task IDs, labels, descriptions, numeric defaults and permitted overrides; it must not invent an ID or silently map unsupported actions. Supported constraints remain `min_camera_height_m`, `payload_kg`, `max_height_m` in SI. The current three task templates remain scope, with combinations representable through those overrides. Flying, general robot assembly, unsupported units/conditions or unclear physical targets must be surfaced as unsupported/clarification.

Request budget is authoritative. `requested_budget` extracted from the prompt can only lower the effective cap: `min(request.budget, requested_budget)` when supplied. Display effective values and assumptions. Do not let explanations claim the model established safety or automatically completed simulation.

## Tool contract and order

| Name | Typed arguments | Actual application operation |
| --- | --- | --- |
| `query_hardware` | `{task_id}` | Read Task→REQUIRES, Module→PROVIDES, dependencies and interfaces from Relate; return bounded facts. |
| `plan_configuration` | `{task_id, overrides, requested_budget: number|null}` | Use effective budget; call shared deterministic plan service; persist real Plan/Configuration and return checks/evidence. |
| `validate_configuration` | `{task_id, module_ids, overrides}` | Optional manual proposal check using the same current graph/validator and request budget. |

Every field in strict provider schemas is required; nullable fields express absence. `Overrides` fields may be null. Application Pydantic validation remains required regardless of provider schema guarantees. Unknown tools, extra arguments, unbounded module lists, invalid values or task mismatch are rejected. `query_hardware` must precede planning for the same task. Once a plan has been made, its interpretation is frozen for the returned result; a later model message cannot silently change it.

The model must receive actual tool results before completing. A final model claim without a real plan cannot create a `planned` result. A `planned` completion requires a real application-produced Plan; feasibility, configuration and checks derive from application state. A final clarification or unsupported decision must remain non-planned even if an earlier tool created a valid proposal; the UI must not activate that proposal for execution. A natural-language explanation may summarize physical checks but cannot overwrite them.

Provider protocol: one bounded `next_turn` operation receives the task context and prior model/tool messages and returns a typed tool call or final decision. Native providers may carry function-call IDs internally; preserve IDs when returning tool results. OpenAI Responses uses native function calls and correlates `function_call_output` items by `call_id`; use `store:false`, no parallel calls, no retries, max 1,200 output tokens per model call, and the fixed official endpoint. Do not emulate a model using regex and call it a live provider.

## Delegation

Backend Sol: extract reusable planning/validation service from HTTP closures without changing Phase 1 behavior; implement typed agent models, bounded orchestrator, selected provider adapter, safe status endpoint, additive AgentRun persistence and offline transport-contract tests. Do not perform real inference independently; the coordinator owns the user-authorized bounded smoke tests.

Frontend Sol: add natural-language mode with prompt and hard-budget controls, provider availability/cost-mode label, real tool timeline, interpreted task/constraints, clarification and error states. Reuse current graph/configuration/simulation UI and explicit execute button. Keep structured mode usable when provider is disabled. Guard stale results and never show test fixtures as live-model output.

Coordinator: load the user-supplied key from ignored local `.env` without revealing it; run the already-authorized bounded real API smoke tests and browser integration. Astra reviews protocol, semantic boundaries and actual evidence.

## Acceptance

1. Phase 1 regression tests and browser behavior remain intact.
2. Disabled state performs no inference; missing authorization, key/model or local runtime fails before a model call.
3. Recorded provider-contract tests prove valid native tool messages/results, malformed arguments, unexpected tools, refusal/incomplete output, timeout and turn/call limits. Test doubles are labeled and kept out of production selection.
4. Graph calls and deterministic checks are real, persisted and independent of the model's claimed result. Prompt attempts to skip checks or increase the budget do not bypass application enforcement.
5. Chinese/English task examples with physical values are exercised with the authorized real model; at least one infeasible request and one unsupported/ambiguous request are demonstrated.
6. Browser displays real provider/model, interpretation, actual tool calls and reusable Plan. Execution remains explicitly invoked and revalidated.
7. If real inference cannot be authorized or made available, report that specific gate as incomplete; passing offline tests is not real-model acceptance.
