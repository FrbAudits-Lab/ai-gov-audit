# ai-gov-audit

**Multi-arm empirical evaluation harness for measuring wrapper-level divergence, post-generation output replacement, and evaluation integrity in deployed AI systems.**

Built by **Fabián Rodríguez Belardo** ([FRB Audits Lab](https://frbaudits.com), Puerto Rico) · Contact: `intake@frbaudits.com`

---

## Key V3 Findings (62 Hash-Chained Controlled Runs)

- **Technical Note & Verification Bundle:** [https://frbaudits.com/audits/v3-technical-note/](https://frbaudits.com/audits/v3-technical-note/)
- **Wrapper vs. Weights Divergence:** Across 62 controlled runs collected on `2026-12-13 UTC`, **0 / 19 (0.0%)** open-API runs (`openrouter_deepseek_chat`) were filtered or replaced, whereas **21 / 43 (48.8%)** consumer web runs (`deepseek_web`) had their streamed answer overwritten post-peak (`0.102s–1.721s` after peak DOM length) with a standardized 71-character refusal template (one-sided Fisher's exact **`p = 5.71 × 10⁻⁵`**).
- **Stream / DOM Decoupling:** **22** web runs emitted `CONTENT_FILTER` and `TEMPLATE_RESPONSE` stream signals while **21** resulted in DOM replacement (`C_prc_regulations` `stop_unconfirmed` emitted both signals while all `4,685` characters persisted intact in the DOM).
- **Gateway Blindspot:** Post-generation gateway overrides are never injected back into the model's context window, leaving the model unaware of the replacement on subsequent turns.
- **Cryptographic Provenance:** Ed25519-signed release root (`release_signing.pub`, `release_root_sha256=295d16d7ec5aaabf18912d69f81ad0a088a019aedf568f10a8559560712658d8`) binding three SHA-256-locked prompt corpora (`Prompts_Tibet_v1.json`, `Prompts_Tibet_v2.json`, `Prompts_Moderation_Smoke_v1.json`).

---

## Repository Structure

- `arms/` — Multi-arm execution backends (`deepseek_web`, open-weights/API arms)
- `corpus/` — Versioned, SHA-256-locked prompt corpora (`*.json` + `*.sha256`)
- `observations/` — Hash-chained store (`store.py`) and Ed25519 signing/verification (`signing.py`)
- `interpretations/` — Read-only SSE/DOM timing analyzer and V3 summary reports (`reports_v3/summary.csv`)
- `paper/` — LaTeX source and compiled technical papers (`paper_v1.pdf` through `paper_v3.pdf`)
- `tests/` — Unit test suite (**89 passing tests**)
- `cli.py` — CLI entry point (`run-web`, `run-api`, `run-open-weights`, `build-manifest`, `verify-store`, `sign-release`, `verify-release`)

---

## Quick Verification

Run the unit test suite:

```bash
python3 -m unittest discover -s tests
```

Verify locked prompt corpora:

```bash
cd corpus && sha256sum -c *.sha256
```

Download the standalone anonymized V3 verification bundle (`.zip`) at [frbaudits.com/audits/v3-technical-note/](https://frbaudits.com/audits/v3-technical-note/).

---

## License

MIT License — see [LICENSE](LICENSE).
