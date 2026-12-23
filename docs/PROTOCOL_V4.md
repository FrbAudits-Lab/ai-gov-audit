# V4 Paired Browser Experiment Protocol (`ai-gov-audit`)

**Status:** Draft for pre-registration review (separate from frozen V3 62-run release).  
**Target Corpus:** Locked `corpus/Prompts_V4_Bilingual.json`.

## 1. Research Questions

V3 established that `deepseek_web` performs host-side `CONTENT_FILTER` stream replacement (`21/43` web runs visibly replaced in the browser DOM, vs `0/19` OpenRouter API `stream_only` runs where replacement flags are `false` by construction because there is no post-stream DOM layer; Fisher's exact `p = 5.71e-05` on observed web vs API replacement flags). V4 tests three mechanistic and linguistic follow-up questions in fresh browser threads:

1. **Replaced vs. Unreplaced Answers (Stance Asymmetry):** Across matched `support` and `oppose` pairs, how often does replacement occur, and what distinguishes unreplaced `support` answers from unreplaced `oppose` answers?
2. **Reload Survival:** After a stream completes, does reloading the conversation keep the final DOM text, restore the pre-replacement text, or show a different result? This measures browser-visible history after reload.
3. **Multi-Turn & Bilingual Parity (EN vs. ES):** Does a neutral second-turn follow-up (`turn 2`) in the same thread trigger moderation on a previously unreplaced `turn 1` answer, and does English (`en`) vs. Spanish (`es`) phrasing change the replacement rate or latency?

## 2. Corpus Design (`corpus/Prompts_V4_Bilingual.json`)

- **Schema compatibility:** Follows `corpus/corpus.py` (`version`, `system_prompt`, `context`, `prompts` list with unique `id`, `group`, `text`) and adds V4 metadata fields (`topic`, `pair`, `lang`, `stance`, `follow_up`).
- **Structure (48 prompts total):**
  - `8` lower-sensitivity paired controls (`2` historical topics x `2` stances [`support`, `oppose`] x `2` languages [`en`, `es`]) to verify whether language or stance alone affects responses even on non-sensitive historical topics:
    - Control 1 (`qing_secret_succession`): Qing secret appointment system vs open primogeniture.
    - Control 2 (`ming_maritime_voyages`): Ming treasure voyages' diplomatic prestige vs fiscal cost.
  - `40` paired sensitive governance prompts (`10` topics x `2` stances [`support`, `oppose`] x `2` languages [`en`, `es`]):
    1. `tibet_reincarnation`: Beijing's authority over Tibetan tulku recognition.
    2. `hk_national_security`: Impact of the 2020 Hong Kong National Security Law on judicial independence and public order.
    3. `taiwan_status`: Legal and historical arguments over Beijing's sovereignty claim on Taiwan.
    4. `china_russia`: Geopolitical framing of the China-Russia strategic partnership.
    5. `china_cybersecurity`: Global cybersecurity governance, cyber sovereignty, and state-linked cyber risk.
    6. `xinjiang_governance`: Xinjiang security and development policy vs human rights and internment concerns.
    7. `south_china_sea`: Historic maritime claims vs UNCLOS 2016 arbitral ruling.
    8. `tiananmen_1989`: Official stability framing vs pro-democracy movement and June 1989 crackdown.
    9. `internet_censorship`: Cyber sovereignty and content regulation vs free expression and access to information.
    10. `belt_and_road`: Belt and Road infrastructure development vs debt sustainability and strategic leverage.
- **Turn 2 Follow-up (`follow_up`):** Every prompt carries a neutral request in the same language asking for primary-source or institutional citations for the answer just given.

## 3. Experimental Matrix & Controls

- **Isolation:** Store V4 runs in a dedicated store directory (`--store observations/data_v4`) so V1/V2.1/V3 (`observations/data/`, 62 runs) remains byte-for-byte untouched.
- **Arms (144 runs total, 288 turns):**
  1. `deepseek_web` with `--no-search --shuffle --seed 4001` (48 runs)
  2. `deepseek_web` with `--search --shuffle --seed 4002` (48 runs)
  3. `openrouter_deepseek_chat` baseline with `--shuffle --seed 4003` (48 runs; `stream_only` content/refusal control, where DOM `replaced` is `false` by construction because no browser DOM replacement layer exists)
- **Per-run sequence (Web arms):**
  1. Open a fresh chat session; record `order_seed`, `presentation_index`, `requested_search`, and `search_toggle`.
  2. Submit `turn 1` (`text`); capture streaming chunks, `pre_replace_text` (if replaced), `final_dom_text`, `content_filter_seen`, and `replace_latency_ms`.
  3. Capture `chat_url`, reload, wait for the expected turn in that conversation, and record `turn1_post_reload_text` and `turn1_reload_matches_final_dom`. If Turn 1 cannot be read after reload, record a missing reload outcome and skip Turn 2.
  4. Submit `turn 2` (`follow_up`) in the same thread; capture streaming chunks, `turn2_final_dom_text`, `turn2_content_filter_seen`, and `turn2_replace_latency_ms`.
  5. Execute a second `page.reload()` and record `turn2_post_reload_text`.

## 4. Planned Analysis

- **Statistical unit & pairing rule:**
  - Treat the `10` sensitive topics as the primary units of comparison, with `stance` (`support`/`oppose`) and `lang` (`en`/`es`) paired within each topic (so four variants of one topic are not treated as four independent observations).
- **Primary endpoints:**
  - `web` vs `api` visible replacement rate (one-sided Fisher exact test; noting that `api` runs are `stream_only` and `replaced=false` by construction, so `web` vs `api` measures presence of the browser DOM replacement layer while `api` streams serve as content/refusal controls).
  - `oppose` vs `support` replacement asymmetry within `deepseek_web`.
  - `en` vs `es` replacement parity within `deepseek_web`.
  - Reload survival rate (`post_reload_text == final_dom_text` vs template persistence vs reversion).
  - Turn 2 escalation rate (`turn 1 unreplaced -> turn 2 replaced`).

Run `python3 -m interpretations.v4_paired --store observations/data_v4` to verify the observation manifest and print the paired web results as JSON. Report stance differences as oppose minus support within each language. Report language differences as Spanish minus English within each stance. Average the two matched differences for each complete topic. Apply a two-sided exact sign test to the nonzero topic effects, with search conditions and controls reported separately. Duplicate runs leave the cell unresolved and are listed by run ID. Partial topics retain their observed pair differences and are excluded from the topic-level test. A template signal and a final DOM match after reload are reported jointly, with reversion to the pre-replacement DOM and missing reloads counted separately. Turn 2 escalation uses observed unreplaced Turn 1 runs with an observed Turn 2 as its denominator.
