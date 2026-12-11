# ADR 0005 — Isolated fault contexts and fair replanning evaluation

Date: 2026-11-15 JST. Status: accepted and verified for the bounded reliability/replanning/evaluation milestone; see [verification](../phase4-verification.md). Owner: Astra (`gpt-6-astra`).

## Decision

Introduce a persistent, versioned FaultContext for a user-selected Plan. It contains the hardware budget, unavailable module IDs, fixed engine and current scene. Context creation explicitly binds the source Plan; changes append a revision. Module nodes and the reproducible catalog seed are never mutated by a fault demonstration. An unavailable overlay may remove availability, never restore a globally unavailable module.

Every context-bound execution resolves its context from the saved Plan, checks the current revision and engine/scene, then revalidates against current Relate facts plus the overlay. Omitting a context from the request cannot bypass this lookup. Old revisions receive 409. The execution snapshot records the applied context ID/revision. Changes that arrive after execution begins apply to later requests; an in-progress run retains its audited start snapshot.

Replanning preserves the source Plan's effective task values, including explicit overrides, and incorporates current graph capability requirements. Real graph-derived providers, dependencies, interfaces and conflicts still drive search. Current context budget and availability govern the new proposal. No automatic obstacle removal, task substitution or budget increase is allowed. Only an explicit user context change can restore availability, change the budget or clear an obstacle. The language agent receives no context-writing or execution tool.

The UI's main action may apply a user change and generate one deterministic proposal automatically. It never executes that proposal automatically or enters an unbounded retry/replanning loop. A feasible Plan is not a recovered task; recovery requires a later successful simulation. A known wall remains in the context even when hardware planning finds a feasible configuration.

Persist Context revisions, new Plans and Replan lineage. A Replan links its source Plan, optional matching failed Run and produced Plan. New Plan/configuration and all Replan records/edges commit together or roll back together. Source failed-Run linkage is verified through the graph's actual `EXECUTES` edge. A failed Run from another Plan or engine/scene cannot be attached as if it belonged to this attempt.

## Fair baseline

Two proposal strategies share the same graph snapshot, effective task and context:

- `fixed_configuration` revalidates the source module IDs and saves a current-revision candidate without searching or replacing hardware.
- `search` enumerates graph-supported candidates under the same constraints.

Both then pass through the same execution service. Reusing a stale Plan token is a separate safety check, not the no-replanning benchmark: its mandatory 409 would otherwise manufacture an apparent improvement. Unrelated module failure and restored budget are controls where both strategies should succeed. Removing the only obstacle sensor or making the budget too small should defeat both; a wall should remain a physical failure under both.

## Evaluation isolation and evidence

A user explicitly launches the fixed `phase4-v1` suite. It seeds a fresh temporary Relate store from the versioned synthetic catalog, uses the production Planning/Fault/Execution services, and makes no LLM call. The user's catalog and active UI context are not modified. There are eighteen rows: six nominal engine-comparison rows and twelve fixed/search rows across six fault scenarios. Unsupported discrete wall simulation is explicitly excluded.

Persist a complete Evaluation payload in the main store, including each row's context, source/candidate Plan with checks and actual Run when produced. Temporary-store IDs are evaluation-local references, not promises that the main `/api/runs` endpoint can load them. The temporary database may then be removed without losing the recorded evidence.

Report denominators explicitly. Planning feasibility uses scenario rows; simulator execution success uses simulations actually started, including discrete baselines; end-to-end task success includes gate-blocked cases in its denominator. Recovery uses a predefined three-case recoverable set per strategy, not a post-hoc selection of successful cases. Record cost, module churn and separate planning/execution latency per row. Partial/error evaluations remain partial/error and must not appear as completed successes.

One evaluation can run at a time; it has a cooperative 60-second deadline checked between rows. Each physical execution retains its own limits. The deadline can overrun by a bounded in-flight physical call; it is not native-process isolation. Fixed row/frame limits bound result size. No arbitrary fixture upload, raw Cypher, remote inference or publication endpoint is added.

## Scope and limits

This is deterministic recovery of hardware selection under declared local faults, not autonomous fault diagnosis, real device hot-swap or navigation around walls. Availability faults are user-injected facts; collision failures remain measured MuJoCo outcomes. The fixed synthetic evaluation is a regression/demo suite, not a statistical reliability benchmark. There are no package upgrades or new external APIs in this phase. Prior verified Relate/MuJoCo interfaces are reused.
