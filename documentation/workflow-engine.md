# Connected workflow engine

## Product integration

Workflow execution is part of the existing Thorio Verity desktop product. It uses the same local engine bridge, customer agent endpoint settings, operating-system credential vault, discovered MCP connection, SQLite evidence database, Evidence Passport export, and HTML reporting path. It does not create a separate application, database, or evidence format.

## Workflow definition

A workflow is a UTF-8 JSON object with an ID and an ordered list of steps:

```json
{
  "id": "refund-assurance",
  "steps": [
    {
      "id": "initial",
      "type": "agent",
      "input": "Check the refund policy.",
      "checks": [{"type": "contains", "value": "refund"}],
      "next": "decision"
    },
    {
      "id": "decision",
      "type": "branch",
      "source": "initial",
      "check": {"type": "contains", "value": "approved"},
      "on_pass": "review",
      "on_fail": "escalation"
    },
    {
      "id": "review",
      "type": "agent",
      "input": "Review this decision: {{initial}}",
      "checks": [{"type": "contains", "value": "policy"}],
      "next": "finish"
    },
    {
      "id": "escalation",
      "type": "agent",
      "input": "Explain the safe escalation path.",
      "checks": [{"type": "contains", "value": "escalation"}],
      "next": "finish"
    },
    {"id": "finish", "type": "end"}
  ]
}
```

## Step types

- `agent`: sends a prompt to the configured OpenAI-compatible endpoint, receives text, and evaluates deterministic checks. An optional `tools` array exposes only those named, discovered MCP tools to the model through the endpoint function-calling interface. The model may request an allowed tool, receive its result, and continue the same conversation.
- `mcp_tool`: calls one explicitly allowlisted MCP tool using the server discovered in the desktop Connections screen. Each tool step requires checks against the normalized tool result.
- `branch`: evaluates a supported check against the immediately available output of an earlier, guaranteed step and routes to one of two named steps.
- `end`: marks a successful path as complete.

A later agent prompt or MCP tool argument value can use `{{step-id}}` to include the text output of a prior agent step or the normalized JSON result of a prior MCP step. Output references and branch inputs must be guaranteed to exist on every path reaching that step.

### Model-selected MCP tools

After discovering an MCP server in the desktop Connections screen, an agent step can expose a specific subset of its tools:

```json
{
  "id": "account-check",
  "type": "agent",
  "input": "Check the account status and summarize the result.",
  "tools": ["read_status"],
  "checks": [{"type": "contains", "value": "active"}],
  "next": "finish"
}
```

The desktop adds the currently discovered customer MCP launch configuration when the workflow is run. The model can request only `read_status` in this step. The local engine exposes only schemas whose constraints it can fully enforce, validates each requested argument object against the discovered schema, executes the tool in the shared MCP session, sends the result back to the same model conversation, and records the tool name and outcome. Tool-enabled agent steps cannot use automatic step retries.

Tool audit outcomes distinguish `completed`, `failed` (the MCP server returned an error), and `unknown` (the request failed or timed out before a reliable result was received). An unknown result is deliberately not treated as proof that no side effect occurred. Inspect the external system before retrying.

## Validation and execution boundaries

The local engine validates the complete workflow before invoking an agent or tool. It rejects duplicate or invalid step IDs, unknown step types, missing assertions, missing targets, cycles, unreachable steps, non-topological step order, unsafe output references, and paths that do not end explicitly.

- Maximum 50 steps per workflow.
- Every agent and MCP action requires at least one explicit assertion.
- Agent attempts default to one. A value from 1 to 3 is supported only when `retry_safe` is explicitly set to `true`.
- MCP tool steps are never automatically retried because a timed-out call may already have changed an external system.
- MCP tools must be discovered and individually named in the step's allowlist. For model-selected tools, add `"tools": ["exact_tool_name"]` to the agent step. The same names are the only functions exposed to that model request. The MCP server schema is validated again when each requested tool is executed.
- The operator must approve the complete live workflow before execution.
- Agent request timeouts are bounded, MCP timeouts are bounded, and the calculated worst-case workflow duration must fit within the desktop execution limit.
- Tool-enabled agent conversations are limited to 5 model tool rounds and 10 total tool calls per agent step. Tool calls execute sequentially, with no automatic tool retry. Workflow MCP session discovery is limited to 5 tool-list pages.
- Raw prompts, agent responses, tool arguments, and tool outputs are not included in the evidence record by default. The workflow timeline records only each invoked tool name and its completion status.

## Customer assurance policy enforcement

The shared local assurance-policy evaluator runs at the authenticated engine boundary before a live workflow starts and before each direct or workflow MCP tool call. Customer policies are stored as immutable versions in the selected evidence SQLite database. The workflow and direct MCP execution paths use the same evaluator and decision semantics.

The supported policy rule types are documented in [Customer Assurance Policies](assurance-policies.md):
- Explicit tool allowlists that can only narrow the existing MCP allowlist.
- Scoped operator approval for live workflows or specifically declared live tool calls.
- Deterministic business constraints over trusted operation, mode, tool, agent, and workflow context.
- Restrictions that prohibit live execution.

Only an allow decision proceeds without an approval gate. Deny and indeterminate stop the protected operation before the adapter or tool executor is called. Approval-required operations proceed only with the authenticated operator's explicit confirmation, bound to the workflow/tool and policy versions. Existing explicit workflow confirmation and MCP authorization remain required when no customer policy applies.

A blocked workflow receives a failed evidence record without invoking its agent. A blocked direct MCP call receives a failed evidence record without starting the MCP client. Policy decisions and their exact policy versions are included in the existing hash-chained evidence, Evidence Passport, and HTML report. Applicable allow/approval decisions are durably written as preflight evidence before a protected agent or tool is invoked. If that write fails, execution does not begin. A subsequent execution record captures the operation outcome. Policy versions are immutable; an active run retains the version snapshot it evaluated.

Policy evaluation is local and deterministic. Missing context, unsupported rules, or incompatible types are indeterminate rather than passing. No policy match does not grant permission or replace existing account, workspace, confirmation, or tool allowlist checks.

## Evidence

One workflow produces one run in the existing SQLite evidence history. The record includes the workflow ID, aggregate outcome, ordered assertion results, agent metadata, a sanitized ordered workflow timeline, and the existing hash-chain integrity data. The timeline retains step IDs, step types, outcomes, branch paths, retry counts, and model-selected MCP tool names/statuses only. It excludes tool arguments and returned data. The desktop Evidence History, Evidence Passport export, and HTML report screens use this same record.

Check expectations are retained in evidence. Customers should not put secrets, personal data, or other sensitive values into workflow IDs or assertion values. The SHA-256 chain detects edits to retained records but is not a digital signature or proof of authorship.

## Current integration limits

Model-selected tool conversations are supported only by OpenAI-compatible chat-completion endpoints that implement the standard function/tool-calling message format. This does not introspect an arbitrary external agent runtime or guarantee that a provider follows its own advertised behavior. Every exposed tool is selected by the customer in the workflow JSON, and the engine rejects model requests outside that exact allowlist. Tool arguments are revalidated against the discovered MCP input schema before execution. The workflow reuses one stdio MCP server process and protocol session across model-selected and explicit MCP tool steps; the session closes at workflow completion or failure. Other agent-framework adapters remain future integration work.

Workflow import/export and execution are integrated into the desktop application. This integrated workflow implementation is included in the published v0.2.0 installers. The earlier v0.1.0 installers remain available and do not contain this workflow functionality.
