# Phase 1 verification

Date: 2026-11-15 JST. **Phase 1 accepted: all seven user-defined acceptance criteria are met.** Reviewer: Astra (`gpt-6-astra`). Implementers: two Sol agents (`gpt-6-sol`). All test stores are disposable project-created Relate stores; no other personal databases were read.

## Backend accepted

Astra independently ran `.venv/bin/python -m pytest -q`: **12 passed**, one upstream Starlette/AnyIO deprecation warning. `.venv/bin/python -m ruff check backend tests scripts`: **passed**. Sol also reported `pip check` and Python compilation checks passed. Tests use the real `relate-db==1.0.1` engine, not a mock or JSON substitute.

The suite covers three task plans and executions, persisted plan/run records, actual pickup/release states, camera/robot geometry, cost, clearance, base and gripper payload, voltage, explicit conflicts, missing capabilities, duplicates/unknown modules, power, lift support, availability, execution-time revalidation, infeasible-plan rejection, non-finite request values, explicit task overrides, energy failure, and invalid catalog manifests.

Graph behavior is tested by removing the obstacle sensor's PROVIDES edge (planning becomes infeasible), calling seed again (the deletion remains), and removing the controller's USB EXPOSES edge (camera assembly becomes invalid). This establishes that graph relationships affect the decision.

Astra additionally ran an independent temporary-store probe:

- Renaming both a Task ID and label preserves its selected modules and cost when requirements are unchanged.
- A zero-payload override executes successfully with zero carried mass.
- An explicit transaction rollback leaves no marker node.
- A separate Python process reopens the `.rl` file read-only and sees the renamed task and zero rolled-back marker nodes.

The coordinator independently observed all three scenarios over live HTTP and read a saved run after restarting the server twice. Default synthetic costs: shelf inspection **785**, transport **935**, low passage **535**. Final raw Infinity/NaN requests returned HTTP 422 with valid JSON errors; infeasible execution returned HTTP 409.

## Review fixes incorporated

- Thread-owned connection scopes; schema marker prevents seed from restoring deliberately removed graph edges.
- Interface compatibility and capabilities are reconstructed from graph edges before validation.
- Camera height and external camera stack consistently include base, lift body, extension and camera; battery/controller mass is carried inside the base shell.
- Execution preserves the saved effective numeric task goal, including relaxed overrides, and revalidates current hardware.
- Zero payload has consistent completion semantics; energy is checked before movement; simulation has a 1,000-step bound.
- Strict request models reject non-finite numbers and unexpected fields; validation-error responses do not echo non-JSON values.
- Typed graph-loaded module manifests reject invalid physical values and unknown kinds with HTTP 503, distinct from infeasibility.
- Importing the API module no longer seeds a database; seeding occurs during application lifespan.

## Frontend and integration

The coordinator ran the actual root commands `./setup.sh && ./check.sh`: Python dependency installation/check, **12 pytest cases**, Ruff, `vue-tsc --noEmit`, and the Vite production build all passed. The app starts through `./run.sh` at `http://127.0.0.1:8000`.

Agent-operated browser verification covered a 1440-pixel desktop viewport and a 627-pixel narrow viewport, planning all three tasks, executing shelf and transport tasks, graph-node property inspection, filling then clearing optional numeric inputs, and an incompatible assembly displaying INVALID with execution disabled. This is browser interaction evidence, not an automated frontend E2E suite.

Frontend review fixes include integer cost formatting (trailing zeros preserved), empty optional numeric inputs, stale async response ownership checks, readable structured API errors, and actual backend timeline-stage labels. The final scene-target correction was rechecked in the browser: transport frame 8/8 reports x=3 m and `released`, and the robot aligns with GOAL. The subsequent TypeScript check and Vite build passed. A local screenshot is saved at `artifacts/dashboard-verified.jpg` (ignored by Git). Phase 1 receives final architecture and integration sign-off.

## Seven acceptance criteria

1. Local Relate runs: installed native 1.0.1 engine and live API health verified.
2. Hardware and relations persist: actual `.rl` store reopened in a separate process.
3. Three tasks find appropriate configurations: automated and live/browser checks passed.
4. Incompatibility is verifiable: voltage, interface, load, height, power and budget cases tested.
5. Invalid configurations cannot execute: API 409 and disabled UI execution verified.
6. Results appear in a browser: desktop/narrow layout, graph, configuration and simulation checked.
7. Core automation exists: 12 real-engine backend tests pass, with lint and frontend type/build checks.

## Practical limits

This is a deterministic structured-task planner and discrete state simulation. It has no runtime LLM, MuJoCo dynamics or real robot connection. Catalogs are limited to 16 modules and one simplified assembly slot per kind. The simulator assumes a straight warehouse route, synthetic dimensions/electrical ratings, fixed movement steps, and no force/stability dynamics. It proves software constraints and task state predicates within that model, not physical safety of real hardware.

The automated suite does not exhaustively inject failures at every statement of configuration/run persistence; transaction structure was reviewed and engine rollback was independently verified. No public repository or hackathon entry has been published.
