# Warehouse implementation and review contract

Status: implemented, reviewed and accepted for the warehouse-only scope on 2026-11-15 JST. Prior user Agent/UI edits were preserved as the baseline.

The user selected warehouse-only completion. The second-domain work is canceled, including its fixtures, APIs, types, UI and execution ideas. This document does not promise another domain or platform family.

## Retained profile architecture

`AssemblyProfile` contains ID, version, slot cardinalities and an allowlisted validator identifier. Both profile properties and Module IN_PROFILE membership come from Relate. The ground profile owns required slot, voltage/power, payload and geometric checks. Shared search keeps capability/dependency/interface/conflict/availability/budget validation, bounded enumeration and cost/mass/stable-ID ranking.

Configuration carries profile ID/version, with legacy defaults only for old saved ground configurations. Execution checks profile consistency between Plan and Configuration, supported version, current membership and current hardware constraints. A corrupt or unsupported profile is a data-integrity error rather than an infeasible hardware decision.

The transactional v1-to-v2 migration preserves edited hardware values, deleted PROVIDES/EXPOSES edges, saved plans/runs and overrides. Seeding an already migrated store does not recreate removed IN_PROFILE edges. Search retains the per-profile 16-module limit, a four-profile API limit, and a 65,536-combination request budget without silent truncation. Only the ground profile is installed/supported in this scope.

Earlier profile gate evidence (2026-11-15): Sol's check completed with 70 passing tests plus Ruff, dependency, TypeScript and frontend-build checks. Astra independently inspected the diff and ran 36 profile/system/physics/fault tests successfully. Disposable-store probes confirmed that a Plan/Configuration without profile fields executes as legacy ground, while an unsupported profile version returns 503. These results describe the extraction gate; the final cleanup/evidence changes require fresh validation.

## Minimum evidence changes

- Preserve existing capability Evidence and Check actual/limit/module IDs.
- Store a small decision-evidence snapshot of actual Task REQUIRES, Module PROVIDES/REQUIRES/EXPOSES/REQUIRES_INTERFACE/CONFLICTS_WITH/IN_PROFILE edge triples relevant to the candidate, plus its profile definition/version. Where a required edge is absent, report absence rather than inventing an edge.
- Use saved task and Configuration module properties as inspectable numeric input sources. Simple source references or clear grouped correspondence are enough; do not add rule nodes, a DSL or a general proof engine.
- Retain a reference rejected candidate with module IDs/properties when a full candidate was evaluated. Label its failed checks as that candidate's reasons, not a global unsatisfiable core. Distinguish no candidate passing capability screening.
- Keep approved task values/overrides and current hardware/fault-context revalidation semantics. Clearly identify those two sources; do not label a retained historical requirement as a current queried graph edge.
- Include execution validation and decision facts in the Run snapshot with backward-compatible defaults. Persisted playback and evidence inspection use that snapshot.

The UI should make the relevant edge triples and numeric inputs inspectable with a compact details view. It should not require a redesigned rule graph. Preserve existing Agent input/status improvements and tool traces; model-authored prose is not a substitute for deterministic evidence.

## Final completion gate

1. **Scope/preservation:** no canceled second-domain catalog, model fields, endpoints, UI, execution code or dependency remains; pre-existing Agent/UI edits remain intact. No reset/checkout of whole edited files is used to accomplish cleanup.
2. **Three tasks:** shelf inspection, 3 kg transport and low-passage travel produce feasible plans and successful MuJoCo runs, with persisted frames and meaningful final predicates.
3. **Specific refusal:** budget, missing capability, interface, voltage, conflict, power and payload violations expose their actual failed checks. An infeasible plan cannot execute.
4. **Current-fact execution gate:** changing selected hardware availability, power constraints or profile membership after planning rejects stale hardware before simulation. Legacy Plan/profile compatibility remains intact.
5. **Graph causality:** deleting a real provider/interface/member edge changes planning or validation; restoring the fact restores eligibility. No Python catalog fallback replaces missing operational graph facts.
6. **Fault loop:** a camera outage produces a real alternative when constraints permit; missing sole capability providers and insufficient budget remain infeasible. A blocked wall remains a measured MuJoCo failure after hardware replanning.
7. **Evidence/replay:** selected and reference rejected module IDs match displayed checks; stored edge triples existed in the decision snapshot; task-goal and current-hardware sources are labeled; reloading a Run preserves its frames, validation and facts after later catalog changes.
8. **Quality:** full tests, Ruff, dependency check, TypeScript and frontend build pass; diff whitespace checks pass. Root performs end-to-end UI review using a temporary store, not the user's existing database.

No additional domain, platform, model provider, physical simulator, real device integration or comprehensive explainability framework is required to pass this gate.

## Final gate result

Accepted. Astra inspected the final backend and frontend diffs, confirmed the canceled-domain artifacts were removed, and independently ran the integrated check pipeline: 74 tests passed with one existing Starlette/AnyIO deprecation warning; Ruff, dependency validation, TypeScript and the production build passed. Whitespace checks were clean.

Independent disposable-store probes covered all three successful MuJoCo tasks, budget rejection with a reference candidate, failed fixed configuration and successful camera substitution, separation of fault-overlay availability from global graph properties, actual blocked-path failure, zero candidates after deleting mobility-provider edges, and unchanged stored Run playback after later graph edits.

Root's isolated browser acceptance confirmed graph-node navigation, manual incompatible-selection refusal, budget-reference-candidate refusal, suppression of stale Plan capability evidence after manual validation, camera replacement at 865 synthetic USD, and successful MuJoCo execution. Plan and Run details displayed the context overlay and its scope, saved-goal/current-hardware semantics, execution checks and actual task requirement/module edge snapshots. A wall in the fault context produced a physical-contact failure. No existing user database or paid model call was used for this verification.

See [the detailed verification record](profile-warehouse-verification.md). Release publication or competition submission is outside this completed implementation gate.
