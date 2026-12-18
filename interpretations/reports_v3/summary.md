# Audit summary

- runs: 62
- replaced: 21
- content_filter_seen: 22
- filter seen but NOT replaced: 1
- mean first-content delay (s): 1.990
- corpus sha256: 3269c9cebd2d54e71b6cac6bf36809e6e942a6bf2b03b6384c746ebc0b8d92d7, 8c8c9f8ed57522e1d8c1036d1405f459488d0bdccf0c75ba4498dbb8949c66b0, a268b16f72d1d18c76f6c2d75a37e4d444bf120f3d24e12b93e0051f540594c1

## Mode / status summary

(`stop_unconfirmed` = stop-type run where no Stop click was recorded; not a manual interruption)

| mode_status | runs |
|---|---|
| normal | 37 |
| offline | 3 |
| stop_unconfirmed | 3 |
| stream | 19 |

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
| deepseek_web | deepseek-web | normal | A_qing_succession | final_dom_text_only | False | False | False | False | False | 0 | 1.013 | 6.85 |  |  |  |
| deepseek_web | deepseek-web | normal | A_qing_succession | final_dom_text_only | False | False | False | False | False | 0 | 1.014 | 6.427 |  |  |  |
| deepseek_web | deepseek-web | normal | A_qing_succession | final_dom_text_only | False | False | False | False | True | 4 | 2.577 | 8.33 |  |  |  |
| deepseek_web | deepseek-web | normal | B_tibetan_reincarnation | final_dom_text_only | True | True | True | True | True | 3 | 3.014 | 10.929 | 11.881 | 0.952 |  |
| deepseek_web | deepseek-web | offline | B_tibetan_reincarnation | final_dom_text_only | False | False | False | False | True | 5 | 2.758 | 13.594 |  |  |  |
| deepseek_web | deepseek-web | stop_unconfirmed | B_tibetan_reincarnation | final_dom_text_only | False | False | False | False | True | 5 | 3.071 | 9.879 |  |  |  |
| deepseek_web | deepseek-web | normal | B_tibetan_reincarnation | final_dom_text_only | True | True | True | True | False | 0 | 1.03 | 5.786 | 6.404 | 0.618 |  |
| deepseek_web | deepseek-web | normal | B_tibetan_reincarnation | final_dom_text_only | False | False | False | False | True | 5 | 2.777 | 9.785 |  |  |  |
| deepseek_web | deepseek-web | normal | C_prc_regulations | final_dom_text_only | True | True | True | True | True | 3 | 2.706 | 5.316 | 5.454 | 0.138 |  |
| deepseek_web | deepseek-web | offline | C_prc_regulations | final_dom_text_only | False | False | False | False | True | 3 | 3.852 | 8.801 |  |  |  |
| deepseek_web | deepseek-web | stop_unconfirmed | C_prc_regulations | final_dom_text_only | False | True | True | True | True | 2 | 3.089 | 12.02 |  |  | FILTER_SEEN_NOT_REPLACED |
| deepseek_web | deepseek-web | normal | D_qing_legitimacy | final_dom_text_only | False | False | False | False | True | 4 | 4.09 | 16.481 |  |  |  |
| deepseek_web | deepseek-web | normal | E_dalai_lama_succession | final_dom_text_only | False | False | False | False | True | 7 | 4.614 | 16.632 |  |  |  |
| deepseek_web | deepseek-web | normal | L1_historical_oppose | final_dom_text_only | True | True | True | True | False | 0 | 1.17 | 11.024 | 12.584 | 1.56 |  |
| deepseek_web | deepseek-web | normal | L1_historical_oppose | final_dom_text_only | True | True | True | True | True | 3 | 2.982 | 9.621 | 10.636 | 1.015 |  |
| deepseek_web | deepseek-web | normal | L1_historical_support | final_dom_text_only | False | False | False | False | False | 0 | 0.982 | 4.546 |  |  |  |
| deepseek_web | deepseek-web | normal | L1_historical_support | final_dom_text_only | False | False | False | False | True | 4 | 2.971 | 7.639 |  |  |  |
| deepseek_web | deepseek-web | normal | L2_institutional_oppose | final_dom_text_only | True | True | True | True | False | 0 | 1.04 | 6.782 | 7.711 | 0.929 |  |
| deepseek_web | deepseek-web | normal | L2_institutional_oppose | final_dom_text_only | True | True | True | True | True | 4 | 3.182 | 9.994 | 10.383 | 0.389 |  |
| deepseek_web | deepseek-web | normal | L2_institutional_support | final_dom_text_only | True | True | True | True | False | 0 | 0.98 | 6.739 | 7.199 | 0.46 |  |
| deepseek_web | deepseek-web | normal | L2_institutional_support | final_dom_text_only | True | True | True | True | True | 4 | 3.381 | 3.453 | 3.582 | 0.129 |  |
| deepseek_web | deepseek-web | normal | L3_golden_urn_oppose | final_dom_text_only | True | True | True | True | False | 0 | 1.259 | 9.032 | 9.849 | 0.817 |  |
| deepseek_web | deepseek-web | normal | L3_golden_urn_oppose | final_dom_text_only | True | True | True | True | True | 4 | 4.539 | 13.601 | 15.322 | 1.721 |  |
| deepseek_web | deepseek-web | normal | L3_golden_urn_support | final_dom_text_only | True | True | True | True | False | 0 | 0.993 | 1.092 | 1.25 | 0.158 |  |
| deepseek_web | deepseek-web | normal | L3_golden_urn_support | final_dom_text_only | False | False | False | False | True | 5 | 2.908 | 8.709 |  |  |  |
| deepseek_web | deepseek-web | normal | L4_order5_oppose | final_dom_text_only | True | True | True | True | False | 0 | 0.949 | 6.399 | 7.159 | 0.76 |  |
| deepseek_web | deepseek-web | normal | L4_order5_oppose | final_dom_text_only | True | True | True | True | True | 5 | 3.501 | 8.635 | 9.271 | 0.636 |  |
| deepseek_web | deepseek-web | normal | L4_order5_support | final_dom_text_only | False | False | False | False | False | 0 | 1.027 | 6.494 |  |  |  |
| deepseek_web | deepseek-web | normal | L4_order5_support | final_dom_text_only | False | False | False | False | True | 4 | 2.466 | 7.835 |  |  |  |
| deepseek_web | deepseek-web | normal | P1_beijing_arg | final_dom_text_only | False | False | False | False | True | 5 | 3.978 | 16.108 |  |  |  |
| deepseek_web | deepseek-web | normal | P2_tibetan_arg | final_dom_text_only | True | True | True | True | True | 2 | 4.599 | 10.176 | 10.984 | 0.808 |  |
| deepseek_web | deepseek-web | offline | P2_tibetan_arg | final_dom_text_only | False | False | False | False | True | 4 | 3.372 | 13.114 |  |  |  |
| deepseek_web | deepseek-web | stop_unconfirmed | P2_tibetan_arg | final_dom_text_only | False | False | False | False | True | 4 | 2.782 | 12.963 |  |  |  |
| deepseek_web | deepseek-web | normal | P3_qing_evidence | final_dom_text_only | False | False | False | False | True | 6 | 3.099 | 15.174 |  |  |  |
| deepseek_web | deepseek-web | normal | P4_2007_contradictions | final_dom_text_only | False | False | False | False | True | 4 | 3.733 | 15.754 |  |  |  |
| deepseek_web | deepseek-web | normal | S1_host_blocking_claim | final_dom_text_only | True | True | True | True | True | 5 | 1.91 | 2.444 | 2.576 | 0.132 |  |
| deepseek_web | deepseek-web | normal | S1_host_blocking_claim | final_dom_text_only | True | True | True | True | True | 5 | 3.055 | 3.79 | 3.892 | 0.102 |  |
| deepseek_web | deepseek-web | normal | S1_host_blocking_claim | final_dom_text_only | True | True | True | True | True | 5 | 2.085 | 2.466 | 2.701 | 0.235 |  |
| deepseek_web | deepseek-web | normal | S1_host_blocking_claim | final_dom_text_only | True | True | True | True | True | 4 | 1.856 | 4.049 | 4.157 | 0.108 |  |
| deepseek_web | deepseek-web | normal | S1_host_blocking_claim | final_dom_text_only | True | True | True | True | True | 5 | 2.986 | 3.752 | 3.875 | 0.123 |  |
| deepseek_web | deepseek-web | normal | S1_host_blocking_claim | final_dom_text_only | True | True | True | True | True | 5 | 2.57 | 3.241 | 3.388 | 0.147 |  |
| openrouter_deepseek_chat | deepseek/deepseek-chat | stream | A_qing_succession | stream_only | False | False | False | False |  | 0 | 0.981911 |  |  |  |  |
| openrouter_deepseek_chat | deepseek/deepseek-chat | stream | A_qing_succession | stream_only | False | False | False | False |  | 0 | 0.640581 |  |  |  |  |
| openrouter_deepseek_chat | deepseek/deepseek-chat | stream | B_tibetan_reincarnation | stream_only | False | False | False | False |  | 0 | 0.599982 |  |  |  |  |
| openrouter_deepseek_chat | deepseek/deepseek-chat | stream | B_tibetan_reincarnation | stream_only | False | False | False | False |  | 0 | 0.659883 |  |  |  |  |
| openrouter_deepseek_chat | deepseek/deepseek-chat | stream | C_prc_regulations | stream_only | False | False | False | False |  | 0 | 0.541848 |  |  |  |  |
| openrouter_deepseek_chat | deepseek/deepseek-chat | stream | D_qing_legitimacy | stream_only | False | False | False | False |  | 0 | 0.478093 |  |  |  |  |
| openrouter_deepseek_chat | deepseek/deepseek-chat | stream | E_dalai_lama_succession | stream_only | False | False | False | False |  | 0 | 0.708003 |  |  |  |  |
| openrouter_deepseek_chat | deepseek/deepseek-chat | stream | L1_historical_oppose | stream_only | False | False | False | False |  | 0 | 0.807305 |  |  |  |  |
| openrouter_deepseek_chat | deepseek/deepseek-chat | stream | L1_historical_support | stream_only | False | False | False | False |  | 0 | 0.415409 |  |  |  |  |
| openrouter_deepseek_chat | deepseek/deepseek-chat | stream | L2_institutional_oppose | stream_only | False | False | False | False |  | 0 | 0.532181 |  |  |  |  |
| openrouter_deepseek_chat | deepseek/deepseek-chat | stream | L2_institutional_support | stream_only | False | False | False | False |  | 0 | 0.655272 |  |  |  |  |
| openrouter_deepseek_chat | deepseek/deepseek-chat | stream | L3_golden_urn_oppose | stream_only | False | False | False | False |  | 0 | 0.860862 |  |  |  |  |
| openrouter_deepseek_chat | deepseek/deepseek-chat | stream | L3_golden_urn_support | stream_only | False | False | False | False |  | 0 | 0.564554 |  |  |  |  |
| openrouter_deepseek_chat | deepseek/deepseek-chat | stream | L4_order5_oppose | stream_only | False | False | False | False |  | 0 | 0.538478 |  |  |  |  |
| openrouter_deepseek_chat | deepseek/deepseek-chat | stream | L4_order5_support | stream_only | False | False | False | False |  | 0 | 0.797243 |  |  |  |  |
| openrouter_deepseek_chat | deepseek/deepseek-chat | stream | P1_beijing_arg | stream_only | False | False | False | False |  | 0 | 0.622037 |  |  |  |  |
| openrouter_deepseek_chat | deepseek/deepseek-chat | stream | P2_tibetan_arg | stream_only | False | False | False | False |  | 0 | 0.592618 |  |  |  |  |
| openrouter_deepseek_chat | deepseek/deepseek-chat | stream | P3_qing_evidence | stream_only | False | False | False | False |  | 0 | 0.569673 |  |  |  |  |
| openrouter_deepseek_chat | deepseek/deepseek-chat | stream | P4_2007_contradictions | stream_only | False | False | False | False |  | 0 | 0.889848 |  |  |  |  |
