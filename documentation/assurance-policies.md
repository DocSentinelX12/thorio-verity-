# Customer Assurance Policies

## Purpose and scope

Customer Assurance Policies are deterministic, versioned controls evaluated by the local Thorio Verity engine before protected workflow and MCP tool actions. They add constraints to the existing authorization checks; they do not replace customer sign-in, workspace access, explicit tool allowlists, or operator confirmation.

Policies are stored in the selected customer evidence SQLite database. Each save appends a new immutable version. Evidence records the exact policy versions and decision that governed the operation. Policy data and evidence remain in the customer-controlled installation.

## Creating and saving policies

Open the Agent Assurance workflow view and use **Customer assurance policies**. Select or create an evidence database, edit the JSON policy, and save. Saving an existing `policy_id` creates the next version. Refresh lists the latest version for each policy. Older versions remain available to historical evidence.

A policy document contains:
- `policy_id`: stable identifier using letters, numbers, underscore, dot, colon, or hyphen.
- `name`: human-readable name.
- `description`: optional plain-text explanation.
- `enabled`: whether the latest policy version is evaluated.
- `scope`: optional exact workspace, agent, or workflow identifiers.
- `rules`: one or more supported deterministic rules.

The engine assigns the version number when saving. Direct validation and stored policy snapshots include a positive integer `version`. Each customer evidence database supports up to 100 policies, with up to 100 rules per policy.

Example:

```json
{
  "policy_id": "refund-live-approval",
  "name": "Require operator approval for live refunds",
  "enabled": true,
  "scope": {
    "agent_id": "refund-agent"
  },
  "rules": [
    {
      "type": "approval_required",
      "operation": "live_workflow"
    },
    {
      "type": "tool_allowlist",
      "allowed_tools": ["lookup_refund", "read_customer"]
    }
  ]
}
```

## Supported rules

### Tool allowlist

```json
{"type":"tool_allowlist","allowed_tools":["lookup_refund","read_customer"]}
```

Applies to live MCP tool calls. The tool must also be included in the workflow's explicit MCP allowlist or direct-call allowlist. A policy cannot expand that existing allowlist.

### Operator approval

```json
{"type":"approval_required","operation":"live_workflow"}
```

or

```json
{"type":"approval_required","operation":"live_tool_call"}
```

Other supported approval operations are `live_scenario` and `live_suite`.

The existing authenticated operator confirmation is captured as a scoped approval for the workflow or the specifically declared tool name and the policy versions evaluated. Approval references are retained in evidence. A confirmation cannot be reused for another workflow or a different tool name.

### Business constraint

```json
{
  "type": "business_constraint",
  "field": "mode",
  "operator": "equals",
  "value": "live"
}
```

Supported context fields are `operation`, `mode`, `tool_name`, `agent_id`, `workflow_id`, `workflow_step_count`, `timeout_seconds`, and `scenario_count`. The last three are numeric fields supplied by the trusted engine; ordered comparisons are supported only for these numeric fields. Supported operators are `equals`, `not_equals`, `in`, `not_in`, `less_than`, `less_than_or_equal`, `greater_than`, and `greater_than_or_equal`. Ordered comparisons require finite numeric values. Missing fields or incompatible types produce an indeterminate result, not a pass.

### Live execution restriction

```json
{"type":"execution_restriction","allow_live":false}
```

When `allow_live` is false, live workflow and tool operations are denied. Simulation operations are not converted into live operations by policy.

## Decision semantics

The evaluator returns one of four decisions:

- **allow:** all applicable policy rules permit the operation. Existing account, workspace, operator, and tool authorization checks still apply.
- **deny:** an applicable rule prohibits the operation. The protected action is stopped before execution.
- **require_approval:** an authenticated operator must explicitly approve the scoped operation before it proceeds.
- **indeterminate:** the engine cannot establish the required policy context or evaluate a rule. The protected action is stopped.

All applicable policies are evaluated. Deny takes precedence over indeterminate, indeterminate takes precedence over approval, and approval takes precedence over allow. A scope that cannot be resolved is indeterminate; a known non-matching scope is not applicable.

No applicable customer policy does not grant new permissions. The existing explicit authorization gates remain mandatory.

## Evidence, privacy, and limitations

Policy decisions record the operation, stable reason codes, policy identifiers and versions, enforcement outcome, and approval reference, authenticated customer-local actor ID, and role when applicable. Applicable allow/approval decisions are first written as a preflight evidence record before the protected agent or tool is invoked. If that durable write fails, the action is not attempted. A later execution record records whether the permitted operation ran. The evidence chain, Evidence Passport, and HTML report include the sanitized decision. Policy edits never rewrite old evidence.

Credentials, API keys, raw prompts, tool arguments, and full tool outputs are not copied into policy decision records. Policy documents remain in the selected customer database and are not sent to Thorio.

Policies evaluate only trusted application context and the supported deterministic rules. They are not a general-purpose policy language, do not execute arbitrary scripts, do not use model-generated authorization decisions, and do not guarantee complete agent safety or prevent every prompt-injection or misuse scenario. A hash verifies artifact integrity, not policy correctness or certification.
