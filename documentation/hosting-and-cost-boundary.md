# Hosting and Cost Boundary

This document is a product constraint, not a marketing slogan.

## Thorio must not be required to host
- Application runtime or API servers
- Customer databases or file storage
- Agent execution infrastructure
- Telemetry or analytics services
- Mandatory online licensing or activation endpoints
- A cloud service required for ordinary product operation

## Customer-controlled resources
Customers choose and control their own computer or server, database, backups, AI credentials, model-provider account, and any optional compute. Any provider usage fees are charged by that provider to the customer, not hidden inside Thorio Verity.

## No mandatory paid APIs
The core product must provide meaningful deterministic testing without paid model APIs. AI-assisted judging and provider-specific features are optional. The product must not make paid API calls unless the customer configures and explicitly enables them.

## No fragile free-tier dependencies
Do not make essential product functionality depend on a third-party free tier, quota, trial, or promotional offer. A service being free today is not evidence that it will remain free or unlimited.

## Commercial realities
The design can avoid mandatory Thorio infrastructure and required paid APIs, but it cannot honestly promise that every customer's total cost will be zero forever. Customers may choose paid compute, databases, AI providers, domains, certificates, backups, or other services. Thorio may also face ordinary business costs such as payment processing, legal work, code signing, and distribution. These costs must never be hidden or committed without approval.

## Licensing model boundary
Prefer locally verifiable signed license files and transparent entitlement dates over a mandatory online license server. Offline validation has inherent limitations and must not be marketed as impossible to bypass. A customer must be able to continue accessing its own data and exports if a license expires.

## Release gate
Any proposed dependency or feature that introduces a mandatory recurring service, usage quota, paid API, hidden network dependency, or Thorio-hosted component must be rejected or brought to the product owner for explicit approval before adoption.


## Optional customer-supplied model endpoints

The desktop edition can send a single scenario prompt to a customer-selected
OpenAI-compatible endpoint. No provider is bundled or required. Local model
servers can be used without an API key; remote providers may charge the
customer for usage. The customer must provide the endpoint, any key, and
per-run authorization. The adapter requires HTTPS for remote endpoints,
allows plain HTTP only on loopback, blocks redirects, disables ambient proxy
inheritance, and does not retry requests automatically. The endpoint URL and
API key are not stored by Thorio.
