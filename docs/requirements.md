# Requirements and acceptance

Baseline: user kickoff received 2026-11-15 JST. Phase 0 design owner Astra; Phase 1 implementation owner Sol. This is a fresh independent repository inside `embodiment-router`; do not inspect or modify other personal projects or databases.

## Required outcomes

- Local dashboard showing a task/budget form, hardware capability graph, selected modules and costs, validation evidence, timeline, and deterministic simulation replay.
- Real embedded Relate persistence, graph-based task requirements and provider discovery, configuration/run relationships.
- Three baseline tasks: inspect a high shelf, carry an object, pass a low corridor. Selection is generic capability/constraint search, not task-name branches returning fixed module lists.
- Invalid configurations never execute. Numeric/interface/dependency checks are deterministic and independently testable.
- Reproducible versioned dependencies, `.env.example`, automated tests and documented startup.
- Phase 1 may use structured tasks. Free text understanding and a live LLM are explicitly deferred.

## Release gates

| ID | Acceptance evidence |
| --- | --- |
| A1 | `relate-db` imports on arm64, reports pinned version, executes parameterized Cypher. |
| A2 | Create nodes and edges, close process, reopen store and verify counts/properties; rollback preserves data. |
| A3 | All three default scenarios yield appropriate capabilities and pass all checks within budget. |
| A4 | Changing/removing a graph provider relation alters planning; renaming task IDs/names does not change selection for identical requirements. |
| A5 | Explicit negative tests for missing capabilities, unknown/duplicate module IDs, voltage, protocol, budget, base payload, gripper load, camera height and corridor height. |
| A6 | API rejects invalid input; invalid/infeasible plans cannot execute; execution revalidates current persisted hardware. |
| A7 | Configuration links and run output survive reopening; failed writes do not leave partial audit records. |
| A8 | Browser loads locally, graph can be inspected, selected modules/highlight/checks agree with API, impossible budget shows useful failure. |
| A9 | Simulator results follow state predicates; a failed scene never becomes successful through frontend animation. |
| A10 | Backend pytest + lint/type checks appropriate to implementation, frontend type check + production build pass. |

Acceptance requires observed results, not unchecked boxes. Known gaps must be reported separately from passed checks.

## Hackathon submission

The deadline is **December 12, 2026 at 11:00 JST** (December 11 at 18:00 PST). Devpost requires a public GitHub repository with the topic `relate`, setup instructions, a project description, and disclosure of the project’s significant AI use and third-party tools. Keep the repository public and tagged through the winner announcement. [Official rules](https://relate.devpost.com/rules)

The competition form requires a video link. The event checklist calls for 1–2 minutes and an inspectable persistent Relate store. The first run generates `data/embodiment.rl` from the synthetic catalog. Show the generated file and the saved graph or run in the demo. [Event checklist](https://relate.devpost.com/#submission-checklist)

The November 27 rules update says judges supply their own keys for paid services and asks entrants to demonstrate any features that need a key. The core structured workflow requires no key. The README identifies the optional OpenAI provider, model, and ignored `.env` file. Project development began on November 15, within the contest period. [Official rules](https://relate.devpost.com/rules)

## Non-goals today

Real hardware control, general natural-language autonomy, MuJoCo dynamics, 3D assets, cloud deployment, multi-user authentication, optimal MILP search, automated external publication, and full failure recovery.
