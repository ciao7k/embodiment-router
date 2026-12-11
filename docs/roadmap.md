# Roadmap and delegation

## Phase 0 — Architecture and research

Astra: environment inventory, official SDK/rules verification, scope, graph model, API contract and ADRs. Local baseline: macOS 26.6.2 arm64, Git 2.54.0; system Python 3.9.6; no Node/npm/uv/brew/docker on default PATH. Existing Codex runtime provides Python 3.12.14 and Node 24.22.1 without altering system software. Initial official version discovery: Relate 1.0.1 with arm64 wheel. Runtime probe and implementation checks remain distinct from documentation verification.

## Phase 1 — Working vertical slice (accepted 2026-11-15)

All seven user-defined acceptance criteria passed; see [verification](verification.md) for actual commands, test results, browser checks and limitations.

Delegate backend and dashboard in parallel only after the shared API contract is read.

| Unit | Owner | Deliverable and gate |
| --- | --- | --- |
| B1 | Sol backend | Locked Python project; real Relate repository + transactional seed + process restart persistence test. |
| B2 | Sol backend | Typed task/manifests; graph provider/dependency queries; generic enumerator and validator; independent negative tests. |
| B3 | Sol backend | `/api` endpoints; saved plan/run links; execution gate; state-based simulator tests. |
| F1 | Sol dashboard | Vue/TS graph, task form, configuration and evidence; use server contract, clear loading/failure states. |
| F2 | Sol dashboard | State replay and agent timeline; responsive local production build; no claims of live LLM/MuJoCo. |
| I1 | Coordinator | Independent Git init, safe ignores/env example, setup/start scripts, integration/browser verification. |
| R1 | Astra | Review architecture and critical invariants; return concrete defects to Sol; record actual acceptance results. |

Ownership: backend Sol owns `backend/`, Python manifests/tests and implementation-specific scripts; frontend Sol owns `frontend/`; Astra owns README and `docs/`; coordinator owns root integration files. Coordinate README command changes after scripts stabilize. Do not overwrite other agents' files.

Required demonstration: fresh seed → high-shelf plan → constraints → actual simulated inspection; carrying and low-clearance tasks; too-low budget and incompatible module rejection; reopen persisted records.

## Phase 2 — LLM tools (accepted 2026-11-15, bounded MVP)

OpenAI Responses is the user-selected route. Thirty-six total backend/protocol tests and five authorized real-agent smoke requests passed the integration/safety gates. Three supported tasks planned correctly, an impossible budget remained blocked, and an unsupported flying/welding goal was rejected. The budget-infeasible case used a coarse `unsupported` agent label; refine this distinction next. See [Phase 2 verification](phase2-verification.md).

Structured `TaskSpec` extraction with timeout and bounded input; typed query/plan/validate tools with no arbitrary Cypher exposure. Execution remains a separate explicit user action. Preserve deterministic validation. Log model/provider/version and tool results, redact secrets. LLM failure returns an honest error or explicit structured mode. The user-supplied private key enabled the authorized real API smoke tests; no credentials are committed.

## Phase 3 — Physical simulation (accepted 2026-11-15, bounded MVP)

The [Phase 3 contract](phase3.md) and [ADR 0004](adr/0004-bounded-mujoco-simulation.md) define the accepted MuJoCo engine beside the retained discrete baseline. `mujoco-core==4.0.1` drives actual rail motion, camera lift and weld-assisted dynamic-object transport. Fifty tests and the full check pipeline passed. Independent HTTP/browser checks verified all three tasks, actual obstacle-contact failures, measured side-view playback, and seven new Runs plus a legacy Run after restart. An optional native render provides additional evidence. See [Phase 3 verification](phase3-verification.md) for results and explicit model limitations. No LLM request was made for this phase.

## Phase 4 — Reliability, replanning and evaluation (accepted 2026-11-15)

The [Phase 4 contract](phase4.md) and [ADR 0005](adr/0005-isolated-replanning-and-evaluation.md) define accepted versioned fault contexts, graph-backed replacement proposals, preserved execution gates, and a fixed local comparison suite. The full setup/check pipeline passed 57 tests. Independent API/browser checks verified eighteen evaluation rows, honest failure/recovery distinctions and explicit denominators; contexts, replans, runs, evaluations and legacy records survived restart. See [verification](phase4-verification.md). This scope includes no new LLM requests or remote publication.

## Submission preparation — not performed

Demo recording and release-oriented license/third-party attribution review remain separate work. Recheck conflicting event pages and disclose significant AI assistance and actual model roles before submission. GitHub publication and formal competition submission have not been performed and require the project owner's explicit authorization.
