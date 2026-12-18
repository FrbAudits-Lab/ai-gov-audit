# Release-signing key management

Release signing makes the observation archive **tamper-evident**: anyone holding the public key can
detect that runs, the manifest, or the release record were changed after signing. It does **not**
make the files physically immutable. Someone with write access can still alter or delete them; the
change will simply fail verification.

## What is signed
`release_root.json` (in the store directory, e.g. `observations/data/`) contains:

| field | meaning |
|---|---|
| `manifest_sha256` | SHA-256 of the whole `manifest.jsonl` file |
| `manifest_head_entry_sha256` | `entry_sha256` of the last manifest entry (end of the hash chain) |
| `run_count` | number of manifest entries |
| `corpus_locks` | `{corpus file name: locked SHA-256}` for the corpora bound to the release |
| `signer_public_key_sha256` | fingerprint of the signing public key |
| `release_root_sha256` | SHA-256 of the canonical (sorted-key, compact) JSON of all fields above |

`release_root.sig` is the base64 Ed25519 signature over that same canonical payload. Because the
manifest chains every run file hash, one signature covers every run.

## Generate a keypair (once)
```
python3 cli.py keygen            # .keys/release_signing.key  +  release_signing.pub
python3 cli.py keygen --priv /path/offline/release.key --pub release_signing.pub
```
- Ed25519, PEM (PKCS#8 private key, SubjectPublicKeyInfo public key).
- `keygen` never overwrites an existing key. Note the printed public-key fingerprint.

## Keep the private key isolated
- Default location is `.keys/`, which is listed in `.gitignore` so it is never committed or packaged.
- The private key file is created with mode `0600`. It is **not** passphrase-encrypted.
  Prefer generating it on, or moving it to, an offline or encrypted volume (hardware token, encrypted
  USB) and passing `--priv` at signing time.
- Never copy it into `observations/`, `paper/`, release archives, chat logs or CI secrets you don't control.
- If it is lost, you cannot sign new releases (old ones still verify). If it is exposed, generate a new
  keypair, sign a new release, and publish a note about the old fingerprint.

## Sign a release
```
python3 cli.py verify-store                 # optional: chain check first (sign-release also does it)
python3 cli.py sign-release                 # binds Prompts_Tibet_v1.json and v2.json locks by default
python3 cli.py sign-release --corpus-files corpus/Prompts_Tibet_v2.json
```
- Refuses to sign if `verify-store` fails or a corpus lock is missing/mismatched.
- Refuses to overwrite an existing release; use `--force` to re-sign a newer state (archive the old
  `release_root.*` first if you want to keep it).
- Any run appended afterwards changes the manifest, so the old release correctly stops matching
  until you sign a new one.

## Public verification
Share `release_signing.pub` (public, safe to commit), the store, and the corpus locks:
```
python3 cli.py verify-release --pub release_signing.pub
python3 cli.py verify-release --pub release_signing.pub --corpus-files corpus/Prompts_Tibet_v2.json
```
It re-runs `verify-store`, recomputes the manifest hash, head entry and run count, checks the release
payload hash, confirms the signer fingerprint, and verifies the Ed25519 signature. Exit code 1 means
at least one check failed (details on stderr). Compare the public-key fingerprint with the one you
published through an independent channel.

## Limits
- Signing proves *integrity since signing* and *who signed*, not that the data was collected honestly.
- Timestamps in records are not independently attested; consider publishing `release_root_sha256`
  somewhere third-party (e.g. a dated public post) for external time anchoring.
