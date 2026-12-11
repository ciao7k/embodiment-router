# Phase 2 verification

Date: 2026-11-15 JST. Architecture/code reviewer: Astra (`gpt-6-astra`). Implementation: backend and frontend Sol agents (`gpt-6-sol`).

**Phase 2 accepted for the bounded warehouse MVP, with the classification limitation below.** Code/offline tests and five authorized real-agent requests passed the stated safety and integration gates. Offline fixtures remain separate from actual model evidence.

## Automated evidence

Astra independently ran `.venv/bin/python -m pytest -q`: **36 passed**, with the existing upstream Starlette/AnyIO deprecation warning. `.venv/bin/python -m ruff check backend tests scripts`: **passed**. This includes all 12 Phase 1 cases and 24 additional agent/protocol cases.

Tests exercise actual temporary Relate databases for tool operations and auditing. The full offline native protocol integration runs `TestClient → OpenAIResponsesAdapter with httpx.MockTransport → query_hardware → real Relate query → function_call_output → plan_configuration → deterministic planner/validator → function_call_output → final structured response`. It asserts matching call IDs, the lower effective budget, actual Plan/AgentRun persistence and graph linkage, and aggregated usage from the fixture responses.

Other coverage includes:

- Disabled/unauthorized providers perform no transport request.
- Budget requests above the user cap cannot raise it; lower textual budgets tighten it.
- Unknown tools, execution attempts, wrong ordering, changed task IDs and invalid arguments fail closed.
- A final claim without a real Plan cannot produce a planned result. A later clarification/unsupported decision also prevents an earlier valid proposal from being activated as a completed agent plan.
- Clarification, unsupported tasks, model timeout and four-turn exhaustion are explicit outcomes.
- Two concurrent adapter conversations preserve their own function-call IDs and history.
- HTTP 401/429, refusal, incomplete responses, malformed bodies and responses over 64 KiB produce sanitized errors with no automatic retry or upstream-body/key disclosure.
- Settings load only the target project's `.env`, process environment takes precedence, and key values are excluded from settings representations.

## Code review conclusions

The adapter sends requests only to the fixed official Responses URL, with `store:false`, no parallel tool calls, strict schemas, a 1,200-output-token bound, and reasoning disabled for the chosen model. Conversation state belongs to each request; native response items and function outputs are replayed with matching IDs. The app supplies current graph task definitions and the hard hardware budget to the model. Relate connections are closed before awaiting inference.

The agent uses the same PlanningService as structured mode. Its tools never invoke execution or mutate the catalog. Actual numeric checks determine feasibility; user execution remains a separate button/API action with revalidation. AgentRun audit records persist in Relate and link to generated Plans without changing the Phase 1 schema marker or reseeding data.

The configured alias is `gpt-5.4-mini`. All five real requests returned `gpt-5.4-mini-2026-03-17`, establishing successful access for this API project on the verification date. The key was supplied privately by the user; Codex subscription tokens were not reused.

## Browser evidence

Before the key was supplied, the coordinator exercised the new natural-language page with the API key absent: prompt and budget controls are present, the missing-key reason is visible, and inference remains disabled. Structured transport still plans at synthetic cost 935. Switching back to natural-language mode clears stale plans and disables execution. A local ignored screenshot is stored at `artifacts/phase2-awaiting-key.jpg`.

The UI labels API configuration separately from verified remote access, shows real effective plan budgets for manual revalidation, retains nullable overrides, and guards stale responses. No fixture or invented language-model result is displayed as a live run.

## Authorized real API evidence

After the user saved the key and the server restarted, the coordinator made exactly **five agent requests**, producing **13 model responses** (three turns for each of four graph/planning cases, one for the unsupported case). No model request was retried, no provider fallback was used, and planning never automatically invoked simulation. Astra independently read the recorded request/response artifacts and execution/persistence evidence.

| Case | Actual interpretation and deterministic result | Agent completion |
| --- | --- | --- |
| Chinese shelf inspection | Minimum camera height 1.5 m; textual budget 900 tightened UI cap 1,000. Configuration cost 785, camera/robot height 1.56 m; all checks passed. | `planned`, Plan `feasible` |
| English object transport | Object payload 3 kg, budget 1,000. Configuration cost 935; all checks passed. | `planned`, Plan `feasible` |
| Chinese low passage | Maximum robot height 0.7 m, budget 600. Configuration cost 535, height 0.59 m; all checks passed. | `planned`, Plan `feasible` |
| Transport with budget 500 | Real planner returned no feasible configuration; failed budget check is 935 > 500. The model explained infeasibility without raising the cap. | `unsupported`, Plan `infeasible` — see limitation below |
| Flying to a roof and welding | Model preserved the unsupported goal instead of substituting warehouse transport; no tool call and no Plan. | `unsupported` |

Each of the first four cases made actual native calls to `query_hardware` then `plan_configuration`, and received real application results before its final response. The three feasible cases had no failed deterministic checks.

The coordinator explicitly clicked Execute for the transport plan in the browser. The server-produced run succeeded with **8 frames**, including pickup at 3 kg and final `released` state at x=3 m with 0 kg remaining payload. The infeasible Plan was independently sent to `/api/execute` and rejected with **HTTP 409**. After another server restart, all five AgentRun responses and the simulation Run were read back and matched their original data.

Local ignored evidence: `artifacts/phase2-live-{shelf,carry,lowpass,infeasible,unsupported}.json`, `phase2-live-execution-gate.json`, `phase2-live-simulation.json`, `phase2-live-persistence.json`, and the browser screenshot `phase2-live-carry.jpg`. No key appears in these artifacts; they are not committed as application data.

Final `./check.sh` passed: **36 pytest cases**, Ruff, dependency integrity (`pip check`), Vue TypeScript checking and Vite production build.

## Usage and cost interpretation

Returned usage totals: **25,838 input tokens + 740 output tokens = 26,578 tokens** across the five agent requests. At the published uncached standard rates of $0.75/M input and $4.50/M output, the arithmetic estimate is **$0.0227085 (about $0.023)**. This is not a verified billing charge; cached-input discounts, account credits and taxes are not reconciled here. [Official model rates](https://developers.openai.com/api/docs/models/gpt-5.4-mini).

## Known limits and next refinement

The constrained-budget case exposed coarse semantic classification: the model returned top-level `unsupported` although the application correctly produced Plan `infeasible` with the failed budget check. The browser therefore used its unsupported label, while the explanation accurately stated the budget failure and execution stayed disabled. This is an observed limitation, not a fabricated `planned/infeasible` success. A follow-up should distinguish unsupported task semantics from a supported task with unsatisfied constraints without overriding a genuine clarification/unsupported veto. No extra billed rerun was used to conceal the result.

Five targeted smoke examples establish this integration and these behaviors, not general natural-language accuracy. Ambiguous-goal clarification and adversarial/malformed provider behavior are covered offline, not exhaustively evaluated against the live model. The physical checks and discrete simulation retain the Phase 1 model limitations; this system does not control real hardware.
