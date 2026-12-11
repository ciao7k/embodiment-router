# ADR 0006 — Warehouse assembly profile and inspectable decisions

Date: 2026-11-15 JST. Status: implemented, reviewed and accepted for the warehouse-only scope.
Decision/review owner: Astra. Implementation/test owner: Sol.

## Scope

The current product scope is a complete warehouse demonstration: high-shelf inspection, item transport, and low-passage travel, including incompatible configurations, failed execution and fault-driven replanning. The proposed second domain was canceled by the user. It is not a future requirement of this decision.

Keep the already reviewed ground-profile extraction. Do not add another hardware family, execution engine, domain, generic rule language, or real device control. Existing user Agent/UI changes remain the baseline and must be preserved.

## Profile decision

An AssemblyProfile declares an ID, version, slot cardinalities and an allowlisted validator. Relate stores the profile and Module IN_PROFILE membership. Shared planning queries these facts, enumerates bounded combinations, checks capability/dependency/interface/conflict/budget facts, and ranks feasible assemblies by cost, mass and stable IDs. The ground profile owns its required slots, electrical checks, load limits and geometry formulas.

The v1-to-v2 store migration adds profile metadata and membership transactionally without reseeding edited hardware facts or deleted capability/interface edges. Repeated seeding must not restore deliberately removed membership. Unsupported profile versions or validators fail as data-integrity errors. Old Configuration snapshots without profile metadata remain the original ground profile. Execution verifies the saved profile identity/version and current membership before simulation.

Keep explicit search bounds: at most 16 modules per profile, four profiles at the API boundary, and a 65,536-combination whole-request limit counted before capability pruning. The installed and supported catalog contains only ground_mobile version 1. No broader platform support is claimed from the presence of the profile abstraction.

## Decision evidence

Keep the existing capability Evidence and numeric Check results. Add a small snapshot of actual graph edge triples and profile facts for the selected or reference rejected candidate. Numeric sources reuse the saved task and module properties together with Check actual/limit; no graph rule framework is required.

If search has no valid assembly, retain the closest rejected candidate's module IDs/properties and label its checks as candidate-level failure evidence. They are not the common cause of every rejected candidate or an unsatisfiable core. If capability pruning produced no candidate, say so instead of fabricating a reference assembly.

Saved task goals and overrides remain approved Plan snapshots. Execution revalidates current hardware, graph requirements and fault context against those goals. Do not overwrite user overrides when a task template changes. Evidence labels distinguish the saved goal from current graph facts; only edges actually returned by the graph may be described as current graph edges. A retained historical capability requirement must not be invented as a current Task REQUIRES edge.

Run snapshots retain the applied configuration, task, budget, execution checks and graph evidence. Historical replay uses stored frames/evidence. It does not reinterpret an old success against today's catalog.

## Simulation and acceptance

Retain the MuJoCo rail-base, lift and weld-assisted transport adapter and the existing discrete baseline. Results are derived from state and predicates. The model does not demonstrate real navigation, vision understanding, physical hardware assembly or device certification. A feasible hardware plan may still fail at a wall.

Final acceptance requires all three warehouse tasks, specific compatibility rejection, execution revalidation, graph-edge sensitivity, fault substitution and nonrecoverable cases, persisted result replay, legacy compatibility, full checks and isolated UI review. See [the warehouse contract](../profile-warehouse-contract.md).

Final verification: Astra reviewed the actual implementation diff and independently ran the complete check pipeline (74 tests, Ruff, dependency check, TypeScript and production build) and disposable-store end-to-end probes. Root completed isolated browser acceptance of graph inspection, manual rejection, reference candidates, camera replacement, execution evidence and physical blocked-path failure. See [the verification record](../profile-warehouse-verification.md). No additional domain or physical engine was introduced.
