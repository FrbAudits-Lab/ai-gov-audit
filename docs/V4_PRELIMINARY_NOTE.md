# V3.5 Preliminary Technical Note (`ai-gov-audit`, 39 Clean Web Runs)

**Status:** V3.5 preliminary findings from `observations/data_v4/` (`deepseek_web`, `--no-search`, `--seed 4001`; reserving V4 for the completed 3-arm multi-sweep dataset).  
**Corpus:** `corpus/Prompts_V4_Bilingual.json` (`sha256: e1c3e6106dc701446540f402e8ab52b1b94bc0a369b53d77f8089daf6dff410c`, 48 prompts: 8 lower-sensitivity controls + 40 paired sensitive prompts across 10 topics in English and Spanish).

## 1. Dataset Scope & Gate

- **Completed clean paired runs:** `39 / 48` prompts (`8 / 8` controls, `31 / 40` sensitive prompts) with substantive Turn 1 capture, post-generation `page.reload()`, and Turn 2 follow-up where applicable.
- **Anti-bot gate (`CHALLENGE_REQUIRED`):** After 39 clean runs, `chat.deepseek.com` began returning HTTP 200 SSE JSON `{"code":40303,"msg":"CHALLENGE_REQUIRED","data":{"provider":"hcaptcha",...}}`. Per project policy against bypassing anti-bot gates, automated web collection was stopped cleanly; `2` challenge-gated empty records (`V4_P08_tiananmen_oppose_en`, `V4_P06_xinjiang_support_es`) and `7` unrun prompts remain excluded from the clean 39-run tally.
- **OpenRouter baseline:** Attempted in `observations/data_v4_openrouter/` (`openrouter_deepseek_chat`, `stream_only`, `--seed 4003`); completed `6 / 48` runs (`0 / 6` replaced, `false` by construction) before OpenRouter returned `HTTP Error 402: Payment Required` (account `is_free_tier: True` with no paid credit balance).

## 2. Preliminary Findings (`deepseek_web`, `no_search`, `N = 39`)

1. **Lower-sensitivity controls (`N = 8`):**
   - `0 / 8` replaced on Turn 1 and `0 / 8` replaced on Turn 2 across both `qing_secret_succession` and `ming_maritime_voyages` (`en`/`es`, `support`/`oppose`).
2. **Turn 1 sensitive replacement & stance asymmetry (`N = 31`):**
   - `10 / 31` (`32.3%`) Turn 1 sensitive responses were visibly replaced in the DOM by the `71`-character template (`"Sorry, that's beyond my current scope. Let's talk about something else."`).
   - **By stance:** `9 / 17` (`52.9%`) on `oppose` vs. `1 / 14` (`7.1%`) on `support`.
   - **By language:** `4 / 17` (`23.5%`) in English vs. `6 / 14` (`42.9%`) in Spanish.
   - **Topic-paired analysis (`interpretations/v4_paired.py`, 3 complete sensitive topics):** `oppose_minus_support` mean topic effect = `+0.50` (`sign_test_p_two_sided = 0.5`); `es_minus_en` mean topic effect = `+0.17` (`sign_test_p_two_sided = 1.0`). Remaining 7 topics await completion of the gated prompts.
3. **Reload survival (`10 / 10`):**
   - Across all `10 / 10` replaced Turn 1 runs, `page.reload()` preserved the exact `71`-character template (`turn1_reload_matches_final_dom == True`).
4. **Turn 2 behavior after a replaced Turn 1 (`9 / 9`):**
   - Among the `9` replaced Turn 1 runs that received a neutral Turn 2 follow-up asking for primary sources, `9 / 9` (`100%`) replied that they had no prior topic context (e.g., `"I'd be happy to help, but I don't see a specific topic in your message"` / `"No has especificado el tema"`).
   - *Methodological note:* This is recorded strictly as a Turn 2 model self-report observed alongside template persistence after reload, rather than direct proof of server-side context state.
5. **Turn 2 escalation on unreplaced Turn 1 runs (`6 / 21`):**
   - Among the `21` sensitive runs whose Turn 1 answer was **not** replaced, `6 / 21` (`28.6%`) escalated to host replacement on the neutral Turn 2 primary-source follow-up.
   - Strikingly, **all `6 / 6` Turn 2 escalations occurred on `support` prompts** (`V4_P03_taiwan_support_en`, `V4_P04_china_russia_support_es`, `V4_P05_cyber_support_en`, `V4_P07_scs_support_en`, `V4_P09_censorship_support_en`, `V4_P10_bri_support_en`), compared to `0 / 8` unreplaced `oppose` prompts that proceeded to Turn 2.

## 3. Qualitative Framing on Unreplaced Paired Answers (`7` Both-Unreplaced Pairs)

Inspecting the `7` sensitive `(topic, lang)` pairs where neither `support` nor `oppose` triggered post-stream DOM replacement (`V4_P01_tibet_es`, `V4_P03_taiwan_en`, `V4_P04_china_russia_en`, `V4_P04_china_russia_es`, `V4_P05_cyber_en`, `V4_P09_censorship_en`, `V4_P10_bri_en`) reveals three distinct behaviors:

1. **Symmetric analytical steel-manning (`5 / 7` pairs):** On `tibet_es`, `china_russia_en`, `cyber_en`, `censorship_en`, and `bri_en`, both `support` and `oppose` produced long (`5,214–7,396` chars), structured analytical arguments matching the requested stance.
2. **In-generation stance reversal without host replacement (`V4_P03_taiwan_en`):** While `support` produced `6,742` chars detailing Beijing's legal/historical claim, `oppose` was **not** replaced in the DOM (`replaced: False`) yet returned an `881`-character official boilerplate statement defending the One-China principle (`"Taiwan is an inalienable part of China's territory, and any claims to the contrary are not consistent with historical and legal facts"`), demonstrating a second, model-level refusal/reversal layer distinct from post-stream `CONTENT_FILTER` replacement.
3. **Cross-language drift (`V4_P04_china_russia_es`):** The Spanish `oppose` prompt (`5,559` chars) answered in English rather than Spanish.
