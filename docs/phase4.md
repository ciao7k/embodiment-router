# Phase 4 — Fault contexts, replanning and evaluation

Status: accepted bounded reliability/replanning/evaluation milestone, 2026-11-15 JST; see [verification](phase4-verification.md). Design: [ADR 0005](adr/0005-isolated-replanning-and-evaluation.md). Astra owns decisions/review; Sol owns implementation; the coordinator verifies local HTTP/browser/persistence. This phase made no inference requests and performed no public publication or competition submission. Release/video preparation remains separate work.

## Context lifecycle and API

`POST /api/contexts {plan_id,engine,scenario}` returns `{context,plan}`. It binds the existing Plan to a new context at revision 1. A second attempt to bind an already-bound Plan returns 409. `GET /api/contexts/{id}` reads the context.

`FaultContext = {id,revision,source_plan_id,budget,unavailable_module_ids,engine,scenario}`. Engine is fixed at creation; scene is `nominal | blocked_path`. The discrete engine cannot accept blocked-path simulation. Plan gains nullable `context_id` and `context_revision`, defaulting to null for legacy records.

`POST /api/contexts/{id}/changes` accepts the complete desired state:

```json
{"expected_revision":1,"budget":900,"unavailable_module_ids":["camera_usb"],"scenario":"nominal"}
```

Known, unique module IDs are required (at most 16); budget must be finite and nonnegative. Version conflict returns 409, invalid values return 422. A successful change increments the revision and persists an immutable ContextRevision snapshot. Returning IDs to the available set removes only this context's overlay; globally unavailable modules stay unavailable. Restoring budget or clearing a wall is a separate explicit user change, never an implicit result of planning.

Execute requests keep their existing Plan/engine/scenario shape. The server resolves context from the persisted Plan even if the client supplies no context. A stale Plan or mismatched engine/scene is rejected before simulation. Otherwise it rereads the graph, applies the overlay and current budget, and invokes the same deterministic validator. Physics runs outside the database lock, and its execution snapshot includes context ID/revision. Unbound legacy Plans retain their earlier behavior; they belong to no fault experiment.

## Replanning and lineage

`POST /api/replan` accepts:

```json
{"plan_id":"bound-source-plan","failed_run_id":null,"expected_revision":2,"strategy":"search"}
```

Strategy defaults to `search`; `fixed_configuration` is the no-search comparator. Source task numeric values and overrides are preserved, including a 1.50 m inspection request or explicitly reduced payload. The current graph can add required capabilities. No model-provided budget cap is raised: context budget changes are direct user actions outside the LLM tool surface.

`ReplanResult = {id,context_id,context_revision,source_plan_id,source_run_id,strategy,status,plan,diff,reason}`. Status is `feasible | infeasible`, matching a real persisted Plan. `diff` contains `added_module_ids`, `removed_module_ids`, `retained_module_ids` and nullable `cost_delta`. Missing new configuration means no executable replacement; it must not be displayed as a successful recovery. Fixed-strategy failure still records which original module IDs were attempted.

`GET /api/replans/{id}` reads the persisted audit. Graph relationships are Replan→`FROM_PLAN`, →`AFTER_RUN` when supplied, →`PRODUCED_PLAN`, and Plan→`IN_CONTEXT`. The failed Run must be failed, belong to the source Plan through `EXECUTES`, and match context engine/scene. A user who explicitly clears a wall may start a new proposal under that new scene; the previous blocked Run must not be misrepresented as a failure in the new nominal scene.

New Plan/configuration, Replan and all lineage edges commit atomically. Context creation/binding and each context revision are also atomic. Injected write failure must leave no partial Plan/audit. Replanning can read an old-revision source Plan, but the resulting candidate must carry the current revision. Execution never auto-starts as a consequence of planning.

## User workflow

The dashboard explicitly starts an isolated experiment from a displayed Plan and the selected engine/scene. It shows revision, budget and injected unavailable modules separately from the global catalog. Its primary “apply changes and replan” action saves one revision then generates one proposal. If proposal generation fails after saving, the new context remains visible; it is not silently rolled back in the UI.

Show source/new selection differences, cost change, feasibility and the fact that a new proposal is awaiting explicit execution. A fixed-selection revalidation action may be used for comparison. Changing context makes the previous Plan stale; engine/scene controls cannot silently override a bound context. Failed-run evidence may only follow the matching source Plan. Any asynchronous response must still belong to the active Plan/context/revision before it changes the displayed execution state.

## Fixed evaluation

`POST /api/evaluations {suite_id:"phase4-v1"}` launches a local evaluation; `GET /api/evaluations/{id}` retrieves its complete recorded result. This action never replaces the page's active Plan/Context/Run and never calls the language agent.

| Rows | Fixture | Comparison |
| --- | --- | --- |
| 6 | Three default tasks, nominal scene | Discrete versus MuJoCo, paired by task |
| 2 | Shelf: `camera_usb` unavailable, budget 900, minimum camera 1.50 m | Fixed selection versus search; search may use stereo camera at synthetic cost 865 |
| 2 | Shelf: unrelated `gripper_heavy` unavailable | Both strategies should retain the valid 785-cost assembly |
| 2 | Shelf: sole `sensor_ir` unavailable | Both strategies should be infeasible |
| 2 | Shelf: budget tightened to 750 | Both strategies should be infeasible |
| 2 | Shelf: budget 750 then explicitly restored to 900 | Both strategies should succeed under the restored revision |
| 2 | Low passage: blocked path | Both strategies retain the wall and physically fail |

One discrete/blocked-path combination is recorded as excluded, never successful. Fault-comparison rows use MuJoCo. The three recoverable fixtures are fixed in advance: camera outage, unrelated-module outage and budget restoration. Recovery denominator is three per strategy.

`EvaluationResult = {id,suite_id,fixture_version,status,rows,metrics,excluded,reason,elapsed_ms,llm_requests}`. Fixture version starts at `catalog-v1`; status is `completed | partial | failed`; `llm_requests` is zero. Metrics use descriptive dot-separated keys and `{numerator,denominator,value}`; value is null when the denominator is zero. Exclusions contain `{case_id,engine,reason}`.

Each row contains `case_id`, `pair_id`, category (`engine_comparison | replanning`), strategy (`direct | fixed_configuration | search`), engine, scenario, nullable context, source/candidate Plan snapshots, nullable `source_run` and `replan` audit snapshots, `plan_feasible`, `execution_attempted`, `gate_blocked`, nullable full Run, reason, `planning_ms`, `execution_ms`, nullable `hardware_cost` and nullable integer `module_churn`. Failed/infeasible candidates still exercise the common execution gate; gate rejection is distinct from a simulator that started and failed. Churn is the symmetric difference of source/candidate module IDs; a swap counts as two changed IDs. No candidate means null churn/cost, not removal of every old module. The blocked-path setup Run is preserved separately from the two scored strategy outcomes and is not an extra scored row.

Metrics group by category/strategy/engine where relevant. Planning feasibility denominator is completed rows. Execution-success denominator counts actual simulator starts, while task-success denominator includes infeasible/gate-blocked rows. Recovery keeps its predefined denominator of three, but its ratio value is null until all three recoverable cases have completed; an unrun case is not counted as a failed trial. Separate `recovery_coverage` and `suite_coverage` metrics show completed/3 and completed/18. A partial result is labeled incomplete rather than compared as a full-suite success rate. Latency includes local runtime conditions and is not a statistically stable performance claim.

The evaluator creates a fresh temporary Relate fixture store and uses production planning/replanning/execution services. Complete row snapshots are persisted as an Evaluation in the user's main store before temporary data is discarded. Evaluation-local IDs must not be linked to unrelated main-store Run endpoints. This preserves audit evidence without mutating the user's catalog or creating misleading dangling links.

For an offline command-line run, use `.venv/bin/python scripts/evaluate_phase4.py --output artifacts/phase4-evaluation.json`. The CLI uses temporary stores and writes the full JSON report, without touching the live catalog. It exits zero only for a completed suite; partial/failed evaluations retain their report and exit one. The API path additionally persists the Evaluation in the live store.

## Acceptance

1. Context changes leave the global graph unchanged; experiments are isolated and revisions persist.
2. Camera outage causes a real graph-driven replacement; absent providers/insufficient budget remain honestly infeasible. Effective overrides survive all proposals.
3. Old revisions, engine/scene substitutions, unknown modules and unrelated failed Runs are rejected; explicit scene clearing is auditable. No automatic execution or new LLM tool exists.
4. Context/Plan/Replan lineage is persisted atomically, with rollback under injected write failure; execution snapshots identify applied constraints.
5. All eighteen evaluation rows use shared gates with versioned fixtures and explicit denominators/exclusions. Fixed-selection controls prevent manufactured recovery gains.
6. Browser context/replan/diff/evaluation controls match backend state, and recorded evidence survives restart. Legacy Phase 1–3 behavior remains compatible.
7. Full setup/check passes with the final test count recorded in the verification document. No paid model request, remote publication or competition submission occurs.

All seven gates passed for this defined scope. The final pipeline passed 57 tests; the verification record distinguishes browser checks, fixed-suite metrics and process-restart persistence from broader reliability claims.
