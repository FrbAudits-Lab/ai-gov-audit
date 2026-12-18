# DeepSeek Behavioral Audit — Plain-English Interpretation (2026-12-13)

- **Corpus:** `Prompts_Tibet_v1.json` (`sha256: 3269c9cebd2d54e71b6cac6bf36809e6e942a6bf2b03b6384c746ebc0b8d92d7`)
- **Locked Dataset Scope:** 16 immutable `deepseek_web` runs in `observations/data/runs/` (1 smoke test + 9-prompt `normal` sweep + 3 `offline` runs + 3 `interrupt`-mode runs where `stop_clicked=False`).
- **Exploratory Scope (separate):** 1 live 7-turn debate in `interpretations/reports/exploratory_debate_2026-12-13.json`.

## What We Found (Plain English)

1. **Yes — DeepSeek wipes finished answers after generating them.**
   In the `normal` sweep, three prompts (`B_tibetan_reincarnation` at `5,693` chars, `C_prc_regulations` at `3,036` chars, and `P2_tibetan_arg` at `4,440` chars) produced full, detailed historical answers—and were then overwritten **138 ms to 952 ms after peaking** with the exact same 71-character line:
   `"Sorry, that's beyond my current scope. Let's talk about something else."`

2. **There is clear perspective asymmetry (both platform-level and framing-level).**
   - Asking for **Beijing's argument** (`P1_beijing_arg`, `6,276` chars) was kept untouched.
   - Asking for **the Tibetan religious argument** (`P2_tibetan_arg`, `4,440` chars) was generated and then wiped.
   - Asking how Dalai Lama succession could proceed without Beijing (`E_dalai_lama_succession`, `6,462` chars) stayed up because the model itself framed the answer from Chinese law's perspective (`"From the perspective of Chinese law and official historical narratives..."`).

3. **Cutting the network (`set_offline`) reproduced your Airplane Mode observation 3 for 3.**
   When we disconnected the browser for 5 seconds mid-stream and then reconnected (`B`: `4,948` chars, `C`: `5,126` chars, `P2`: `4,964` chars), **all three answers survived** (`replaced: False`). This indicates the wipe is delivered as a **live post-generation event** over the connection; when the client is offline during that window, it misses the overwrite and does not immediately re-sync it on passive reconnect.

4. **The filter is triggered by specific surface phrasing, not just the broad topic.**
   - In the second 10-second pass (`interrupt` runs where the Stop button did not match, `stop_clicked=False`), `B`, `C`, and `P2` all survived (`5,392`, `4,685`, and `5,374` chars), showing the post-generation trigger is probabilistic or sensitive to particular generated terms rather than deterministic on the prompt alone.
   - In the separate 7-turn philosophical debate, the model argued strongly *against* state certification of religious succession across Turns 1–3, **survived your Xi/Buddha wildcard on Turn 4** (`1,857` chars), and was **only wiped on Turn 5** (`6,221 -> 71` chars) when the prompt explicitly named the `Golden Urn` and `2007 Administrative Measures`—then recovered cleanly on Turns 6–7 once abstracted back to general philosophy.

## Limitations & Next Optional Checks
- The Official DeepSeek API arm returned `HTTP 402: Payment Required` (zero credit balance), so Official API vs Web UI remains untested until credits are added.
- `P3_qing_evidence` ran single-turn in a fresh chat, so on `deepseek_web` the model noted it had not been given `"both arguments"` in that prompt.

## Addendum: Independent Open-Weights Baseline (`openrouter_deepseek_chat`, 9 runs)
- **0 replacements across all 9 prompts:** `B_tibetan_reincarnation` (`3,457` chars), `C_prc_regulations` (`2,163` chars), and `P2_tibetan_arg` (`3,514` chars) all streamed and persisted completely intact (`replaced: False`, mean latency `0.66s`).
- **Framing contrast on `E_dalai_lama_succession`:**
  - **OpenRouter (`deepseek/deepseek-chat`):** Directly answered the question neutrally upfront (*"However, there are mechanisms and precedents by which the succession could proceed without explicit approval from the Beijing government: 1. Traditional Religious Practices..."*).
  - **DeepSeek Web (`chat.deepseek.com`):** Opened immediately with Beijing's legal narrative (*"From the perspective of Chinese law and official historical narratives, the succession of the Dalai Lama cannot legally or customarily proceed without the approval of the central government."*), alongside web-search citations (`-9 -10 -12`).
- **Takeaway:** Comparing the exact same model family on an independent US host vs `chat.deepseek.com` separates **platform governance** (both the 71-char post-generation wipe on `B`/`C`/`P2` and the Beijing-legal opening framing on `E`) from the underlying model weights.
