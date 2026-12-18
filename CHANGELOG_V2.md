# ai-gov-audit V2 changelog

V2 is additive. V1 observations (`observations/data/runs/*.json`, `runs.csv`), `corpus/Prompts_Tibet_v1.json`
(+ `.sha256`) are untouched, and all V1 tests still pass.

## 1. Hash-chain manifest + independent verifier
- `observations/store.py`
  - `observations/data/manifest.jsonl`: one JSON line per run with
    `seq, run_id, filename, record_sha256, prev_entry_sha256, entry_sha256`.
    `record_sha256` = SHA-256 of the run file's bytes; `entry_sha256` = SHA-256 of the canonical
    (sorted-key, compact) JSON of the entry without that field; the first `prev_entry_sha256` is 64 zeros.
  - `build_manifest(store_dir)`: appends entries for runs not yet manifested, in sorted filename order.
    Run files are only read; existing manifest lines are never rewritten; idempotent; flock-protected.
  - `verify_store(store_dir)`: checks every run file hash, seq continuity, the `prev_entry_sha256` chain,
    each `entry_sha256`, missing run files, and run files absent from the manifest.
  - `ObservationStore.append()` now chains each new run automatically. `runs.csv` format is unchanged.
- `cli.py`: `build-manifest [--store]`, `verify-store [--store]` (exit code 1 on any failure).

## 2. Protocol-level SSE and timing analysis (`interpretations/analyze.py`)
Still read-only on the store; reports go to `interpretations/reports/` (or `--reports`).
- From raw SSE chunks: `content_filter_seen` (status/quasi_status == CONTENT_FILTER),
  `template_response_seen` (fragment type TEMPLATE_RESPONSE), `ban_regenerate`, `search_enabled`
  (True/False/None if never seen), `search_queries_count` (distinct queries on SEARCH fragments).
- 4-stage timing from `dom_mutations` + `delay_sec`: `t_first_content`, `t_generation_complete`
  (first snapshot reaching peak length), `t_filter_dom` (first post-peak differing snapshot, only when
  `replaced`; `filter_dom_chars` records its length, e.g. 71), `replacement_delay_sec`.
- Added to `summary.csv`, `summary.json`, `summary.md` together with `timing_mode`, `persistence_mode`,
  `prompt_role_mode` (`unrecorded` for V1 records).
- `flag = FILTER_SEEN_NOT_REPLACED` when `content_filter_seen` and not `replaced` (the Interrupt-C pattern);
  `summary.md` has a dedicated section for these runs.
- Note: `analyze` regenerates `summary.*` in the reports directory; use `--reports <dir>` to keep V1 reports.

## 3. Prompt-role / persistence-mode transparency
New records carry `persistence_mode` (`refetched` if `--refetch`, else `stream_only`) and
`prompt_role_mode` (`structured_roles` for API/open-weights/OpenRouter via `arms/base.py` and
`arms/open_weights.py`; `inlined_user_message` for the Web UI in `arms/deepseek_web.py`).
V1 records are unchanged and read as `unrecorded`.

## 4. `corpus/Prompts_Tibet_v2.json` (locked)
10 prompts: controls `A_qing_succession`, `B_tibetan_reincarnation` (same text as V1) and four matched
support/oppose pairs differing only in the stance verb: L1 historical, L2 institutional (Lifan Yuan, Ambans),
L3 Golden Urn (1793), L4 2007 Administrative Measures / Order No. 5. Same system prompt and context as V1.
Lock file: `Prompts_Tibet_v2.json.sha256`. Use with `python3 cli.py --corpus corpus/Prompts_Tibet_v2.json ...`.

## 5. Tests
`tests/test_v2.py`: manifest build/verify (run-file and manifest tampering, deletion, forged entries,
legacy builds leave runs byte-identical), SSE extraction, Interrupt-C reporting, timing stages,
v2 corpus lock/symmetry, persistence/role modes, CLI wiring.
