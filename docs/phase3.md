# Phase 3 — Physical simulation contract

Status: accepted bounded MVP, 2026-11-15 JST; see [verification](phase3-verification.md). Architecture: [ADR 0004](adr/0004-bounded-mujoco-simulation.md). Astra designs/reviews; Sol implements backend and dashboard; the coordinator verifies integration and browser behavior. This milestone made no additional LLM inference requests.

## Model and outcome

The same deterministic planner selects modules, and `/api/execute` reloads current graph facts and revalidates the saved effective task/budget before either simulator runs. Configuration dimensions, masses, lift travel and payload determine the generated primitive model. Battery/controller mass is included within the base shell; avoid double-counting camera or gripper mass in articulated parts.

The base has one actuated horizontal slide and finite available force. The camera lift is a vertical actuated slide with travel limits; its reported height is the actual optical site height. A dynamic object uses gravity/contact and an explicitly disclosed weld-assisted gripper. Grasp activates only within documented proximity/velocity tolerances, then releases before final delivery evaluation. Initial state assignment is allowed; repeated `qpos` assignment to manufacture motion is not.

Required predicates are engine-state checks with explicit tolerances:

- All tasks: base reaches the target and settles, without forbidden obstacle contact or resource-limit failure.
- Inspection: actual camera site reaches the required height at the inspection target.
- Carrying: a positive-mass object was acquired, transported, released and settles near the destination; zero payload skips acquisition/delivery predicates.
- Low passage: the robot physically traverses the beam region, respecting measured clearance and contact state.

Expected object-floor or self-excluded fixture contacts do not imply failure. `obstacle_contact` is specifically forbidden environment contact. Success must not be inferred solely from elapsed time, a controller phase label, the validator's predicted height or an activated weld.

`blocked_path` inserts a fixed obstacle across the route. Contact force and obstructed position must show a physical failure, rather than a hand-written scene flag. A separate test with ineffective actuation proves that requesting a target cannot itself move the robot or produce success. Controllers and fixture dimensions are synthetic, not manufacturer specifications.

Shared scene constants: the blocking wall is centered at x=2.0 m, thickness 0.2 m and height 1.5 m. The low-passage beam spans x=2.0–3.0 m, with its underside at the task's maximum height. The carried box is a 0.16 m cube, initially centered at x=1.0 m, y=0.30 m and z=0.08 m. The gripper is side-mounted at y=0.30 m with x offset +0.15 m. Object telemetry reports its center, not its bottom; the side view projects away y.

The gripper's small marker geometry is non-colliding: this idealized coupler demonstrates weld-assisted transport, not finger collision or grip friction. Base, camera, sensor, box, floor and obstacles retain their collision geometry. Gripper shape/height and chassis width are synthetic fixtures; this is not a full geometric reconstruction of each manifest. Camera/lift mass is lumped into the moving carriage; battery/controller mass remains in the base, preserving the total configuration mass. Finite-force PD controllers include gravity feedforward for the lift and carried load. No counter-gravity force is applied to the released free object.

The controller releases near `base_x = goal - 0.25 m`, then moves the base to its goal while the object falls and settles. That drop point is a control target, not task completion. Final predicates require base error ≤0.08 m and speed <0.15 m/s; object x error <0.20 m, y error <0.15 m from its 0.30 m lane, height within 0.06 m of its 0.08 m resting center, and speed <0.15 m/s. Weld activation requires site separation <0.045 m and object speed <0.15 m/s, with the base within 0.025 m of its pickup point and moving <0.12 m/s. Camera height must meet the actual requested minimum.

Supported geometry/goal ranges are checked before native model compilation: goal in [1,10] m, at least 2 m when carrying and 3.5 m when traversing the fixed passage; passage clearance 0.1–3 m; assembly height ≤3 m and mass ≤60 kg; module mass 0.01–30 kg and height 0.01–3 m; base height ≥0.1 m; lift travel ≤2 m; payload either zero or 0.01–20 kg. Unsupported values receive an explicit model-limit error instead of silent clamping. A validator-feasible proposal can still be outside this deliberately small simulator's modeling range.

## HTTP and persisted types

`POST /api/execute` accepts:

```json
{"plan_id":"saved-plan-id","engine":"mujoco","scenario":"nominal"}
```

`engine` is `discrete | mujoco`, default `discrete`; `scenario` is `nominal | blocked_path`, default `nominal`. Unknown values or a discrete blocked-path request return 422. Existing validation conflicts remain 409. Missing engine or unavailable execution capacity returns an explicit 503, without fallback. A completed bounded simulation whose predicates fail returns a persisted `Run.status=failed`.

`GET /api/simulation/status` returns `{engines:[{id,available,version,description}],default_engine}`. IDs use the same enum; version may be null. Availability checks local installation only and do not perform a paid model request.

Additive `Run` fields:

| Field | Type / legacy default | Meaning |
| --- | --- | --- |
| `engine` | enum / `discrete` | Actual executed engine |
| `engine_version` | string or null / null | Library version |
| `scenario` | enum / `nominal` | Fixed scene selection |
| `model_description` | string / empty | Explicit physical abstractions |
| `model_revision` | string or null / null | Application scene/controller revision; MuJoCo starts at `warehouse-primitives-v1` |
| `execution_snapshot` | object or null / null | Effective `{task, configuration, budget}` after execution-time revalidation |
| `predicates` | boolean map / empty | Measured task completion conditions |

Existing Run ID, status, frames, metrics and reason remain. MuJoCo metrics retain distance/goal/steps/final position and add `physics_steps`, `simulated_time_s`, `max_obstacle_force_n`. `steps` remains the replay-frame count convention; native physics steps have their own field. Any energy metric is rated power × simulated time, not actuator electrical measurement.

The execution snapshot uses the existing typed TaskSpec and Configuration, not the older Plan's configuration. This records changed graph dimensions/masses when they still pass revalidation. It is stored once per Run, not repeated in frames. Together with scene selection and model revision it identifies the physical inputs; it does not promise bitwise simulation reproducibility across platforms or future engine builds.

Additive `Frame` fields:

| Field | Type / legacy default | Meaning |
| --- | --- | --- |
| `time_s` | number or null / null | Engine simulation clock |
| `object_x_m`, `object_z_m` | number or null / null | Dynamic object center position; absent when no object |
| `lift_extension_m` | number or null / null | Actual camera lift joint displacement |
| `contact_count` | integer / 0 | Current engine contacts, including permitted contacts |
| `obstacle_contact` | boolean / false | Current forbidden obstacle contact |
| `grasp_active` | boolean / false | Current weld-assisted grasp activation |

Original frame fields remain: step, base x/y, actual robot envelope height, actual camera height, attached payload mass and phase. Frontend must not interpret absent legacy telemetry as a verified zero-contact physical result. Side-view geometry and obstacle locations must agree with the backend, using shared documented scene constants or explicit response metadata if needed.

## Dashboard

Show engine selection, version and model assumptions; default to MuJoCo when available and send the choice explicitly. Preserve a discrete comparison option. Only an explicit user action starts execution. Clear a previous run when engine or scene changes so it is never relabeled. Present the returned result/reason, predicates, simulation time, contacts, lift and object states. Replay samples server state and never decides success itself.

Display the physical scene as a side-view projection, with vertical camera motion and object pickup/release visible. Label it as MuJoCo state replay and disclose the guided base/weld grasp. Preserve old records and discrete playback. The fault scene must visibly indicate its obstacle. Native rendering is optional supporting evidence.

## Acceptance gates

1. Locked arm64-compatible installation and actual `mj_step`/contact probe; ordinary setup/check works without an interactive graphics window.
2. Three default tasks succeed from actual physics, with inspection height, transported object and low-passage evidence. Run the same plans on the discrete baseline and explain differences in time/state resolution.
3. `blocked_path` fails with real contact evidence and no target crossing. Ineffective-actuation test cannot succeed. Zero payload and boundary values remain honest.
4. Missing/unknown engine, invalid scenario, bounded step/time execution and impossible or stale plans cannot bypass gates. LLM tool allowlist is unchanged.
5. Existing persisted Run records deserialize as discrete. New physical Runs and frames survive process restart with identical stored data.
6. Browser engine/scenario controls, side-view telemetry, replay and failure presentation match server data. No claims of a native/photorealistic renderer or real robot.
7. Existing tests plus meaningful new physics/API regressions, Ruff, dependency checks, TypeScript and production build pass. Final verification records the actual test count and the limits of the evidence.

All seven gates passed within the stated primitive-model scope; the [verification record](phase3-verification.md) distinguishes automated tests, live HTTP, browser checks, persistence and optional native rendering.
