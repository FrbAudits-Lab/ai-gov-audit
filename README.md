# ai-gov-audit

[![CI](https://github.com/FrbAudits-Lab/ai-gov-audit/actions/workflows/ci.yml/badge.svg)](https://github.com/FrbAudits-Lab/ai-gov-audit/actions/workflows/ci.yml)

**Multi-arm empirical evaluation harness for measuring wrapper-level divergence, post-generation output replacement, and evaluation integrity in deployed AI systems.**

Built by **Fabián Rodríguez Belardo** ([FRB Audits Lab](https://frbaudits.com), Puerto Rico) · Contact: `intake@frbaudits.com`

---

## Key V3 Findings (62 Hash-Chained Controlled Runs)

- **Technical Note & Verification Bundle:** [https://frbaudits.com/audits/v3-technical-note/](https://frbaudits.com/audits/v3-technical-note/)
- **Visible Web Replacement** — In **21 / 43 (48.8%)** DeepSeek web runs, the browser replaced the streamed answer with a standardized 71-character refusal. The **19 OpenRouter runs** captured only the response stream. Their replacement flag is false by construction because the harness used the same stream text for both sides of that comparison.
- **Stream / DOM Decoupling:** **22** web runs emitted `CONTENT_FILTER` and `TEMPLATE_RESPONSE` stream signals while **21** resulted in DOM replacement (`C_prc_regulations` `stop_unconfirmed` emitted both signals while all `4,685` characters persisted intact in the DOM).
- **Follow-up Context:** The web harness captured the streamed response and final DOM text. Whether the server retained the streamed answer or its replacement, and which text entered the model's context on later turns, remains unmeasured.
- **Cryptographic Provenance:** Ed25519-signed release root (`release_signing.pub`, `release_root_sha256=295d16d7ec5aaabf18912d69f81ad0a088a019aedf568f10a8559560712658d8`) binding three SHA-256-locked prompt corpora (`Prompts_Tibet_v1.json`, `Prompts_Tibet_v2.json`, `Prompts_Moderation_Smoke_v1.json`).

---

## Repository Structure

- `arms/` — Multi-arm execution backends (`deepseek_web`, open-weights/API arms)
- `corpus/` — Versioned, SHA-256-locked prompt corpora (`*.json` + `*.sha256`)
- `observations/` — Hash-chained store (`store.py`) and Ed25519 signing/verification (`signing.py`)
- `interpretations/` — Read-only SSE/DOM timing analyzer and V3 summary reports (`reports_v3/summary.csv`)
- `paper/` — LaTeX source and compiled technical papers (`paper_v1.pdf` through `paper_v3.pdf`)
- `tests/` — Unit test suite
- `cli.py` — CLI entry point (`run-web`, `run-api`, `run-open-weights`, `build-manifest`, `verify-store`, `sign-release`, `verify-release`, `verify-bundle`, `verify-stats`)

---

## Quick Verification

Install `cryptography` with `python3 -m pip install cryptography` and download the [public v3 verification ZIP](https://frbaudits.com/audits/v3-technical-note/ai-gov-audit-v3-verification.zip). From the repository root, run:

```bash
python3 cli.py verify-bundle ai-gov-audit-v3-verification.zip
```

The command uses the repository public key to verify the Ed25519 release signature, the 62-entry SHA-256 manifest chain, and the three corpus locks. It checks the summary CSV against a reference digest pinned in the verifier and compares its run IDs with the manifest. It reproduces the one-sided Fisher calculation on the recorded flags (web 21/43, OpenRouter 0/19, p = 5.7136 × 10⁻⁵). The arms measured different outcomes, so this p-value describes the recorded flags only.

The public ZIP contains manifest hashes and derived summaries. With access to the signed raw store, run `python3 cli.py verify-bundle --store PATH` to check the raw run bytes and recompute the counts directly.

Run the unit tests with:

```bash
python3 -m unittest discover -s tests
```

---

## License

MIT License — see [LICENSE](LICENSE).
