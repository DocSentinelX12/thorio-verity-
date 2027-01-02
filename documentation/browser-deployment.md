# Customer-controlled browser deployment

## One product, shared engine

Browser access is a deployment mode of the same Thorio Verity product. It serves the existing desktop frontend and calls the same `verity_engine.bridge.dispatch` actions. Scenario validation, workflow execution, MCP authorization, evidence, reports, Evidence Passports, customer accounts, and workspace grants use the same engine and data model. There is no separate browser product and no Thorio-hosted service.

## Local browser mode

The desktop app can start the browser service on `127.0.0.1`. This mode is intended for one operator on the same computer:

- The service binds only to loopback and refuses LAN or public binding without HTTPS configuration.
- It validates the Host header, same-origin Origin, a random per-process session token, and a required custom request header.
- Browser account sessions are customer-local, hashed at rest, expiring, and revocable.
- Every protected engine operation is authorized by the shared engine against the signed-in customer account and its workspace grant.
- File imports and exports use bounded transfer controls. Arbitrary server filesystem paths are not accepted from the browser.
- Request bodies, prompts, credentials, and local paths are not written to request logs.

Local browser mode remains HTTP because traffic never leaves the customer's computer. Do not expose it through a LAN, reverse proxy, tunnel, or public internet.

## Customer-hosted HTTPS mode

A customer may run the same browser application and engine on infrastructure the customer owns and administers. This mode requires direct HTTPS termination by the Thorio Verity server in this release. Plain HTTP network binding is rejected.

### Before enabling remote access

1. Install Python 3.12 and the Thorio Verity source distribution on the customer-owned server.
2. From the source root, install the pinned runtime/build dependencies with `python -m pip install --disable-pip-version-check -r requirements-desktop-build.txt`.
3. Choose a persistent data directory on a protected local disk. Restrict the directory to the service account.
4. Start Thorio Verity locally, bound to `127.0.0.1`, using that same data directory.
5. Open the local browser interface and create the first owner account. Save the one-time recovery code outside the server.
6. Stop the local service.
7. Obtain a valid TLS certificate and private key for the DNS name customers will use. Keep the private key readable only by the service account (mode 600 on POSIX systems).
8. Start the service with HTTPS and the same persistent data directory.

Example:

```bash
PYTHONPATH=engine python -m verity_engine.web_server \
  --host 0.0.0.0 \
  --port 8765 \
  --public-host verity.example.com \
  --tls-cert /etc/verity/tls/fullchain.pem \
  --tls-key /etc/verity/tls/privkey.pem \
  --data-directory /var/lib/thorio-verity
```

Open `https://verity.example.com:8765/`. The configured public host must match the browser Host header and Origin exactly. The server enforces TLS 1.2 or newer, sends HSTS, and rejects requests for other hosts or origins. Use a firewall to expose only the HTTPS listener to the intended users. Keep the operating system, Python runtime, certificate renewal, backups, and service process under customer administration.

The server deliberately refuses to start in network mode unless:
- both a certificate and private key are supplied and load successfully;
- the private key is not group/world accessible on POSIX systems;
- the public hostname is explicitly configured; and
- the first owner account has already been created in the same data directory through loopback mode.

This prevents an unauthenticated remote visitor from claiming the initial owner account. If the owner account or recovery code is lost, follow the customer-controlled backup and recovery procedure.

### Multi-user and workspace boundaries

Customer-hosted HTTPS mode uses the customer-local account database and workspace grants. The shared engine checks role permissions and workspace assignment for each protected operation. A tester or reviewer must be explicitly granted access to a workspace. The server resolves workspace IDs to customer-owned evidence databases; browser requests cannot choose arbitrary database paths.

Owner and administrator accounts can manage users, grants, backups, and installation settings. Testers can execute permitted tests only in assigned workspaces. Reviewers have read and export permissions only in assigned workspaces. These permissions are enforced in the engine and not merely hidden in the interface.

All users of one deployment share the same customer-owned installation and its account database. Run one service instance per installation and use a persistent data directory. Do not share one writable data directory between multiple service processes or servers.

### Important operational boundaries

- The customer is responsible for TLS certificate acquisition and renewal, firewall rules, operating-system hardening, service supervision, patching, disk capacity, and backups.
- The service is not a managed hosting service. Thorio does not receive customer prompts, credentials, evidence, or account information.
- The service uses the same bounded request and upload limits as local browser mode. Very large backups should use the installed desktop application.
- Browser account sessions are held in application memory and must be treated as bearer credentials. Sign out on shared devices and protect the server and browser endpoints.
- The local desktop UI does not yet act as a remote administration console for a customer-hosted server. Use the customer-hosted browser interface for team access.
- HTTPS protects data in transit; it does not replace customer endpoint security, firewall controls, backups, or an independent security review.
- CI package installation checks do not replace testing the service in the customer's own environment.

## Running from source

Local-only:

```bash
PYTHONPATH=engine python -m verity_engine.web_server --host 127.0.0.1 --port 8765
```

Remote customer-hosted HTTPS:

```bash
PYTHONPATH=engine python -m verity_engine.web_server --host 0.0.0.0 --port 8765 --public-host verity.example.com --tls-cert /path/to/fullchain.pem --tls-key /path/to/privkey.pem --data-directory /path/to/persistent/customer-data
```

Stop the process to close browser access. The data directory and evidence databases remain on customer-controlled storage.
