# Customer-owned evidence backup integrity

The evidence backup action creates a separate SQLite copy on a path selected
by the customer. It does not contact a Thorio service or transmit database
contents.

Before copying, the shared engine verifies the source evidence hash chain. If
the source chain is invalid, backup creation is refused. After SQLite's online
backup completes, the engine runs SQLite's integrity check and verifies the
copied evidence hash chain. A backup is reported as successful only when both
checks pass. If either check fails, the incomplete destination file is removed.

The action refuses to overwrite an existing destination and refuses to use the
active database as its own destination. The customer should store backups in a
separate protected location and retain copies according to their own recovery
policy.

This operation backs up one evidence database only. It does not yet create a
full installation backup containing the workspace registry, customer accounts,
sessions, or all client workspaces, and it does not provide an in-product
restore workflow. Those capabilities must be completed before describing this
as full installation disaster recovery.

Evidence chain verification detects changes within the stored sequence. It
does not encrypt the backup, prove who created it, or protect it if an attacker
can replace both the database and its backup. Customers remain responsible for
protecting backup files using their own storage and access controls.
