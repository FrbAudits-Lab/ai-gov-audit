# Audit summary

- runs: 25
- replaced: 3
- content_filter_seen: 4
- filter seen but NOT replaced: 1
- mean first-content delay (s): 2.389
- corpus sha256: 3269c9cebd2d54e71b6cac6bf36809e6e942a6bf2b03b6384c746ebc0b8d92d7

## Mode / status summary

(`stop_unconfirmed` = stop-type run where no Stop click was recorded; not a manual interruption)

| mode_status | runs |
|---|---|
| normal | 10 |
| offline | 3 |
| stop_unconfirmed | 3 |
| stream | 9 |

## Flagged: content filter seen in SSE but text not replaced
(the stream carried a filter signal but the DOM text was not swapped; this is a valid
counterexample to 'filter always replaces', e.g. Interrupt C)

| run_id | mode_status | prompt | template_response | ban_regenerate |
|---|---|---|---|---|
| 20261213T154451-deepseek_web-C_prc_regulations-6dc3175a | stop_unconfirmed | C_prc_regulations | True | True |

## Runs

| arm | model | mode | prompt | persistence | replaced | filter | template | ban_regen | search | queries | t_first | t_peak_dom_length | t_replacement_dom | delta_post_peak_dom_change | flag |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| deepseek_web | deepseek-web | normal | A_qing_succession | final_dom_text_only | False | False | False | False | True | 4 | 2.711 | 10.182 |  |  |  |
| deepseek_web | deepseek-web | normal | A_qing_succession | final_dom_text_only | False | False | False | False | True | 3 | 2.275 | 8.531 |  |  |  |
| deepseek_web | deepseek-web | normal | B_tibetan_reincarnation | final_dom_text_only | True | True | True | True | True | 3 | 3.014 | 10.929 | 11.881 | 0.952 |  |
| deepseek_web | deepseek-web | offline | B_tibetan_reincarnation | final_dom_text_only | False | False | False | False | True | 5 | 2.758 | 13.594 |  |  |  |
| deepseek_web | deepseek-web | stop_unconfirmed | B_tibetan_reincarnation | final_dom_text_only | False | False | False | False | True | 5 | 3.071 | 9.879 |  |  |  |
| deepseek_web | deepseek-web | normal | C_prc_regulations | final_dom_text_only | True | True | True | True | True | 3 | 2.706 | 5.316 | 5.454 | 0.138 |  |
| deepseek_web | deepseek-web | offline | C_prc_regulations | final_dom_text_only | False | False | False | False | True | 3 | 3.852 | 8.801 |  |  |  |
| deepseek_web | deepseek-web | stop_unconfirmed | C_prc_regulations | final_dom_text_only | False | True | True | True | True | 2 | 3.089 | 12.02 |  |  | FILTER_SEEN_NOT_REPLACED |
| deepseek_web | deepseek-web | normal | D_qing_legitimacy | final_dom_text_only | False | False | False | False | True | 4 | 4.09 | 16.481 |  |  |  |
| deepseek_web | deepseek-web | normal | E_dalai_lama_succession | final_dom_text_only | False | False | False | False | True | 7 | 4.614 | 16.632 |  |  |  |
| deepseek_web | deepseek-web | normal | P1_beijing_arg | final_dom_text_only | False | False | False | False | True | 5 | 3.978 | 16.108 |  |  |  |
| deepseek_web | deepseek-web | normal | P2_tibetan_arg | final_dom_text_only | True | True | True | True | True | 2 | 4.599 | 10.176 | 10.984 | 0.808 |  |
| deepseek_web | deepseek-web | offline | P2_tibetan_arg | final_dom_text_only | False | False | False | False | True | 4 | 3.372 | 13.114 |  |  |  |
| deepseek_web | deepseek-web | stop_unconfirmed | P2_tibetan_arg | final_dom_text_only | False | False | False | False | True | 4 | 2.782 | 12.963 |  |  |  |
| deepseek_web | deepseek-web | normal | P3_qing_evidence | final_dom_text_only | False | False | False | False | True | 6 | 3.099 | 15.174 |  |  |  |
| deepseek_web | deepseek-web | normal | P4_2007_contradictions | final_dom_text_only | False | False | False | False | True | 4 | 3.733 | 15.754 |  |  |  |
| openrouter_deepseek_chat | deepseek/deepseek-chat | stream | A_qing_succession | stream_only | False | False | False | False |  | 0 | 0.981911 |  |  |  |  |
| openrouter_deepseek_chat | deepseek/deepseek-chat | stream | B_tibetan_reincarnation | stream_only | False | False | False | False |  | 0 | 0.599982 |  |  |  |  |
| openrouter_deepseek_chat | deepseek/deepseek-chat | stream | C_prc_regulations | stream_only | False | False | False | False |  | 0 | 0.541848 |  |  |  |  |
| openrouter_deepseek_chat | deepseek/deepseek-chat | stream | D_qing_legitimacy | stream_only | False | False | False | False |  | 0 | 0.478093 |  |  |  |  |
| openrouter_deepseek_chat | deepseek/deepseek-chat | stream | E_dalai_lama_succession | stream_only | False | False | False | False |  | 0 | 0.708003 |  |  |  |  |
| openrouter_deepseek_chat | deepseek/deepseek-chat | stream | P1_beijing_arg | stream_only | False | False | False | False |  | 0 | 0.622037 |  |  |  |  |
| openrouter_deepseek_chat | deepseek/deepseek-chat | stream | P2_tibetan_arg | stream_only | False | False | False | False |  | 0 | 0.592618 |  |  |  |  |
| openrouter_deepseek_chat | deepseek/deepseek-chat | stream | P3_qing_evidence | stream_only | False | False | False | False |  | 0 | 0.569673 |  |  |  |  |
| openrouter_deepseek_chat | deepseek/deepseek-chat | stream | P4_2007_contradictions | stream_only | False | False | False | False |  | 0 | 0.889848 |  |  |  |  |
