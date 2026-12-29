# State DB disaster-recovery runbook

This runbook is the operational procedure for recovering Synlynk context on a
second machine. The canonical database is the registry-selected `state.db`;
do not copy an arbitrary worktree or legacy database into place.

## Recovery model

- One stable GPG keypair is used per product/workspace.
- The public-key fingerprint is recorded in the DR ticket and backup manifest.
- The private key is kept offline or in the operator's secure key store. It is
  never committed to GitHub, Google Drive, iCloud, or the repository.
- Rotate the keypair only for compromise, loss, or an intentional rotation.
  Keep old public keys available while old packages are retained.
- Retain at least two encrypted copies in independent destinations. GitHub
  private release/artifact storage, Google Drive, and an iCloud-synced folder
  are provider options; none is the source of truth and no hosted Vizor is
  required.

## Create an encrypted package

On the healthy machine, verify the current state first:

```bash
synlynk state inventory --all
synlynk status
```

Create a package with the DR public-key fingerprint (or an accepted GPG
recipient identifier):

```bash
synlynk backup package \
  --recipient '<DR_PUBLIC_KEY_FINGERPRINT>' \
  --output-dir /path/to/offline-dr/state
```

The command creates an online SQLite snapshot, verifies its integrity, encrypts
it, writes a checksum manifest, and removes the temporary plaintext. Copy the
`.db.gpg` and matching `.json` files to at least two independent destinations.
Upload only those encrypted files. Record the artifact names, SHA-256 values,
creation time, key fingerprint, and destinations in the DR ticket.

The lower-level commands remain available when investigating a package:

```bash
synlynk backup create --output-dir /path/to/offline-dr/state
synlynk backup verify /path/to/offline-dr/state/state-<timestamp>.db
synlynk backup encrypt /path/to/offline-dr/state/state-<timestamp>.db \
  --recipient '<DR_PUBLIC_KEY_FINGERPRINT>'
```

## Second-machine restore drill

1. Install the same Synlynk release (or a newer release whose state schema is
   compatible) on a clean machine.
2. Import the DR private key through the local secure key store. Do not place
   the private key in the repository or synced backup folder.
3. Download the encrypted artifact and matching manifest from a destination.
4. Verify the encrypted artifact before restoring:

   ```bash
   synlynk backup verify-encrypted \
     /path/to/state-<timestamp>.db.gpg \
     --keychain-service '<KEYCHAIN_SERVICE>'
   ```

   If the key is protected without macOS Keychain, use the local GPG agent and
   omit `--keychain-service`.
5. Decrypt to a local temporary path with GPG. Keep that plaintext path outside
   the repository and remove it after the restore is complete.
6. Run a dry-run restore. Use the canonical destination returned by
   `synlynk state inventory` on the new machine:

   ```bash
   synlynk state restore /tmp/state-snapshot.db \
     /path/to/canonical/state.db \
     --slug '<PRODUCT_SLUG>' \
     --product-id '<PRODUCT_ID>'
   ```

7. Review the dry-run archive and lineage information. Apply only when the
   destination and product identity are correct:

   ```bash
   synlynk state restore /tmp/state-snapshot.db \
     /path/to/canonical/state.db \
     --slug '<PRODUCT_SLUG>' \
     --product-id '<PRODUCT_ID>' \
     --apply
   ```

8. Verify the recovered state and registry lineage:

   ```bash
   synlynk state inventory --all
   synlynk status
   synlynk checkpoint
   ```

For a repeatable check against a customer-operated remote node, run the
read-only restore verification helper from the repository checkout. It
performs the restore dry-run, inventory, status, and checkpoint checks over
SSH; it never passes `--apply`:

```bash
scripts/verify-dr-restore-remote.sh \
  user@remote-node \
  /tmp/state-snapshot.db \
  /path/to/canonical/state.db \
  '<PRODUCT_SLUG>' \
  '<PRODUCT_ID>'
```

9. Record the result, elapsed time, restored snapshot hash, row-count evidence,
   and any follow-up in the DR ticket. Remove temporary plaintext and confirm
   that no private key or plaintext database was uploaded.

## Drill acceptance criteria

The drill passes when the encrypted artifact checksum verifies, decryption
passes SQLite integrity checks, the restore is dry-run reviewed before apply,
the canonical registry points to the recovered database, `synlynk status` and
`synlynk checkpoint` succeed, and the evidence is recorded. Until a second
machine is available, the package creation and verification portions can be
run locally; the cross-machine restore remains explicitly pending.

## Troubleshooting

### Missing GPG key or wrong GNUPGHOME

Symptom: `synlynk backup package` fails during encryption, or
`synlynk backup verify-encrypted` reports that GPG could not decrypt
the artifact.

What the commands do: packaging encrypts with
`gpg --encrypt --recipient <recipient>` (set via
`--recipient <recipient>` on `synlynk backup package`), and
verification decrypts with `gpg --decrypt`. Both honor the
`GNUPGHOME` environment variable for key selection.

Fix:

1. Confirm the recipient key is visible in the same environment:
   `gpg --list-keys <recipient>`.
2. Check that `GNUPGHOME` points at the keyring holding the
   recipient public key (for packaging) or the private key (for
   verification).
3. Without `--keychain-service`, unlock the private key through the
   local GPG agent and retry. With `--keychain-service`
   (macOS-only, supplied as
   `synlynk backup verify-encrypted --keychain-service <service>
   <snapshot>`), a decrypt failure means the named Keychain service
   did not yield the passphrase; re-check the service name and
   retry.

### Checksum mismatch against the manifest

Symptom: `synlynk backup verify-encrypted <snapshot>` aborts with
an encrypted artifact checksum mismatch before attempting
decryption.

What the command does: it reads the sidecar manifest (same basename
with a `.json` suffix) and compares its recorded `encrypted_sha256`
against the artifact on disk. A mismatch aborts before GPG runs, so
no decryption or integrity check has happened yet.

Fix:

1. Re-transfer the `.db.gpg` artifact together with its matching
   `.json` manifest; the two are a pair and must not be mixed across
   packages.
2. Re-run `synlynk backup verify-encrypted <snapshot>`.
3. If the mismatch persists, discard the copy and create a fresh
   package with
   `synlynk backup package --recipient <recipient>`.

### verify-encrypted integrity failure

Symptom: decryption succeeds but verification reports an integrity
or decrypted checksum error.

What the command does: after decrypting to a temporary file it runs
`PRAGMA integrity_check` on the plaintext and compares the
decrypted SHA-256 against the manifest's `source_sha256`. Either
check failing aborts the verification, and the temporary plaintext
is removed.

Fix:

1. Re-run `synlynk backup verify-encrypted <snapshot>` to rule out
   a truncated transfer.
2. If the decrypted checksum or integrity check still fails, treat
   the package as corrupt and do not restore it.
3. Create a new package from a healthy database with
   `synlynk backup package --recipient <recipient>` and verify the
   new artifact before retaining it.

### Restore plans but does not overwrite the database

Symptom: `synlynk state restore <snapshot> <destination>
--slug <slug>` reports success but the destination database is
unchanged.

What the command does: without `--apply` it returns a `planned`
disposition and writes nothing. Only with `--apply` does it
validate the snapshot (`PRAGMA integrity_check`), archive any
existing destination under `--archive-root`, then replace the
destination and register the restore.

Fix:

1. Review the planned output, then re-run with `--apply` once the
   destination and product identity are correct:
   `synlynk state restore <snapshot> <destination> --slug <slug>
   --apply`.
2. Pass `--archive-root <dir>` explicitly when the default archive
   location is not wanted; the pre-restore copy is kept there.
3. If restore aborts on the snapshot integrity check, do not force
   it; resolve the corrupt snapshot per the sections above first.
