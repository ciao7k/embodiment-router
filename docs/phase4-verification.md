# Phase 4 reliability/replanning/evaluation verification

Date: 2026-11-15 JST. Status: accepted bounded reliability/replanning/evaluation milestone; all seven defined gates passed. This record covers local reliability, deterministic replanning and evaluation only. It does not claim release preparation, demo-video production, public publication or competition submission.

## Implementation review and automated checks

Astra reviewed isolation, revision gates, task-value preservation, shared execution, audit transactions and metric definitions. The coordinator's final **`./setup.sh && ./check.sh` exited successfully with 57 tests passing in 4.33 seconds**: all previous 50 plus seven Phase 4 tests. Locked installation, editable package installation, Ruff, dependency checks, frontend TypeScript checks and the Vite production build passed. Tests use real disposable Relate stores and real MuJoCo, without model inference. One third-party Starlette deprecation warning remains. This verifies the development Mac, not a clean-machine operating-system matrix.

Coverage includes context binding/revision conflicts, injected availability and budget restoration, old-Plan and wrong-engine/scene rejection, failed-Run lineage matching, real blocked-path persistence through replanning, and injected write failure after Plan insertion with complete Plan/configuration/Replan/edge rollback. Evaluation tests verify eighteen rows, complete stored evidence, no catalog contamination, null churn without a candidate, busy rejection and incomplete recovery ratios under a forced deadline.

The review corrected unfair stale-token baselines, fixed-selection failure messages that falsely implied no alternative existed, missing physical-engine/1.50 m overrides in the evaluation fixtures, misleading churn on infeasible proposals, and partial-evaluation denominators. UI review also required context-bound manual validation to use the contextual proposal path rather than the old global-only `/api/validate` result.

## Independent live HTTP evidence

The coordinator exercised the running local service and saved `artifacts/phase4-core-verification.json`. It verified duplicate context creation is rejected, an old revision cannot execute, current snapshots carry the applied context/revision, and the global graph is byte-for-byte equivalent as JSON before and after fault experiments.

For shelf inspection with a preserved 1.50 m camera requirement and budget 900, disabling `camera_usb` made the original selection invalid. Search selected `camera_stereo`, increasing synthetic cost from 785 to 865, and explicit MuJoCo execution succeeded. Budget 750 produced no feasible Plan; explicitly restoring 900 allowed a new 785-cost proposal. A failed blocked-path Run remained linked to its replan, changing only the execute request to nominal was rejected, and replaying under the actual blocked context failed again. Only an explicit user scene change to nominal permitted a clear-path execution.

## Fixed evaluation result

The live `phase4-v1` / `catalog-v1` evaluation completed **18/18 rows**, with one unsupported discrete/blocked-path comparison explicitly excluded. Astra independently inspected `artifacts/phase4-evaluation.json`.

| Scenario | Fixed selection | Search | Interpretation |
| --- | --- | --- | --- |
| Camera unavailable | Gate blocked; original selection invalid | MuJoCo succeeded, cost 865, churn 2 IDs | A real camera replacement; one removal plus one addition |
| Unrelated gripper unavailable | MuJoCo succeeded, cost 785 | MuJoCo succeeded, cost 785 | No replacement needed; churn zero |
| Sole obstacle sensor unavailable | Gate blocked | Gate blocked | No alternative provider |
| Budget tightened to 750 | Gate blocked | Gate blocked | No feasible assembly within budget |
| Budget restored to 900 | MuJoCo succeeded, cost 785 | MuJoCo succeeded, cost 785 | Recovery is possible without changing hardware |
| Blocked path | MuJoCo failed with contact | MuJoCo failed with contact | Replanning did not erase the obstacle |

The six nominal engine-comparison rows also succeeded: three tasks × discrete/MuJoCo. Across all eighteen scored rows, **13 started a simulator, 11 succeeded, two physically failed and five were gate-blocked**. Thus simulator execution success is 11/13, while end-to-end task success is 11/18; these denominators answer different questions. The 13 include three discrete baseline executions. The suite also performed one unscored blocked-path setup execution to obtain failed-Run lineage, giving **14 total simulator calls**, not thirteen.

Within the predefined three recoverable scenarios (camera outage, unrelated outage, budget restoration), fixed selection recovered **2/3**, and search recovered **3/3**. Across all six fault scenarios, the respective task outcomes were 2/6 and 3/6. This is a small synthetic regression comparison, not a general reliability estimate or statistical proof of superiority. Partial results retain coverage and do not assign a complete recovery ratio to unrun cases.

The reported suite-work duration was 832 ms on this development machine. Per-row planning and execution timings, costs, module churn, context, checks, source/candidate Plans, optional source Run/Replan audit and actual Run are retained in the report. This single observation is not a latency benchmark; suite timing is recorded before final main-store report persistence.

The result was read back through `GET /api/evaluations/{id}` identically. Its full snapshots remain meaningful after the temporary fixture database is deleted; their IDs belong to the evaluation namespace. No evaluation row was substituted for the user's active Plan/Context/Run, and the user's main catalog was unchanged.

The coordinator independently ran the documented CLI command, `.venv/bin/python scripts/evaluate_phase4.py --output artifacts/phase4-cli-verification.json`, without a custom `PYTHONPATH`. It exited zero with eighteen completed rows and reported suite work time 812 ms. This is separate from the persisted HTTP/browser reports.

## Browser evidence

The coordinator verified the final UI through agent-operated browser interactions, not an automated browser E2E suite. Context-bound source inputs/tabs were locked, with an explicit way to leave the experiment. A USB-camera fault produced the 865-cost stereo proposal without automatic execution. Fixed-selection failure was labeled as failure of the original selection, not proof that no alternative existed. Budget 750 remained infeasible, with no legacy-form shortcut to raise its cap silently.

Restoring budget while retaining the wall still produced a physical failure. Explicitly clearing the scene produced a new proposal that succeeded only after a separate execution click; an old blocked Run was not incorrectly attached to the nominal-scene replan. Context revision guards also prevent late execution responses from being displayed under newer constraints.

The browser's independent evaluation completed eighteen rows with reported suite work time 876 ms and left the active experiment unchanged. Its summary and expandable metrics exposed denominators. Local evidence is `artifacts/phase4-camera-replan.png`, `phase4-evaluation.png`, and `phase4-browser-evaluation.json`. Astra inspected the camera-replan screenshot for agreement with the API/constraint semantics.

## Restart persistence

After restarting the final service, the coordinator read back **two contexts, six replans, six Runs and two complete Evaluation reports** with matching contents. Run comparison uses current-model defaults for additive legacy fields. Seven Phase 3 Runs and one Phase 2 legacy Run also remained unchanged under that normalization. Evidence is `artifacts/phase4-persistence.json`, independently inspected by Astra. These generated artifacts and database files remain local and ignored by Git.

## Limits and remaining release work

Faults are explicitly injected local assumptions, not diagnosed hardware failures. Module search cannot navigate around a wall. Existing simplified MuJoCo assumptions still apply. The evaluation uses fixed fixtures and local warm-runtime timings; it is neither a broad benchmark nor an automated browser E2E suite. The suite deadline is cooperative between rows, with separately bounded physical runs.

This phase made **zero LLM requests**. Public GitHub publication, competition submission, demo-video production and release-oriented third-party attribution review have not been performed as part of this milestone.
