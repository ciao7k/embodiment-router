# ADR 0003 — Bounded language agent above the deterministic core

Date: 2026-11-15 JST. Status: accepted. Owner: Astra (`gpt-6-astra`).

## Context

Phase 1's real Relate queries, validator and execution gate are accepted. Phase 2 adds genuine natural-language interpretation and model-requested tool calls without allowing the model to certify physical feasibility or automatically spend money. The development model is not the application's runtime provider.

The user explicitly selected OpenAI API access and authorized limited real integration testing after personally pasting the API key into the ignored local `.env`. No credential is copied from another application's authentication store. Missing credentials remain a real-model verification blocker, not permission to use another provider.

## Decision

Keep one bounded, provider-neutral application loop. A model proposes typed tools; application code validates and executes an allowlist of graph/planning/validation functions, then returns real tool results to the model. A planned completion requires an actual saved Plan, whose deterministic checks are the authority on physical feasibility. A final clarification/unsupported decision vetoes a planned completion even if an earlier tool produced a valid proposal. It cannot alter capabilities, physical values, validation results or runtime success. The agent has no execute, shell, arbitrary Cypher, file-read, network-fetch or catalog-write tool.

`query_hardware` discovers task capability/provider/interface facts from Relate. `plan_configuration` invokes the existing deterministic planner/validator through a shared service. `validate_configuration` checks a proposal with the same service. Execution remains the existing explicit UI action and `/api/execute` endpoint, which reloads and revalidates hardware.

The request's numeric budget is a hard cap. A model-extracted lower textual budget may tighten it; a model cannot increase it. Typed numeric overrides retain Phase 1 semantics. Unknown tasks, unsupported behaviors and important ambiguity produce clarification/unsupported responses, never silently substitute a canned task.

Maximums: 2,000 prompt characters, four model turns, four tool calls, one tool call per turn, 30 seconds per model call, 90 seconds per request, and 64 KiB per provider response. Timeouts and refused/malformed/incomplete outputs are explicit failures. No automatic retry, provider switch, silent fallback or automatic execution. Never hold a database lock while waiting for a model.

The checked-in example defaults to disabled. The local authorized setup uses `openai_responses`, `EMBODIMENT_ALLOW_PAID_LLM=1`, and a user-supplied `OPENAI_API_KEY`. The only inference destination is `https://api.openai.com/v1/responses`; custom URLs and redirects are rejected. No automatic provider switch exists.

Implement only `disabled` and `openai_responses`. Use native Responses function calls and strict final structured output, with `store:false`, `parallel_tool_calls:false`, `max_output_tokens:1200`, and no retries. Default runtime model is `gpt-5.4-mini`, `reasoning.effort=none`: official documentation lists function calling and structured outputs and does not mark it deprecated. GPT-4.1 mini and GPT-5 mini are currently marked deprecated, so they are not the default. Published standard text rates on the verification date are $0.75/M input and $4.50/M output tokens; record returned usage rather than guessing actual charges. Model access is only established by a successful authorized request.

An API key's presence is necessary but does not alone enable paid inference; the explicit server-side opt-in is also required. Do not expose either secret through API responses, logs or Git. The user-selected API route supersedes preliminary local/subscription exploration; no local model or subscription adapter is part of the implementation.

## Alternatives

- **Ollama local:** official local chat supports native tools and schema output. It would require installing/downloading and validating a local model. Not implemented because the user selected their OpenAI API key.
- **Codex CLI subscription:** noninteractive structured output and existing ChatGPT sign-in are documented, but this is a personal coding-agent interface with subscription/credit usage and a broader tool surface. Not used as an application inference backend; auth tokens are never read or reused.
- **OpenAI API without native tools:** rejected because the requested milestone includes real model-requested tool calls, not only JSON parsing followed by an invisible hard-coded pipeline.

## Audit and compatibility

Persist AgentRun ID, provider, reported model, status, interpreted task, effective budget, bounded tool-call metadata, sanitized errors and produced Plan link in Relate. Do not store chain-of-thought or unbounded provider logs. No secrets in application logs, browser responses or Git. The added AgentRun label is additive; Phase 1 stores remain compatible and existing seeds are not reset.

The existing structured-task endpoints stay usable with every LLM provider disabled. The dashboard distinguishes actual provider availability, inference failure, unsupported requests and genuinely infeasible robot configurations.

## Official evidence checked 2026-11-15

- [GPT-5.4 mini capabilities and pricing](https://developers.openai.com/api/docs/models/gpt-5.4-mini)
- [OpenAI function calling](https://developers.openai.com/api/docs/guides/function-calling)
- [OpenAI structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=responses)
- [Codex noninteractive mode](https://learn.chatgpt.com/docs/non-interactive-mode)
- [Codex authentication](https://learn.chatgpt.com/docs/auth)
- [Ollama chat endpoint](https://docs.ollama.com/api/chat)
- [Ollama tool calling](https://docs.ollama.com/capabilities/tool-calling)
- [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs)

These documents establish interface behavior, not this machine's model access, billing authorization or end-to-end success.
