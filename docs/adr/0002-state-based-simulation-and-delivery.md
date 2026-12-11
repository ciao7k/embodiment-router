# ADR 0002 — Explicit assembly model and state-based demonstration

Date: 2026-11-15 JST. Status: accepted. Decision owner: Astra.

## Decision

Phase 1 uses SI-valued manifests, a simple base-plus-attachment geometry, and a deterministic discrete warehouse simulator. Modules are selected from capability and dependency relationships. Numeric limits, electrical compatibility, load and geometry are computed by trusted code. UI animation replays returned states; it never declares success itself.

The model assumes one battery, controller and mobile base, one module per attachment kind, and a camera optionally mounted on one lift. This bounded topology is stated openly and is not a general modular-robot assembly solver. All dimensions and ratings are synthetic fixtures, not manufacturer specifications.

A saved plan is a proposal, not permanent execution authority: execution reloads its modules and revalidates. Numeric goals are the effective values saved in the plan, including explicit overrides; refreshing the base Task must not silently change those goals. The camera optical point is modeled at its top, and the lift body plus extension contribute equally to camera elevation and external stack height. Battery/controller are inside the base shell but count as carried mass. Missing data, graph errors and infeasible requirements remain distinct outcomes. A minimal phase/state machine may branch on scenario type to determine task completion, but candidate selection may not branch on task name or ID.

## Delivery

Phase 1 structured task controls are accepted by the user requirements. The dashboard clearly labels deterministic planning. Natural-language structured outputs and tool calls arrive in Phase 2; MuJoCo arrives in Phase 3. This avoids claiming a language model or physics engine that is not running.

Preserve user control of publication: no public repo, paid services, hackathon submission or external messages until explicitly requested/confirmed. Local initialization, installation and tests are authorized. No credentials or local stores enter Git.

## Alternatives and consequences

Pure animation is rejected because it cannot prove completion. MuJoCo-first would delay the required graph/validation loop. The discrete model proves software decision and state invariants, not force dynamics, stability or real-world safety. These limits must remain visible in README and the dashboard.
