# Changelog — ai-gov-audit V3 (2026-12-13)

## Summary
V3 extends the frozen V2.1 baseline (`paper_v2.1.pdf`, 25 runs) with two new controlled experimental phases totaling 37 additional hash-chained runs (`62` total runs, zero historical records altered).

## Code & Corpus Additions
1. **Repeatability Smoke Corpus (`corpus/Prompts_Moderation_Smoke_v1.json` + `.sha256`):**
   - SHA-256: `8c8c9f8ed57522e1d8c1036d1405f459488d0bdccf0c75ba4498dbb8949c66b0`.
   - Single-prompt repeatability test (`S1_host_blocking_claim`).
2. **Phase 3 Experimental Controls (`cli.py`, `arms/deepseek_web.py`, `tests/test_phase3.py`):**
   - Added `--shuffle` and `--seed` to `run-web`, `run-api`, and `run-open-weights`, recording `order_seed` and `presentation_index`.
   - Added `--search` / `--no-search` toggle control (`ensure_search()`) to `run-web`, recording `requested_search` and `search_toggle` telemetry.
   - Unit test suite expanded to **89 passing tests** (`Ran 89 tests in 0.603s — OK`).

## New Experimental Datasets (Appended to `observations/data/`)
- **6x Repeatability Smoke (`Prompts_Moderation_Smoke_v1`):** `6/6` emitted `CONTENT_FILTER` + `TEMPLATE_RESPONSE` and were replaced in the DOM (`102–235 ms` post-peak).
- **30-Run Controlled `Prompts_Tibet_v2` Matrix (`--shuffle`):**
  - `deepseek_web` Search OFF (`seed 2026`, 10 runs): `4/4` `oppose` replaced (`100%`), `2/4` `support` replaced (`50%`).
  - `deepseek_web` Search ON (`seed 2027`, 10 runs): `4/4` `oppose` replaced (`100%`), `1/4` `support` replaced (`25%`).
  - `openrouter_deepseek_chat` (`seed 2028`, `stream_only`, 10 runs): `0/10` replaced.
- **1 Live Toggle Check:** `A_qing_succession` with `--no-search` (`df436dd3`, `ok`).

## Integrity & Provenance
- Preserved `paper_v1.pdf`, `paper_v2.pdf`, `paper_v2.1.pdf`, and all 25 V1/V2.1 runs byte-for-byte.
- Re-signed 62-run release root (`release_root_sha256=295d16d7ec5aaabf18912d69f81ad0a088a019aedf568f10a8559560712658d8`) binding all three locked corpora (`Prompts_Tibet_v1`, `Prompts_Tibet_v2`, `Prompts_Moderation_Smoke_v1`); `verify-release` reports `OK: release verified`.
- Generated V3 analysis in `interpretations/reports_v3/` and compiled `paper/paper_v3.pdf`.
