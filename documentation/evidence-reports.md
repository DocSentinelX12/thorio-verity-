# Evidence reports

Thorio Verity currently produces self-contained HTML evidence reports using
Python's standard library. The report has no remote scripts, stylesheets,
fonts, tracking pixels, or image requests. A customer can open it locally and
use the operating system's print dialog to save or print it as PDF.

## Supported report modes

- Official report: Thorio Verity branding and attribution.
- White-label report: customer-selected plain-text brand name and six-digit
  hexadecimal accent color, with optional removal of Thorio attribution.
- Store-backed report: loads recent records from the local SQLite
  `EvidenceStore`, verifies the complete stored hash chain, and then renders
  the report.
- Store-backed file export: writes the HTML file without overwriting an
  existing destination.

## Privacy boundaries

Reports include run identifiers, scenario identifiers, timestamps, check
types and pass/fail status, optional agent adapter/model identity, user-reported
agent name/version labels, and evidence hashes. They deliberately omit raw
scenario input, raw agent response, API keys, and expected check values. All displayed
untrusted text is HTML-escaped. No remote assets are loaded.

When a store-backed report detects an invalid evidence chain, it displays a
prominent failure warning and withholds potentially tampered run details.
This is safer than presenting unverified records as trustworthy.

## Integrity limitations

A valid local hash chain means the stored sequence is internally consistent
with its recorded hashes. It does not prove who created the evidence, when the
tests actually occurred, or that the database was not replaced wholesale.
The report renderer displays hashes; store-backed report generation calls the
local chain verifier first. Stronger provenance would require a separately
trusted signature or external timestamp/anchor, neither of which is claimed
by this initial report feature.

## Current limitations

- HTML output only. PDF export is performed by the user's local print dialog.
- No logo upload or custom font support yet.
- No report sharing portal; files remain under customer control.
- No cryptographic signing of reports.
