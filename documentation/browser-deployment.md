# Customer-controlled browser deployment

## One product, shared engine

Browser access is a second way to use the existing Thorio Verity product. It serves the same desktop frontend files and calls the same `verity_engine.bridge.dispatch` actions. It uses the same scenario validation, workflow execution, MCP authorization, evidence schema, report generation, and Evidence Passport implementation. Browser access does not create a separate engine or a separate evidence format.

## Current local browser mode

The current implementation is a local-only browser service intended to run on the customer's own computer:

- The desktop app starts and stops the packaged `verity-browser` component.
- The browser service binds only to `127.0.0.1`. It rejects non-loopback binding.
- The service opens the shared interface in the default browser.
- When launched from desktop mode, the browser service opens the currently selected desktop evidence database. If no database has been selected, it uses a stable local application-data path.
- The server validates the Host header, exact same-origin Origin, a random per-process session token, and a required custom request header.
- It serves only the three known frontend files and one engine API route. It does not expose arbitrary filesystem paths or a general-purpose proxy.
- Browser file imports are size-bounded. Database uploads are copied into the local data directory and checked with SQLite before use. Exports are generated in a temporary directory and returned as browser downloads.
- Requests and responses are bounded. Request bodies, prompts, credentials, and local paths are not written to request logs.
- Browser mode uses temporary API keys supplied for a run. Saved operating-system credentials remain available in desktop mode and are not exposed through the browser API.
- The service is stopped from the desktop app and is also stopped when the desktop window closes. Stopping the service does not delete the evidence database or downloaded reports.

## Important security boundary

This first browser deployment is local-only. It is not a remote server, multi-user deployment, or client portal. The service must not be exposed through a LAN interface, reverse proxy, tunnel, or public internet. It does not yet provide user accounts, sessions for multiple people, organization membership, role-based access, per-client authorization, or tenant-isolated database access.

Remote customer-hosted browser access is a separate security milestone. It must add authentication, authorization, organization and client isolation, secure session management, CSRF protections, secure credential handling, transport security guidance, and server deployment lifecycle controls before network binding can be enabled. The default local service deliberately refuses network binding rather than exposing an unauthenticated engine.

## Running from source

From the repository root, with Python 3.12 available:

```bash
PYTHONPATH=engine python -m verity_engine.web_server --host 127.0.0.1 --port 8765
```

Open `http://127.0.0.1:8765/` in the same computer's browser. Stop the process to close browser access. The packaged desktop installer includes the browser service executable and launches it from the Overview screen.

## Verification

The single consolidated product acceptance test exercises the browser server against the shared engine, including health/version reporting, evidence workspace creation, integrity verification, deterministic test execution, HTML report download, JSON scenario upload, rejection of an invalid session token, and rejection of non-loopback binding.

Automated acceptance checks do not replace security review or independent customer-device testing. Do not describe this local-only mode as remote or multi-user capable.
