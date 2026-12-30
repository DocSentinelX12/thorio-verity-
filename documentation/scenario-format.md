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
