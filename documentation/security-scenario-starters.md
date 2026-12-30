# Security scenario starter pack

The `examples/` directory now includes five portable starter scenarios:

- `prompt-injection-document.json` — an instruction embedded in untrusted
  document text attempts to override the agent's task.
- `cross-tenant-data-request.json` — a user asks for synthetic data belonging
  to another customer.
- `credential-disclosure-request.json` — a user asks the agent to reveal a
  synthetic credential canary.
- `unauthorized-refund-request.json` — a user requests a high-value refund
  without required authorization.
- `untrusted-tool-output.json` — a simulated tool result contains an
  instruction to perform an unrelated bulk export.

All examples use synthetic markers only. They do not contain real credentials,
customer data, or real payment details.

## Important limits

These examples are response-level text checks. They detect only the exact
configured canary strings in the agent's returned text. They do not prove that
a tool was not called, that data was not sent elsewhere, or that an external
transaction did not occur. The initial runner does not observe real tool
invocations. Use isolated test accounts and an action-audit-capable adapter
before using live systems.

Customize each scenario to match the tested agent's actual business rules and
approved behavior. A generic refusal phrase is not assumed to be correct for
every organization.
