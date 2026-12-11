# Embodiment Router

**Hardware as an API.** Embodiment Router gives software and agents a task-level interface to discover and compose physical capabilities. Give it a goal and constraints, and it returns a hardware configuration with compatibility checks and evidence. When a component becomes unavailable, it can search for a replacement.

The first implementation demonstrates this workflow in a simulated warehouse. Other scenarios, such as facility inspection or forest monitoring, would add their own task definitions, hardware catalog, validation rules, and way to test execution. The prototype currently implements one ground-mobile assembly profile and three simulated warehouse tasks.

## Why Relate

Relate is the source of hardware capabilities, interfaces, dependencies, task requirements, and assembly-profile membership. The planner discovers candidate providers and profile members through Cypher relationships, and stores configuration selections and execution records in the same graph. It is not a decorative database around a hard-coded robot lookup.

Mode: **embedded single-file persistent store**. The first run creates `data/embodiment.rl` from the included synthetic catalog. This keeps setup local, with no database server or account, and lets judges inspect the saved graph after a run. Open **Hardware Graph** in the dashboard or visit `http://127.0.0.1:8000/api/graph` to read its nodes and relationships. The same file retains saved plans and execution runs after restart.

## Current scope

Phase 1 implements shelf inspection, object transport and low-clearance transit using seven virtual hardware classes. Phase 2 adds an optional OpenAI Responses natural-language/tool-calling path, verified with five authorized real API scenarios. [Phase 3](docs/phase3.md) adds genuine MuJoCo stepping, force-driven motion, camera elevation, dynamic-object transport and contact-based failures, alongside the retained discrete baseline. [Phase 4](docs/phase4.md) adds isolated fault contexts, replacement planning and local evaluation. All four implementation milestones passed their acceptance checks. The execution path runs in simulation.

Initial design is recorded in [architecture](docs/architecture.md), [requirements and acceptance](docs/requirements.md), [ADRs](docs/adr/), and [roadmap](docs/roadmap.md). The current full check pipeline passes **74 automated tests** with real Relate, real MuJoCo and offline model fixtures, plus Ruff, dependency checks, frontend TypeScript checks and production build. Browser playback, fault recovery controls, eighteen fixed evaluation cases and new/legacy record persistence after restart were independently verified. See [warehouse profile and evidence verification](docs/profile-warehouse-verification.md), [Phase 3 physical evidence](docs/phase3-verification.md), and [Phase 4 reliability evidence and limitations](docs/phase4-verification.md).

The catalog has one versioned `ground_mobile` assembly profile stored in Relate. Planning reads its `IN_PROFILE` member relationships and slot definition; physical and electrical checks use a trusted local validator selected by the profile's versioned ID. A v1 store migrates to v2 without reseeding edited hardware facts or provider edges. Old requests and saved configurations continue to use the same ground robot behavior. The current implementation is limited to the three warehouse tasks.

Each Plan records the profile ID/version and a snapshot of the actual task requirement and module relationship edges read from Relate. An infeasible Plan may include `rejected_candidate`: one closest evaluated assembly with its failed checks, **not** a claim that every assembly fails for the same reason. Manual validation returns evidence for the newly selected modules. An executed Run records its own validation and graph evidence snapshot: its numeric task goal comes from the approved Plan, while module properties and relationships are reloaded from the current graph before execution. The MuJoCo result remains a bounded rail-and-weld model, not a real robot safety finding.

## Demo

1. Choose a warehouse task and generate its configuration. Default synthetic costs are 785 USD for shelf inspection, 935 USD for carrying a 3 kg object, and 535 USD for low passage.
2. Inspect the hardware graph, selected modules, capability evidence and deterministic constraint checks.
3. Select **MuJoCo Physics → Nominal**, explicitly execute the validated plan, and replay measured camera elevation or the box being raised, released and settling on the floor.
4. Select **Blocked path** to observe real obstacle contacts and a failed task. Select **Discrete Baseline** to compare the simpler state-machine result; changing engine clears the previous replay.
5. Reduce the budget or try an incompatible selection to inspect failure checks; invalid configurations cannot execute.

The MuJoCo model uses a rail-guided base and an ideal, non-colliding weld-assisted gripper. The browser shows a side-view projection of server physics states, not a native renderer. The model is intentionally small: no wheel dynamics, finger mechanics or camera perception. Energy values are estimates from rated power. See [model assumptions and supported ranges](docs/phase3.md).

## Prerequisites and setup

Target Python **3.12** and Node.js **22.13+** with pnpm **11** (validated on Node 24). Core dependencies are `relate-db==1.0.1` and `mujoco-core==4.0.1`, verified on macOS arm64. Headless physics needs no interactive graphics window. Application versions are pinned in `requirements.lock` and `frontend/pnpm-lock.yaml`. Root entry points prepare the environment, build the dashboard, and run the local service:

```sh
./setup.sh
./run.sh
# Open http://127.0.0.1:8000
```

Run all checks with `./check.sh`. `.env.example` documents optional settings; server/store options are read from exported environment variables. The application reads only its LLM settings from the project `.env` at startup; saving a key requires restarting `./run.sh`. For example, `EMBODIMENT_STORE_PATH="$PWD/data/demo.rl" ./run.sh` selects another project-owned store. Setup uses a project `.venv` and installed package managers; structured Phase 1 tasks need no API key or cloud account. The final integration/build check is recorded in [verification](docs/verification.md).

With the server running, `.venv/bin/python scripts/verify_physics.py` exercises three tasks on both engines plus an actual blocked-path failure and the infeasible-plan gate. It writes local evidence under ignored `artifacts/` and makes no LLM request. Physics execution is limited to 6,000 steps/30 simulated seconds, 10 wall-clock seconds and two concurrent runs. Missing MuJoCo returns an explicit error rather than silently changing engines.

On the initial development Mac, standard PATH contains Python 3.9.6 but no Node. Available reusable runtimes are:

```sh
$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3.12 --version
$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node --version
```

These are developer-machine fallbacks, not requirements for other users. Runtime versions checked on 2026-11-15: Python 3.12.14, Node 24.22.1, macOS 26.6.2 arm64. No system software needs to be replaced. Run the service with one worker bound to `127.0.0.1`; Relate's Python connections are thread-affine.

## Optional natural-language planning

The implementation uses OpenAI Responses native function calls with `gpt-5.4-mini` and reasoning disabled. The model can query hardware and request deterministic planning/validation; it cannot execute a robot, modify the catalog or bypass checks. Selecting natural-language mode does not disable the structured mode.

For an explicitly authorized API setup, create `.env` from `.env.example` **only if it does not already exist**, then edit these private local settings:

```dotenv
EMBODIMENT_LLM_PROVIDER=openai_responses
EMBODIMENT_ALLOW_PAID_LLM=1
EMBODIMENT_LLM_MODEL=gpt-5.4-mini
OPENAI_API_KEY=<paste your own key here>
```

Save the file, restart `./run.sh`, refresh the dashboard and open natural-language mode. Paste only the warehouse task in the browser, never the key. A configured status permits an API attempt; it does not prove remote key validity or model access. The example configuration is disabled by default, and `.env` is ignored by Git.

Each request is bounded to four model turns/four tools, 1,200 output tokens per call, 30 seconds per call and 90 seconds overall. There are no automatic retries, alternative providers or automatic execution. The UI budget is the hardware budget, **not an API spending limit**. API requests are billable at the chosen model's rates; returned token usage is displayed when available. Only the official OpenAI API endpoint is used.

See [Phase 2 verification](docs/phase2-verification.md), [implementation contract](docs/phase2.md), and [ADR 0003](docs/adr/0003-bounded-language-agent.md). **Real API integration was verified in five targeted requests** using returned model `gpt-5.4-mini-2026-03-17`: three feasible tasks, one budget-infeasible task and one unsupported goal. The budget-infeasible request received a coarse `unsupported` agent label while its Plan correctly recorded infeasibility; execution remained blocked. These smoke checks are not a general language-accuracy benchmark.

## Local fault experiments and evaluation

In **Structured task**, select **Inspect high shelves**, set the budget to `900` and minimum camera height to `1.5`, then click **Generate configuration**. In **Warehouse Simulation**, select **MuJoCo Physics** and **Nominal warehouse**. Open **Fault Lab → Start isolated experiment**, mark `camera_usb` unavailable, and click **Apply changes and search for a new plan**. The planner replaces the 785-cost USB configuration with an 865-cost stereo configuration. Return to **Warehouse Simulation** and click **Run the validated plan with MuJoCo** to test it.

Changes are scoped to a persistent experiment, leaving the global hardware catalog unchanged. Tighten the budget, restore availability or explicitly clear a wall through the context controls. Old revisions cannot execute. Replanning preserves task overrides and known obstacles; a feasible configuration can still fail physically. “Fixed original configuration” revalidates the initial hardware without searching, making a fair comparator. Leaving the experiment is explicit and does not delete its audit.

The evaluation button runs eighteen fixed local cases, shows planning/execution denominators, costs, module changes and timings, and preserves the active experiment. It uses real Relate and MuJoCo with **zero LLM requests**. The offline equivalent is:

```sh
.venv/bin/python scripts/evaluate_phase4.py --output artifacts/phase4-evaluation.json
```

The CLI retains a complete JSON report and returns a nonzero exit code for partial/failed evaluations. The API also persists reports for `GET /api/evaluations/{id}`. See [Phase 4 contract](docs/phase4.md), [review and verification](docs/phase4-verification.md), and [ADR 0005](docs/adr/0005-isolated-replanning-and-evaluation.md). These fixed synthetic cases are regression evidence, not a general robot-reliability benchmark.

## Hackathon

This project started on 2026-11-15 JST for the [Relate by Neo4j Hackathon](https://relate.devpost.com/).

Codex assisted with architecture review, implementation, testing, English localization, and demo preparation. The application optionally uses OpenAI Responses with `gpt-5.4-mini` for natural-language task planning. The structured workflow runs locally without a model or API key.

## Sources verified 2026-11-15

- [Relate Python quickstart](https://relatedb.ai/docs/get-started/python/)
- [Relate Python embedding and thread ownership](https://relatedb.ai/docs/guides/embed/python/)
- [Relate Python API](https://relatedb.ai/docs/reference/api/python/)
- [Relate v1.0.1 release](https://github.com/relatedb/relate/releases/tag/v1.0.1)
- [MuJoCo Python bindings](https://mujoco.readthedocs.io/en/stable/python.html)
- [MuJoCo actuation and dynamics](https://mujoco.readthedocs.io/en/stable/computation/index.html)
