# Agent adapter contract

## Purpose

Thorio Verity has one shared workflow engine. Every supported agent or tool integration connects to that engine through this adapter boundary. Adapters are not standalone products or separate test runners. They are interchangeable connection components used by the same workflow, policy, evidence, and reporting pipeline.

## Current interface

The current compatibility interface is:

```python
class AgentAdapter(Protocol):
    def run(self, prompt: str) -> str: ...
```

The initial `CallableAgentAdapter` wraps a customer-provided local Python callable. Existing callable functions remain supported for compatibility. The current OpenAI-compatible adapter is a one-shot prompt/response connection. It is not a multi-turn agent runtime and must not be described as one.

## Unified workflow adapter direction

The workflow engine will use a capability-aware adapter contract. The contract must allow the engine to determine, before execution:

- Adapter identity, version, and protocol version.
- Whether it supports one-shot requests, multi-turn sessions, tool invocation, streaming, or observation-only import.
- Required credentials and permissions.
- Declared network destinations and whether use can incur third-party charges.
- Timeout, response-size, and execution limits.
- Whether operations can create external side effects.
- Which events and outcomes the adapter can reliably observe.

Adapters return normalized events and outcomes to the shared workflow engine. The engine, not the adapter, owns workflow state, branching, retries, policy evaluation, run identity, evidence persistence, regression comparison, and report generation. An adapter must not create a separate evidence history or bypass policy checks.

Capabilities that are not supported must be reported as unsupported or indeterminate. The engine must never infer a successful tool call, permission check, or agent step from missing information.

## MCP integration

MCP discovery and MCP execution remain distinct operations. Discovery must not execute tools. Tool calls are made only as explicit workflow steps and pass through the shared policy and authorization layer. The adapter must expose protocol and transport limitations to the engine. A single MCP tool call does not, by itself, establish that a connected agent completed a multi-turn workflow.

## Safety boundary

- Constructing an adapter never connects to a provider or executes an agent.
- No adapter starts automatically.
- Credentials are obtained only through the customer-controlled secure configuration path.
- Secrets are not included in normalized events, evidence, or reports.
- Live execution requires explicit user authorization.
- Tool allowlists and policy checks are enforced by the shared engine, not solely by UI controls.
- Network destinations, timeouts, payload limits, and side effects are bounded and declared.
- Simulation and synthetic data are the defaults.
- Unsupported provider behavior must fail clearly rather than silently degrading.

## Compatibility

The adapter contract must preserve existing callable and one-shot integrations while allowing richer runtime-specific adapters to be added without changing the workflow, policy, evidence, or reporting model. All adapters must feed the same product execution path.
