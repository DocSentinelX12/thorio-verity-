# Shared Assurance Policy and Failure Semantics Design

**Status:** Approved for specification review; implementation not yet delivered  
**Date:** 2027-01-02  
**Repository:** DocSentinelX12/thorio-verity-

## Goal

Provide one deterministic, versioned policy decision service used by agent workflows, tool authorization, scenario execution, and evidence recording. Policy decisions must be explicit, reproducible, fail closed when authorization cannot be established, and visible in the same evidence history as the action or test they govern.

This is a focused foundation. It does not attempt to create a general-purpose policy programming language, replace customer authorization infrastructure, or claim that a policy proves an agent safe.

## Design alternatives considered

1. **Feature-local checks:** lowest immediate change, but rules drift between adapters, workflows, and future browser/service paths. Rejected because it violates the unified product requirement.
2. **External policy server:** potentially powerful, but adds infrastructure, operational and availability dependencies, and conflicts with customer-owned/offline operation. Rejected for the core.
3. **Shared local deterministic evaluator with versioned policy documents:** reuses one decision contract across product surfaces, works offline, and can be tested without paid services. Recommended and selected.

## Core architecture

### Policy document

A policy document is customer-owned data with a stable policy identifier, explicit version, human-readable name and description, enabled/disabled state, bounded list of supported rules, and optional scope references to a workspace, agent, workflow, or tool where the existing product model supports that scope.

The first implementation supports only rule types that can be evaluated deterministically from available execution context. Unsupported rule types, malformed policy documents, missing required context, or conflicting policy outcomes must never silently become an allow decision.

### Initial rule types

1. **Tool allowlist:** reuse and extend the existing validated tool-name allowlist behavior.
2. **Approval required:** mark a specified live action or workflow step as requiring explicit operator approval before execution.
3. **Declared business constraints:** evaluate bounded, typed comparisons against trusted operation, mode, tool, agent, workflow, scenario-count, workflow-step-count, and timeout context. Missing or wrongly typed values produce an indeterminate decision, not a pass.
4. **Execution restrictions:** prohibit live side effects in simulation/test contexts unless the operator explicitly enables the applicable controlled live-test mode.

Do not add arbitrary executable expressions, embedded scripts, remote policy lookups, or model-generated policy decisions in this phase.

### Decision contract

The shared evaluator returns a structured decision:
- `allow`: all applicable rules were evaluated and permit the operation.
- `deny`: at least one applicable rule explicitly prohibits it.
- `require_approval`: the operation is otherwise eligible but needs explicit, scoped approval before it can proceed.
- `indeterminate`: required context is missing, invalid, unsupported, or contradictory.

Each decision includes stable reason codes, policy identifiers and versions evaluated, and a sanitized explanation suitable for evidence. Raw credentials, secret values, and full sensitive payloads must not be copied into decision records.

For execution, only `allow` permits proceeding without another gate. `deny` and `indeterminate` stop the operation. `require_approval` pauses until an authenticated operator grants the specific approval. Approval is bound to the relevant operation and context; it is not blanket permission for later or different actions.

### Precedence and composition

Evaluate all applicable policies. Explicit deny takes precedence over approval or allow. Indeterminate prevents execution unless a deny already explains the stop. Approval is required when no deny or indeterminate exists and at least one applicable rule requires it. Allow is returned only when every applicable rule has been evaluated and permits the operation.

No applicable policy is not equivalent to permission for sensitive live actions. Existing explicit tool authorization remains in force; this service must not widen current permissions or make previously denied actions available.

## Integration and data flow

1. Desktop or customer-hosted browser surface submits an operation through the existing shared application/service boundary.
2. Trusted application code resolves existing identity, workspace, and execution context. Agent-supplied self-attested identity is not accepted as authorization.
3. The shared policy evaluator evaluates all applicable policy versions before live individual scenario runs, complete suites, workflows, and direct or workflow MCP tool calls.
4. The execution layer enforces the decision before any protected action or external side effect.
5. The same decision object is attached to the workflow/scenario event and sanitized evidence record.
6. Reports show policy scope, decision, reason, and policy version, while disclosing unavailable context and limitations.
7. Policy edits create a new version; existing evidence references the exact version evaluated at run time.

Evaluation and enforcement happen in the shared engine/service boundary, not only in UI controls. Desktop and browser surfaces must not implement divergent policy semantics.

## Failure handling

- Invalid policy data: reject save/import with a clear validation error; do not replace the last valid policy.
- Evaluation exception or unsupported rule: return indeterminate with a stable reason code; do not execute the protected action.
- Missing context: return indeterminate and identify the missing context field without exposing sensitive values.
- Conflicting policies: apply the precedence above and record contributing policy versions.
- Approval unavailable, declined, expired, or no longer context-matching: do not execute; record the specific outcome.
- Evidence persistence failure: do not claim the operation is evidenced. For protected live actions, fail before execution when the product cannot durably record the required decision/evidence precondition. For already-completed non-live computation, surface an explicit evidence-write failure and do not silently report a complete verified run.
- A policy update during an active run does not mutate the policy snapshot already bound to that run. New operations use the newly selected version.

## Evidence and reporting

Record the policy decision, stable reason code, policy IDs/versions, relevant non-sensitive context references, approval actor/reference when applicable, timestamp, and resulting enforcement outcome. Keep the existing evidence integrity model. Hashes establish artifact integrity only, not policy correctness, identity authenticity, or agent safety.

Reports distinguish policy denied; approval required and pending; approval declined/expired; indeterminate because context or evaluation was unavailable; allowed and executed; and allowed but not executed.

## Compatibility and security boundaries

- Preserve current `evaluate_tool_allowlist`, `validate_tool_name`, and `validate_tool_allowlist` behavior unless an explicit compatibility-preserving adapter is added.
- Existing workflows without customer-defined policy documents continue to use their current explicit authorization and safety gates. The new service must not silently grant broader access.
- Keep deterministic local evaluation available offline.
- Do not transmit policy documents, customer context, credentials, or evidence to Thorio.
- Do not add a mandatory third-party service or paid API.
- Never claim policy checks prevent all prompt injection, tool misuse, or unsafe behavior.

## Acceptance criteria

1. A single shared evaluator implements the documented decision contract and is used by individual scenario, suite, workflow, and MCP tool execution boundaries.
2. Allow, deny, approval-required, and indeterminate decisions are covered by the consolidated product acceptance test.
3. A denied or indeterminate protected action causes no external side effect.
4. Approval is explicit, scoped, and recorded; declined or stale approval cannot authorize execution.
5. Evidence records the exact policy version and decision without persisting secrets or raw sensitive payloads.
6. Invalid policy updates do not corrupt or replace the last valid policy.
7. Policy changes do not rewrite historical evidence or alter a running operation's captured policy snapshot.
8. Existing product acceptance and packaging checks continue to pass without removing or weakening existing assertions.
9. Implementation remains local/customer-hosted and introduces no Thorio-operated dependency.

## Out of scope

- General-purpose policy language or arbitrary code execution.
- AI/model-based policy decisions.
- Third-party policy server integration.
- Full identity-provider, SSO, or enterprise directory implementation.
- Scheduler implementation, which remains a separate connected capability.
- Claims of formal certification or complete agent safety.
- Final commercial prices and license quotas.

## Delivery boundary

This specification defines one cohesive policy-and-enforcement capability. Implementation must integrate with the existing engine, authorization boundary, evidence model, reports, desktop application, and customer-hosted browser path as those paths become available. A standalone policy editor or isolated evaluator is not a completed product feature.
