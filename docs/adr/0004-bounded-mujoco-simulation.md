# ADR 0004 — Bounded MuJoCo simulation beside the discrete baseline

Date: 2026-11-15 JST. Status: accepted and verified as a bounded MVP; see [verification](../phase3-verification.md). Owner: Astra (`gpt-6-astra`).

## Decision

Add a local MuJoCo engine, keeping the existing discrete simulator available for comparison. The default of an omitted execution engine remains `discrete`, preserving existing clients. The dashboard explicitly selects `mujoco` when installed. Both engines receive the same saved, freshly revalidated task/configuration snapshot. The language agent gains no execution tool.

Use `mujoco-core==4.0.1`, without a required Studio, interactive viewer or browser WebGL dependency. Sol verified the arm64 wheel in this project's Python 3.12 environment: a falling box settled with contacts after 400 real physics steps, and an optional 64×64 offscreen render worked. This probe establishes local library availability, not task-level acceptance.

The model consists of generated primitive geometry and finite-force actuators. A rail constrains the base to horizontal motion; a vertical slide drives the camera lift. Object transport uses a dynamic free body, a simplified gripper carriage and a proximity-gated weld constraint, followed by release and settling. These are explicit modeling assumptions: this is not a wheeled robot, finger-contact grasp simulation, perception pipeline or real-hardware controller.

Initialize state once, then advance with `mj_step`. Controllers set actuator inputs, never overwrite positions at each frame. Observations come from engine positions, velocities, sites and contacts. A weld can activate only when its attachment sites are sufficiently close and slow; it cannot teleport an object across the scene. Success requires measured final predicates, including camera height or delivered, released object state as applicable. Returning a prewritten successful path is prohibited.

The browser projects sampled engine states into a labeled side view. It is a state viewer, not MuJoCo's native renderer. Optional offscreen imagery may provide extra evidence, but rendering is not necessary for physics execution.

## Boundaries and compatibility

Only trusted application code generates MJCF. Neither user input nor the language model may submit XML, files, assets, scripts or arbitrary simulator parameters. The public scene choices are `nominal` and the fixed `blocked_path` negative demonstration; the latter is MuJoCo-only and must contain a genuine colliding obstacle.

Use separate model/data instances per run and a small execution concurrency limit. Perform revalidation and snapshotting under the Relate connection lock, release it before physics, then open a new connection to persist the completed result. The snapshot is the authority for that run; it is not a claim of continuous hot-reconfiguration safety.

Limits: 0.005-second timestep, at most 30 simulated seconds/6,000 steps, 10 wall-clock seconds, and 400 sampled/event frames. A resource limit or unmet task predicate produces a failed Run. Missing/broken engine support is an explicit service error; never silently execute the discrete engine in its place. The wall-clock guard is checked between native steps; it is not process isolation against a stuck native library call.

Run and Frame additions have defaults so older stored records remain readable. Record engine/version, scenario, model revision/assumptions, the effective task/configuration/budget snapshot after revalidation, task predicates, actual simulated duration, physics-step count and obstacle contact evidence. The execution snapshot matters when current graph values differ from the saved Plan but remain valid. Existing discrete runs must never be relabeled MuJoCo. No graph reseeding or destructive schema migration is required.

## Rejected scope

Full wheel-ground locomotion, articulated fingers, navigation/perception, learned control, URDF asset libraries and photorealism are deferred. They would increase modeling and validation work without proving this milestone's graph → validation → genuine physics → persisted outcome chain. Energy remains a separately labeled rated-power estimate, not a calibrated electrical model.

## Official evidence checked 2026-11-15

- [Python installation and stepping](https://mujoco.readthedocs.io/en/stable/python.html): version 4 separates core bindings from the larger metapackage; Python exposes model/data construction and stepping.
- [Actuation and dynamics](https://mujoco.readthedocs.io/en/stable/computation/index.html): actuator controls generate forces through transmissions.
- [MJCF equality weld](https://mujoco.readthedocs.io/en/stable/XMLreference.html#equality-weld): site frames define attachment and runtime equality activation is supported.
- [Engine state and contact structures](https://mujoco.readthedocs.io/en/stable/APIreference/APItypes.html): state and contact data are exposed for observation.

These references justify API use; project tests and runtime artifacts must independently establish model behavior.
