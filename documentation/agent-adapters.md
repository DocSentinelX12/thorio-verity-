# Customer-controlled agent adapter

## Supported interface

The initial desktop agent adapter supports OpenAI-compatible chat-completion
endpoints. The customer supplies:

- Endpoint base URL.
- Model or deployment name.
- Optional API key.
- Scenario input and deterministic expected-output checks.
- A local evidence database.

The adapter sends one user message with temperature set to zero and returns
the first completion's text content. It does not discover provider accounts,
select models, create credentials, or send requests until the user starts a
scenario run and confirms that run.

## Network and credential safeguards

- Remote endpoints must use HTTPS.
- Plain HTTP is allowed only for localhost or loopback IP addresses, for local
  model servers.
- URLs containing user information, query strings, or fragments are rejected.
- Redirects are blocked.
- Ambient proxy environment variables are not inherited.
- Request and response sizes are bounded.
- The caller-configured timeout is enforced.
- Requests are not automatically retried.
- Customers may save API keys in the local OS credential store. If they do
  not opt in, a temporary key remains in memory for the run only.
- Keys are not written to evidence, reports, or plaintext application
  configuration.
- Raw prompts and raw provider responses are not stored in the evidence
  database by default.

Remote providers may charge for usage. The customer must supply and authorize
the endpoint and credentials. Local model servers can be used without an API
key. No Thorio-hosted inference, account, or licensing service is involved.

## Evidence behavior

After a successful response, deterministic scenario checks compare the text
against the expected conditions. The local evidence store records the scenario
identifier, expected check values, pass/fail outcomes, timestamp, non-secret
adapter/model identity, optional user-reported agent name/version, and chained
integrity metadata. It omits the prompt, raw response, and credentials.

If the provider request fails or times out, the current execution helper does
not create a completed test record. A timeout does not prove that a provider
did not finish processing the request. The user must check the provider or
agent before manually retrying.

## Explicit limitations

This adapter is a single prompt/response interface. It does not yet:

- Manage a multi-turn conversation.
- Orchestrate or inspect the agent's internal tool calls.
- Validate tool outputs against provider-specific output schemas.
- Import provider-specific traces automatically.
- Store or rotate API credentials in an operating-system credential vault.
- Guarantee that the remote endpoint behaves as a secure or isolated agent.

The separate MCP integration supports discovery and individually confirmed
single-tool calls, but it is not yet a complete agent conversation runtime.


## Agent identity in evidence

The customer can optionally supply an agent name and version label. The
evidence store records those user-reported labels with the adapter type and
model name. Thorio does not independently verify a user-entered version label
or attest that the endpoint is running that exact build. API keys, endpoint
credentials, prompts, and raw responses are not included in the stored record.
