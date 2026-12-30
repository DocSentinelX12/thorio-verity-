# Agent adapter contract

Thorio Verity uses a small adapter boundary so the assurance engine does not
need to know how a customer built or runs an agent.

## Current interface

An adapter implements:

```python
class AgentAdapter(Protocol):
    def run(self, prompt: str) -> str: ...
```

The initial `CallableAgentAdapter` wraps a local Python callable. Existing
callable functions remain supported for compatibility.

Constructing an adapter does not connect to anything. The adapter is invoked
only when a test is explicitly run. Adapter output must be text; structured
responses must be normalized by a future platform-specific adapter before they
reach the deterministic text runner.

## Safety boundary

- No adapter is started automatically.
- No credentials are accepted or stored by this interface.
- No network connection is created by the base adapter layer.
- Live integrations must define explicit endpoint, authentication, timeout,
  permission, and side-effect controls before they are added.
- Use isolated test agents and synthetic data by default.

## Planned integrations

Future adapters may connect to supported MCP servers or import supported
execution traces. Those are separate, opt-in integrations. Trace import is
not a live agent connection. MCP tool discovery must be separated from tool
execution, and no tool should be called during ordinary scenario evaluation
without explicit authorization.
