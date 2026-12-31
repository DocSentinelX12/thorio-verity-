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

- `agent`: sends one prompt to the configured OpenAI-compatible endpoint, receives text, and evaluates one or more deterministic checks.
- `mcp_tool`: calls one explicitly allowlisted MCP tool using the server discovered in the desktop Connections screen. Each tool step requires checks against the normalized tool result.
- `branch`: evaluates a supported check against the immediately available output of an earlier, guaranteed step and routes to one of two named steps.
- `end`: marks a successful path as complete.

A later agent prompt or MCP tool argument value can use `{{step-id}}` to include the text output of a prior agent step or the normalized JSON result of a prior MCP step. Output references and branch inputs must be guaranteed to exist on every path reaching that step.

## Validation and execution boundaries

The local engine validates the complete workflow before invoking an agent or tool. It rejects duplicate or invalid step IDs, unknown step types, missing assertions, missing targets, cycles, unreachable steps, non-topological step order, unsafe output references, and paths that do not end explicitly.

- Maximum 50 steps per workflow.
- Every agent and MCP action requires at least one explicit assertion.
- Agent attempts default to one. A value from 1 to 3 is supported only when `retry_safe` is explicitly set to `true`.
- MCP tool steps are never automatically retried because a timed-out call may already have changed an external system.
- MCP tools must be discovered and individually named in the step's allowlist.
- The operator must approve the complete live workflow before execution.
- Agent request timeouts are bounded, MCP timeouts are bounded, and the calculated worst-case workflow duration must fit within the desktop execution limit.
- Raw prompts, agent responses, tool arguments, and tool outputs are not included in the evidence record by default.

## Evidence

One workflow produces one run in the existing SQLite evidence history. The record includes the workflow ID, aggregate outcome, ordered assertion results, agent metadata, and the existing hash-chain integrity data. The desktop Evidence History, Evidence Passport export, and HTML report screens use this same record.

Check expectations are retained in evidence. Customers should not put secrets, personal data, or other sensitive values into workflow IDs or assertion values. The SHA-256 chain detects edits to retained records but is not a digital signature or proof of authorship.

## Current integration limits

The current OpenAI-compatible adapter makes a separate one-shot request for each agent step. It does not intercept or prove the internal multi-turn tool loop of an arbitrary external agent runtime. MCP steps are explicit workflow actions, not tools dynamically selected by the model. The current workflow path can retain one stdio MCP server process and protocol session across sequential tool steps, while the standalone Connections tool-call action remains short-lived. The session is closed at workflow completion or failure. These boundaries must be shown clearly in product claims and reports until richer runtime adapters are implemented and verified.

Workflow import/export and execution are integrated into the desktop application. The published v0.1.0 installers do not contain this later main-branch development.
