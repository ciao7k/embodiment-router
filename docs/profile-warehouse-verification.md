# Warehouse profile and decision evidence verification

Date: 2026-11-15 JST. Scope: the existing three warehouse tasks only. This work adds one versioned ground assembly profile and compact decision evidence; it adds no new task domain, simulator, or real hardware control.

## Checks run

`PYTHONDONTWRITEBYTECODE=1 PYTEST_ADDOPTS='-p no:cacheprovider' ./check.sh` passed: **74 tests**, Ruff, `pip check`, Vue TypeScript check, and Vite production build. The one warning is an existing Starlette/AnyIO deprecation warning. The ground-profile extraction gate passed with 70 tests before the later legacy-record and decision-evidence tests were added. `git diff --check` passed. No paid model call was made.

All application runs used temporary stores. The existing project database and private `.env` were not modified; verification used disabled/offline adapters with no paid model calls. No commit, publication, or external submission was made.

## Ground profile and migration

Relate stores `AssemblyProfile {id:'ground_mobile', version:1, slots, validator_id}` and actual `Module-[:IN_PROFILE]->AssemblyProfile` edges. The planner queries those nodes and edges for each request. The trusted validator implementation is selected from a local allowlist; unrecognized validator metadata returns a data-integrity error. Search remains bounded to four profiles, 16 members per profile, and 65,536 total combinations before capability pruning. There is currently one installed profile.

The v1→v2 migration adds only the ground profile and membership edges in a transaction. A temporary v1-store test removed a `PROVIDES` edge and an `EXPOSES` edge, changed a module cost, then migrated: the deleted edges stayed deleted and the cost remained edited. Running seed again after v2 did not restore a deliberately deleted `IN_PROFILE` edge. A saved legacy Plan with no profile fields still executed after migration using the original ground profile.

Deleting `camera_usb-[:IN_PROFILE]->ground_mobile` made the planner select `camera_stereo` for inspection, and the old USB Plan was rejected with HTTP 409 on execution. Deleting both camera membership edges left that task without a feasible assembly. The profile version and ID are saved in Configuration and checked again at execution.

## Decision evidence and execution sources

Plans and manual `/api/validate` responses now include `decision_evidence`: an observation timestamp, the versioned profile definition, current `Task-[:REQUIRES]->Capability` triples, and actual outgoing relationship triples for the selected modules. These include provider, dependency, interface, conflict, and profile membership edges when present. The numeric task goal is the Plan's effective task snapshot; current module properties are in Configuration.modules, and each Check retains its actual value and limit.

An infeasible Plan may include `rejected_candidate`, the closest assembly evaluated by the planner. Its failed Checks explain **that candidate**; they are not a global unsatisfiability proof. A missing provider can leave no candidate to record. Execution never accepts an infeasible Plan.

Before a run, execution reloads the saved task goal, adds any newly required capabilities from the current Task graph, reloads current module properties and relationships, and validates again. The Run saves that validation and a new `decision_evidence` in `execution_snapshot`. Evidence distinguishes `saved_plan_snapshot` task goals from `current_relate_graph` hardware. A fault context's injected unavailable modules are separately recorded in `context_overlay`, with context ID and revision. Reloading a stored Run after unrelated graph changes returns its original snapshot and result.

One test deleted the current Task's elevated-vision requirement after saving an inspection Plan. The executed Run still required that capability because it was in the approved goal, while its *current graph edge list* correctly omitted the deleted edge. Another test deleted the controller's USB `EXPOSES` edge; manual validation failed its interface check, and the new evidence contained no USB exposure edge. This prevents a retained goal from being presented as a newly observed graph edge.

## Warehouse behavior observed in isolated stores

| Case | Observed result |
| --- | --- |
| Shelf inspection, nominal MuJoCo | Feasible at 785 synthetic USD; succeeded in 284 physics steps. |
| Carry 3 kg object, nominal MuJoCo | Feasible at 935 synthetic USD; succeeded in 986 physics steps. |
| Low passage, nominal MuJoCo | Feasible at 535 synthetic USD; succeeded in 309 physics steps. |
| Low passage, budget 100 | Infeasible with a 535-cost reference candidate; execution rejected HTTP 409. |
| Wrong battery voltage | Manual validation failed `voltage`. |
| Deleted controller USB exposure | Manual validation failed `interfaces`. |
| Deleted sensor `PROVIDES obstacle_detection` | Low-passage planning became infeasible. |
| Fault context disables USB camera | Search selected stereo camera, cost 785→865; explicit MuJoCo execution succeeded. Old context revision was rejected. |
| Blocked-path MuJoCo scene | Failed after actual obstacle contact; maximum reported contact force was 1877.4425 N. |

These observations reproduce the existing tests using the real embedded Relate engine and MuJoCo on disposable stores. The physics model uses a guided rail base and an ideal weld-assisted grasp; its force and energy values are synthetic model outputs, not calibrated hardware predictions. The eighteen fixed Phase 4 evaluation cases remain regression fixtures, not a population-level reliability estimate.

## Independent browser review

The coordinator used an isolated service on `127.0.0.1:18011` with a temporary store. Shelf inspection with a 1.50 m camera requirement and budget 900 showed the 785-cost selection. A real evidence triple located `camera_usb` in the graph; an incompatible manual selection disabled execution. Tightening the budget to 100 displayed the 785-cost reference candidate and kept execution disabled. In Fault Lab, making `camera_usb` unavailable selected `camera_stereo` at cost 865; explicit MuJoCo execution succeeded in 285 steps. Adding a wall in the same context left the configuration feasible but made MuJoCo execution fail after 601 steps with reported contact force 2079.86 N. These are separate planning and physical-outcome checks, as expected.

After the browser pass, the frontend completed small evidence-display corrections for context overlays, current Task edges and an empty reference-candidate ID. The final `check.sh` run after those edits passed all 74 tests, lint, dependency, type and build checks. The coordinator refreshed the final build in the isolated browser: manual same-selection validation did not duplicate old Plan capability evidence; the fault replan identified its context availability overlay instead of treating it as a global graph value; the 865-cost proposal succeeded in MuJoCo after 285 steps. The Run detail showed 21/21 execution-time checks, the saved-task/current-hardware sources, context overlay, three current Task requirement edges and module relationship edges. The browser service used its temporary `demo.rl` store, not the user's project `data/` store.
