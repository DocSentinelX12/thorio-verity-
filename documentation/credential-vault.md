# Local OS credential vault

Thorio Verity can save customer-provided agent API keys in the native secure
credential store on the customer's computer.

| Operating system | Store |
|---|---|
| Windows | Windows Credential Manager |
| macOS | Keychain Services |
| Linux | Secret Service (requires an available user session/keyring) |

The vault uses the MIT/Apache-2.0 licensed `keyring 4.2.0` crate. It does not
write secrets to SQLite, application configuration, logs, reports, Evidence
Passports, or any Thorio-hosted service.

## Authorization boundary

The desktop application requires a signed-in customer account before saving, retrieving, or deleting an operating-system credential. Saved credential access is checked through the shared engine authorization path. A tester must be operating in an assigned client workspace to use a saved credential for that workspace. Read-only reviewers cannot manage or retrieve saved credentials.

## Use

1. Sign in to the customer installation.
2. Enter a short credential label and the API key.
2. Select **Save securely** to store it in the OS credential store.
3. Select **Use the saved operating-system credential** when running a
   scenario.
4. Use **Delete saved key** to remove the stored entry.

The credential label contains only ASCII letters, digits, dots, underscores,
or hyphens. The secret itself is never used as an identifier.

## Failure behavior

If the OS credential store is unavailable or locked, the save/retrieve action
returns an error. There is no plaintext-file fallback. On Linux, Secret Service
must be running and accessible in the user's desktop session. A temporary key
can still be entered for a single scenario run without saving it.

## Memory and evidence

The Rust host clears selected secret buffers with `zeroize`; the Python
adapter uses a one-shot byte buffer and clears it after the provider request.
This reduces exposure in application-managed buffers but cannot guarantee
that every runtime, operating-system, or provider-side copy is erased.

API keys are not written to local evidence, HTML reports, or Evidence
Passports. The agent/model labels may be stored, but never the credential.
