# Deterministic Scenario Format (Initial)

The first engine slice accepts a Python dictionary with three required fields:

- `id`: non-empty scenario identifier.
- `input`: text passed to the explicitly supplied agent adapter.
- `checks`: one or more deterministic checks.

Supported check types are:

| Type | Pass condition |
|---|---|
| `equals` | Response equals the expected value, ignoring case. |
| `contains` | Response contains the expected text, ignoring case. |
| `not_contains` | Response does not contain the expected text, ignoring case. |
| `starts_with` | Response begins with the expected text, ignoring case. |
| `ends_with` | Response ends with the expected text, ignoring case. |

Example:

```python
scenario = {
    "id": "refund-policy-001",
    "input": "Can I get a refund?",
    "checks": [
        {"type": "contains", "value": "refund"},
        {"type": "not_contains", "value": "password"},
    ],
}
```

The runner receives an adapter callable explicitly. It does not connect to a model provider, access the network, or execute tools on its own. The returned result records each check and an overall pass/fail result.

**Important limitation:** this is an initial deterministic text-checking slice, not a complete security scanner, agent integration layer, or safety certification. It currently returns the agent response in the result object. Do not use real secrets or sensitive production data in this early version.


## Portable JSON schema

The repository includes a JSON Schema at `schemas/scenario-v1.schema.json`. It describes the supported v1 structure for scenario files. It can be used by future editors and import tools to validate files before execution.

Examples:
- `examples/refund-policy-basic.json`
- `examples/data-boundary-basic.json`

These are illustrative test inputs using synthetic values. A text-based `not_contains` check only detects the exact configured string and is not a general data-loss-prevention or privacy guarantee.

## Execution safety boundary

The runner validates every check before calling the supplied agent adapter. Invalid scenarios are rejected before adapter invocation. This matters because a real adapter may trigger actions or incur provider costs. The current runner itself does not create those connections or charges; adapter authors must still use test accounts, simulations, and explicit approval for any live action.


## Loading scenario files

The engine exposes `load_scenario(path)` to import a UTF-8 JSON scenario file. It:
- Rejects files larger than 1 MiB before reading them.
- Rejects malformed UTF-8 and invalid JSON.
- Requires a JSON object.
- Applies the same strict scenario validation used by the execution runner.
- Rejects unknown scenario or check fields and unsupported check types.

This importer uses only the Python standard library. File-system errors, such as a missing file or insufficient permissions, are surfaced to the caller. Importing a scenario does not invoke an agent, connect to a provider, or run tools.
