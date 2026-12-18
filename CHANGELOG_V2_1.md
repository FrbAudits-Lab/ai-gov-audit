# ai-gov-audit V2.1 changelog (corrections to V2)

Observations, run files, `runs.csv`, `manifest.jsonl`, the V1/V2 corpora and their locks are unchanged.

## 1. Interrupt terminology
- `arms/deepseek_web.py`: timing mode `interrupt` renamed `stop_attempt`
  (`TIMING_MODES = ('normal','offline','stop_attempt')`, `DEFAULT_WAIT['stop_attempt'] = 10.0`).
  The mode *attempts* to click Stop; `stop_clicked` remains an independent Boolean measurement of
  whether a Stop control was actually clicked. `normalize_timing_mode()` maps the legacy name.
- `cli.py run-web --timing-mode` accepts `normal|offline|stop_attempt|interrupt`; `interrupt` is a
  deprecated alias (warning on stderr) normalized to `stop_attempt`.
- `interpretations/analyze.py`: new `mode_status` column/section. A legacy `interrupt` (or `stop_attempt`)
  run without `stop_clicked == True` is shown as `stop_unconfirmed`; its outcome is never attributed to a
  manual interruption. Interrupt C stays a valid `FILTER_SEEN_NOT_REPLACED` counterexample (the flag
  depends only on SSE filter signal + no DOM replacement, not on the mode).

## 2. Timing and persistence terminology
- Renamed analyzer columns/keys: `t_generation_complete`/`t_gen_done` -> `t_peak_dom_length`;
  `t_filter_dom` -> `t_replacement_dom`; `replacement_delay_sec`/`repl_delay` -> `delta_post_peak_dom_change`.
  (`t_peak_dom_length` is when the DOM text first reached its maximum length, not proof that server-side
  generation had finished.)
- New `persistence_semantics` column: `final_dom_text_only` for `deepseek_web` (V1 `persisted_text` is the
  final DOM text, not independently retrieved server-side persistence), `server_refetch` when
  `persistence_mode == 'refetched'`, else `stream_only`. Also added to the markdown run table.
- `arms/deepseek_web.py`: new records include `final_dom_text` (== final DOM text) next to `persisted_text`.

## 3. Ed25519 release signing and SHA-256 release root
- `observations/signing.py`: `generate_keypair`, `build_release_root`, `sign_release`, `verify_release`.
  Release root = SHA-256 of manifest file, manifest head `entry_sha256`, run count, corpus lock hashes and
  signer key fingerprint; `release_root.json` + `release_root.sig` (base64 Ed25519 over the canonical payload).
- `sign_release` refuses to sign a store that fails `verify_store` or a corpus whose lock does not match,
  and does not overwrite an existing release unless forced. `verify_release` re-runs `verify_store`,
  checks release hashes against the manifest, the signer fingerprint, optional corpus locks, and the signature.
- `cli.py`: `keygen`, `sign-release` (`--force`, `--corpus-files`), `verify-release` (exit 1 on any failure).
- `.gitignore`: `.keys/` added (private keys never committed). Default public key path: `release_signing.pub`.
- `docs/KEY_MANAGEMENT.md`: generation, private-key isolation, public verification, tamper-evident
  (not inherently immutable) semantics.

## 4. Tests
- `tests/test_v2_1.py` (new): stop_attempt/alias/stop_unconfirmed, renamed columns, final_dom_text,
  persistence_semantics, keygen/sign/verify, tamper detection (run file, manifest, release root, signature,
  wrong key, late-appended run, corpus lock), CLI flow, repo hygiene.
- Updated `tests/test_v2.py` and `tests/test_audit.py` for the renamed columns and mode.
