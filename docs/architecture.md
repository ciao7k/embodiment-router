# Architecture

Owner: Astra (`gpt-6-astra`). Decision date: 2026-11-15 JST. Implementation: Sol (`gpt-6-sol`).

## Scope and flow

Phase 1 is a local, deterministic vertical slice. A Vue 3 / TypeScript dashboard sends a typed task to a Python 3.12 FastAPI application. The application reads requirements and candidate modules from a real Relate graph, enumerates small candidate sets, validates each, persists the selected configuration and decision evidence, and optionally runs a deterministic warehouse simulator. Natural-language interpretation and an external LLM are Phase 2; do not label deterministic mapping as an LLM agent.

```mermaid
flowchart LR
  UI[Vue dashboard] --> API[Typed FastAPI endpoints]
  API --> Planner[Capability-driven search]
  Planner --> Graph[(Relate .rl store)]
  Planner --> Validator[Deterministic validator]
  Validator --> Simulator[Discrete warehouse simulator]
  Simulator --> Graph
  Graph --> UI
```

Single process, one Uvicorn worker, bound to `127.0.0.1`. No Docker, network database service, cloud credentials or microservices. Serve the built frontend from FastAPI; Vite development proxy targets the same API.

## Storage and threading

Use `relate-db==1.0.1` (`import relate`), a native embedded engine, with `data/embodiment.rl`. All read/write operations use parameterized Cypher. Seeds are ordinary version-controlled manifests, but operational discovery MUST query persisted graph relations. Deleting a PROVIDES edge must change planner results. JSON seed files are inputs, never an alternative storage engine.

Relate connections belong to the creating thread. Each complete repository operation acquires a process-local `threading.RLock`, opens a connection, completes all queries and an explicit transaction if writing multiple records, then closes on that same thread. Never return an open cursor or connection from that scope. Do not share a lifespan-created connection with FastAPI's thread pool. This intentionally serializes tiny local workloads. A second server process is unsupported and should produce an actionable store-lock error.

Seed in a transaction and only when the catalog is empty, or idempotently MERGE stable IDs without removing user records. Record a schema/seed version; unexpected versions fail clearly rather than clearing data. Tests exclusively use temporary project-generated stores.

## Graph model

| Node | Main fields | Relations |
| --- | --- | --- |
| Module | id, name, kind, cost, mass_kg, height_m, power_w, voltage_v, available; kind-specific ratings | PROVIDES → Capability; REQUIRES → Capability; EXPOSES / REQUIRES_INTERFACE → Interface; CONFLICTS_WITH → Module |
| Capability | id, name | Incoming provision/requirement edges |
| Interface | id, protocol | Shared compatibility vocabulary |
| Task | id, name, scenario, min_camera_height_m, payload_kg, max_height_m | REQUIRES → Capability |
| Plan | id, status, typed task and validation/evidence snapshot | FOR_TASK → Task; SELECTS → Configuration |
| Configuration | id, totals and selected module snapshot | USES → Module |
| Run | id, status, frames/metrics snapshot, reason | EXECUTES → Plan |

Configuration and Run may store a serialized structured audit snapshot alongside real links. Module properties used by validation must come from the current graph, not the request. Properties may include manifest metadata; do not encode all graph relations only inside JSON blobs. `EXPOSES` declares provided connectors/protocols and `REQUIRES_INTERFACE` declares consumption. Protocol direction and device requirements remain explicit.

Seed all seven classes: mobile base, camera, camera lift, gripper, obstacle sensor, battery, controller. Include at least one deliberately incompatible voltage/interface variant to exercise rejection. Infrastructure requirements (power, control, obstacle sensing for mobility) are Module→REQUIRES edges so the planner closes over dependencies independent of task names.

## Capability search and validation

1. Load Task→REQUIRES capabilities and numeric bounds; typed overrides replace relevant bounds, never the required capabilities.
2. Query Module→PROVIDES matches, then dependency providers and interfaces. Bound result sets.
3. Enumerate subsets of a small bounded catalog (at most 16 modules / 65,536 subsets for MVP), pruning missing mandatory categories. Do not map a task ID to a preselected configuration.
4. Run the same validator used by manual validation and execution. Rank feasible configurations by total cost, then mass, then stable module IDs. Return factual rejection checks when none exists; do not claim a minimum unsatisfiable core.
5. Persist selected module links, task snapshot, checks and evidence. Each capability's evidence names real provider IDs and the queried relation. A DB/query failure is a service error, not “no feasible configuration.”

All numeric values use SI (m, kg, V, W, Wh, s); cost uses synthetic USD consistently. Reject negative/non-finite inputs, unknown IDs, duplicated modules and unsupported types. A typed module manifest also validates the graph-loaded physical values and voltage ranges before solving; corrupt catalog data returns a service/data-integrity error rather than a feasible or infeasible decision. Explicitly check:

- Exactly one base, battery and controller; at most one member per attachment slot/kind in this simplified assembly.
- Required capability coverage, including every selected module's dependencies; availability.
- Controller and peripheral protocol compatibility. A supported protocol does not imply compatible voltage.
- Battery voltage meets every powered module's declared exact rating or inclusive input voltage range, and total demand does not exceed battery continuous output W.
- Carried hardware mass (all modules except the base) plus task payload is within the base payload rating. Object payload also fits the gripper rating when grasping is required.
- Camera lift supports the camera mass; attachment geometry uses declared units and an explicit assembly formula.
- Robot height is the base height plus the tallest installed attachment stack. Camera elevation uses a synthetic optical point at the camera top: base height + optional lift body height + lift extension + camera height. The same stack determines external height. Gripper and obstacle-sensor slots are parallel attachments; battery and controller are assumed inside the base shell and do not add external height, while their mass still counts against the base payload.
- Cost fits budget; camera reaches the requested shelf; assembled height fits clearance.
- If execution consumes energy, remaining Wh cannot become negative; energy = W × elapsed seconds / 3600.

These are simplified design checks, not a certification of real hardware. No real robot commands exist in Phase 1.

## API contract

JSON is snake_case. Frontend must render server-returned configuration, graph, checks and execution frames without inferring success locally.

| Method/path | Request | Response |
| --- | --- | --- |
| GET `/api/health` | — | `{status, relate_version, store_path}` |
| GET `/api/graph` | — | `{nodes:[{id,label,kind,properties}],edges:[{source,target,type}]}` |
| GET `/api/tasks` | — | `TaskSpec[]` |
| POST `/api/plan` | `{task_id,budget,overrides?:{min_camera_height_m?,payload_kg?,max_height_m?}}` | Plan below |
| POST `/api/validate` | `{task_id,budget,module_ids,overrides?}` | `{validation,configuration}` |
| POST `/api/execute` | `{plan_id}` | Run below; invalid plan → HTTP 409 |
| GET `/api/runs/{id}` | — | Persisted Run; unknown ID → HTTP 404 |

`Plan = {id,status:'feasible'|'infeasible',task,configuration:null|Configuration,validation,evidence,timeline,alternatives_evaluated}`.

`Configuration = {id,module_ids,modules,total_cost,height_m,total_mass_kg,power_w,camera_height_m,payload_capacity_kg}`. A validation response may have an empty configuration ID because no plan was persisted.

`Validation = {valid,checks:[{code,passed,actual,limit,message,module_ids}]}`. `actual` and `limit` can be scalar/null/structured values; frontend displays strings safely. `Evidence = {capability_id,module_ids,relationship:'PROVIDES'}`.

`Timeline = [{stage,status,message}]` with genuine stages: interpreted, capabilities_identified, graph_queried, configuration_proposed, constraints_validated; simulation_executed and result_evaluated only after execution. No fabricated replanning or fake LLM timestamps.

`Run = {id,status:'succeeded'|'failed',frames:[{step,x_m,y_m,robot_height_m,camera_height_m,payload_kg,phase}],metrics,reason}`. Include plan/configuration linkage internally and in the returned run where useful.

## Simulator and execution gate

The executor retrieves the persisted plan, preserves its effective numeric task values (including explicitly relaxed overrides), reloads its selected modules from Relate, and reruns validation. Current graph requirements can add capability checks but must not silently replace the saved numeric goal. A previously valid plan whose hardware becomes unavailable or incompatible is rejected. Client-supplied validation is never trusted.

The discrete simulator advances a robot position through bounded warehouse waypoints with a fixed time step. Shelf inspection requires arrival and actual camera elevation. Transport requires arrival at pickup, object grasp state, load within rating, then arrival at dropoff and release. A low passage rejects collision with the robot's actual height. Each frame is emitted from state; success is computed from final state predicates. Replay controls only select existing frames. Document it as deterministic simulation, not MuJoCo or real dynamics.

## Verified upstream facts

Checked 2026-11-15 JST against [Python quickstart](https://relatedb.ai/docs/get-started/python/), [Python embedding guide](https://relatedb.ai/docs/guides/embed/python/), [Python API](https://relatedb.ai/docs/reference/api/python/), [installation guide](https://relatedb.ai/docs/get-started/install/), and [release v1.0.1](https://github.com/relatedb/relate/releases/tag/v1.0.1). PyPI JSON was directly fetched: version 1.0.1, Python >=3.9, `cp39-abi3-macosx_11_0_arm64` wheel available. The web extraction of PyPI returned 404, while the direct official endpoint succeeded; package installation and runtime probes are the final acceptance evidence.

Verified API: `relate.connect(path, read_only=False)`, `conn.execute(statement, params)`, dict-like rows, `conn.autocommit=False`, `commit()`, `rollback()`, `close()`. `.rl` chooses a real persistent single-file store. The wheel contains the engine, so the CLI is optional. Do not introduce a guessed HTTP/Neo4j driver API.

## Phase 2 extension

[ADR 0003](adr/0003-bounded-language-agent.md) and the [Phase 2 contract](phase2.md) define the optional OpenAI Responses agent. The existing plan/validate endpoints and typed tools share `PlanningService`. AgentRun nodes retain bounded tool audits and link to real Plans. The application still owns numeric validation and execution authorization. The user selected the API route; no local-model or Codex-subscription runtime adapter is implemented.

## Phase 3 extension

[ADR 0004](adr/0004-bounded-mujoco-simulation.md) and the [Phase 3 contract](phase3.md) add real bounded MuJoCo physics beside the discrete baseline described above. Execute accepts an explicit engine/scenario; omitted engine remains discrete for compatibility. Both engines use current graph revalidation, and each new Run stores its effective task/configuration/budget snapshot. Simulation runs after the Relate connection is released, with persistence in a new connection afterward.

The physical model uses finite-force actuators, a guided base, camera lift and proximity-gated weld-assisted transport. Measured contacts and final task predicates determine outcomes. Additive Run/Frame fields expose engine/model version, simulated time, object/lift state and obstacle evidence while preserving legacy records. The browser is a side-view projection of engine states; the language agent retains its planning-only allowlist.

## Phase 4 reliability extension

[ADR 0005](adr/0005-isolated-replanning-and-evaluation.md) and the [Phase 4 contract](phase4.md) add versioned fault contexts without changing the shared catalog. Context-bound Plans carry a revision, and the shared ExecutionService rejects stale versions or engine/scene substitutions before current-graph validation. Replan records link source Plan, optional matching failed Run and the atomically persisted new candidate. Source task values and known scene constraints survive replanning; execution remains a separate user action.

The evaluator seeds a temporary versioned Relate fixture store and uses the same planning/fault/execution services. Fixed-selection revalidation is the fair no-search comparator. Full evidence snapshots are persisted as Evaluation records in the main store, while their child IDs remain evaluation-local. Metrics distinguish planning feasibility, actual simulator success, gate blocking, predefined recovery coverage and complete-suite outcomes. This extension performs no language-model inference or remote publication.
