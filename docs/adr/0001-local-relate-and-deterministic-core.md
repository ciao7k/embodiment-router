# ADR 0001 — Embedded Relate with a deterministic trusted core

Date: 2026-11-15 JST. Status: accepted. Decision owner: Astra.

## Context

The first milestone must prove real graph-backed hardware discovery on an Apple Silicon Mac without waiting for LLM accounts or a robot. Relate is a required core component, but its actual APIs must be verified rather than inferred from Neo4j.

## Decision

Use Python 3.12, FastAPI/Pydantic, `relate-db==1.0.1`, a local `.rl` store and Vue 3/TypeScript. Real parameterized Cypher owns task→capability, module→capability/interface/dependency, selected configuration and execution relationships. A bounded deterministic enumerator selects the cheapest feasible assembly. One validator decides physical/configuration feasibility at both planning and execution.

Use a single server worker and connection-per-operation under an RLock. Open, query and close on the same thread. Persisting a plan and its links is one transaction. Package the frontend locally; no remote CDN dependency at runtime. Bind localhost.

## Alternatives

- Relate CLI subprocesses: valid official interface, but weaker typed integration and more process overhead than the verified native Python wheel.
- Dedicated Relate HTTP/Bolt service: unnecessary deployment/threading complexity for this local workload.
- Shared global Python connection: rejected because the SDK enforces creating-thread ownership.
- A dedicated database thread: safe, but adds a queue/future lifecycle not justified by this catalog size.
- JSON/SQLite surrogate: rejected; cannot satisfy graph query and Relate integration requirements.
- LLM-first planner: deferred; it cannot establish physical truth and should not block Phase 1.

## Consequences

Store access is serial and not suited for a high-throughput multi-user service. Connection opening has overhead; benchmark only if it affects the demo. Catalog bounds prevent combinatorial runaway. `.rl` and runtime data stay ignored; reproducible seed manifests and an inspection command supply judge-visible evidence. Any future async DB or multiworker change requires a new ADR.

Sources verified today: [Python embedding](https://relatedb.ai/docs/guides/embed/python/), [Python API](https://relatedb.ai/docs/reference/api/python/), [v1.0.1 release](https://github.com/relatedb/relate/releases/tag/v1.0.1).
