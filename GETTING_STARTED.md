# Thorio Verity: Getting Started

This guide walks through a first local test using the desktop application. You do not need an AI API key or a Thorio account to create a workspace, validate a scenario, evaluate a captured response, inspect evidence, or export a report.

## 1. Download the desktop build

The latest verified desktop build is [GitHub Actions run #27](https://github.com/DocSentinelX12/thorio-verity-/actions/runs/52931928126).

1. Open the run and scroll to **Artifacts**.
2. Download the artifact for your operating system:
   - Windows: `thorio-verity-windows-latest`
   - Apple Silicon Mac: `thorio-verity-macos-latest`
   - Intel Mac: `thorio-verity-macos-26-intel`
   - Linux: `thorio-verity-ubuntu-22.04`
3. Extract the downloaded ZIP and use the installer or package for your operating system.

The run #27 artifacts expire January 7, 2027 under the retention setting active when that run started. Future workflow runs will retain artifacts for 30 days. These are not a permanent release channel. The installers are unsigned and may display operating-system security warnings. Windows requires the supported Microsoft Edge WebView2 Runtime. Linux saved credentials require an available Secret Service implementation.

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

A remote provider may charge you for usage. Thorio does not provide or pay for the provider account. Use a test or simulation agent and do not connect an agent that can perform consequential actions against real customers or systems. The current adapter sends one prompt per scenario. It is not a multi-turn agent runtime.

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
- The OpenAI-compatible adapter tests one prompt and response per scenario. It does not orchestrate multi-turn tool use.
- MCP support discovers a local server and permits one individually approved tool call. It is not a complete agent conversation test.
- Trace review imports supported OTLP JSON files. It is not a live trace collector.
- Evidence Passport hashes and local hash chains provide integrity checks, not digital signatures, authorship proof, certification, or a guarantee of safety.
- CI installation checks passed on GitHub-hosted machines. They do not replace testing on your own supported computer.
- The current installers are unsigned. No paid code-signing service is included.

For detailed technical scope, see [Desktop application](documentation/desktop-application.md), [Evidence reports](documentation/evidence-reports.md), and [MCP connection safety](documentation/mcp-connection-safety.md).
