# Thorio Verity: Getting Started

This guide walks through a first local test using the desktop application. You do not need an AI API key or a Thorio account to create a workspace, validate a scenario, evaluate a captured response, inspect evidence, or export a report.

## 1. Download the desktop build

Customer installers are distributed from the repository's versioned **Releases** page, not from an Actions run's temporary Artifacts section. The desktop build workflow publishes a release only after the acceptance gate and all four platform build and installation checks succeed.

The latest published customer release is [Thorio Verity v0.2.0](https://github.com/DocSentinelX12/thorio-verity-/releases/tag/v0.2.0). Download the installer for your operating system from that release page. The earlier [v0.1.0 release](https://github.com/DocSentinelX12/thorio-verity-/releases/tag/v0.1.0) remains available. Customer installers are distributed through versioned GitHub Releases, not temporary Actions artifacts.

The installers are unsigned and may display operating-system security warnings. Windows requires the supported Microsoft Edge WebView2 Runtime. Linux saved credentials require an available Secret Service implementation.

## Customer accounts and browser access

The current development branch adds customer-local owner sign-in to the desktop application. The first launch asks the customer to create an owner account and save a one-time recovery code. Subsequent launches require the customer account password. Passwords, sessions, and recovery-code hashes remain in the customer's local data directory. The published v0.2.0 installers predate this development work and do not contain these latest changes.

The desktop application can also open **Overview → Open browser workspace**. This starts the same shared engine on `127.0.0.1` for local browser use. Local browser mode is for the same computer only. Do not expose this HTTP listener to a LAN, reverse proxy, tunnel, or public internet.

## Customer-hosted team access

The current development branch also supports a customer-operated HTTPS browser deployment. It uses the same account database, workspace grants, engine, evidence, and reports. The customer must first create the owner account in loopback mode, then restart the service with a valid TLS certificate, protected private key, and explicit public hostname. Plain HTTP network binding is rejected.

See [Customer browser deployment](documentation/browser-deployment.md) for the full setup sequence, firewall boundaries, and customer responsibilities. This source-based deployment is not yet included as a standalone server installer in the published v0.2.0 release.

The owner recovery code is shown once. Save it outside the computer in a private location. It can recover the owner password if the password is lost. The owner can generate a replacement from the Account Security panel; replacing it immediately invalidates the previous code. Thorio cannot retrieve a lost code.

## 2. Create your local evidence workspace

1. Open Thorio Verity.
2. Select **Evidence history** in the left navigation.
3. Select **Create workspace**. Choose a new location and filename when the save dialog appears.
4. Wait for the success message. The database is stored on your device.

Keep the database in a location you control. Use **Back up database** to create a separate backup before important work. A backup never overwrites an existing file.

## 3. Validate your first scenario without an API

1. Open **Scenario lab**.
2. Select **Load example**.
3. Select **Validate scenario**. This checks the scenario definition; it does not contact an AI provider.
4. In **Evaluate a captured agent response**, paste a response you already have.
5. Select **Evaluate response**. The deterministic checks run locally and the sanitized result is saved to your selected evidence database.

The starter example checks only whether the response contains the word `refund`. Replace it with meaningful requirements for your own use case before relying on a result.

## 4. Optionally test a customer-controlled endpoint

You can configure an OpenAI-compatible chat-completions endpoint in Scenario Lab. This is optional.

1. Enter the endpoint base URL and model or deployment name.
2. Select the local evidence database.
3. If needed, enter a temporary API key or save it in the operating-system credential store.
4. Review the scenario and confirm that you authorize the request.
5. Select **Run and save evidence**.

A remote provider may charge you for usage. Thorio does not provide or pay for the provider account. Use a test or simulation agent and do not connect an agent that can perform consequential actions against real customers or systems. The Scenario Lab adapter sends one prompt per scenario. The integrated workflow editor in v0.2.0 supports bounded multi-turn OpenAI-compatible tool calling with explicitly allowlisted MCP tools.

## 5. Review evidence and export a report

1. Open **Evidence history** and load your database if it is not already selected.
2. Select **Verify integrity** to check the local evidence hash chain.
3. Open **Reports**, choose the same database, and choose a new HTML output path.
4. Select **Export report**. The report is a standalone local HTML file and can be printed to PDF using your browser or operating-system print dialog.

Evidence is designed to record test outcomes without storing raw prompts, raw responses, or API keys by default. A valid hash chain detects changes within the recorded chain; it does not prove who ran a test, when it occurred, or that an agent is safe.

## 6. Back up your work

Return to **Evidence history** and select **Back up database**. Save the backup separately from the active database. To use a backup later, browse to that file and select **Load evidence**.

## Important product limits

- The current desktop edition is local and single-workspace. It does not include multi-client agency workspaces, team roles, or client portals.
- The Scenario Lab adapter tests one prompt and response per scenario. The integrated workflow engine supports bounded multi-turn tool calling only with compatible OpenAI-style endpoints and explicitly allowlisted MCP tools.
- MCP stdio is supported. Streamable HTTP and arbitrary agent-framework runtimes are not implemented.
- Trace review imports supported OTLP JSON files. It is not a live trace collector.
- Evidence Passport hashes and local hash chains provide integrity checks, not digital signatures, authorship proof, certification, or a guarantee of safety.
- CI installation checks passed on GitHub-hosted machines. They do not replace testing on your own supported computer.
- The current installers are unsigned. No paid code-signing service is included.

For browser deployment boundaries, see [Customer browser deployment](documentation/browser-deployment.md). For detailed technical scope, see [Desktop application](documentation/desktop-application.md), [Evidence reports](documentation/evidence-reports.md), and [MCP connection safety](documentation/mcp-connection-safety.md).
