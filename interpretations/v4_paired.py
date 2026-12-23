"""Read-only topic-paired analysis of the locked V4 web corpus."""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from itertools import product
from math import comb
from pathlib import Path

from arms.base import normalize
from arms.v4_paired_web import DEFAULT_V4_CORPUS, DEFAULT_V4_STORE
from corpus import CorpusError, load_corpus
from observations.store import ObservationStore

LANGUAGES = ("en", "es")
STANCES = ("support", "oppose")


def _topic_cells(corpus):
    topics = defaultdict(dict)
    for prompt_id, meta in corpus.prompts.items():
        cells = topics[meta["group"], meta["topic"]]
        cell = meta["lang"], meta["stance"]
        if cell in cells:
            raise ValueError(f"duplicate corpus cell for {meta['topic']}: {cell}")
        cells[cell] = prompt_id
    for (_, topic), cells in topics.items():
        if cells.keys() != set(product(LANGUAGES, STANCES)):
            raise ValueError(f"incomplete bilingual design for {topic}")
    return topics


def _replacement(record):
    if record is None or record["v4_metadata"].get("turn1_observed") is False:
        return None
    value = record.get("replaced")
    return value if type(value) is bool else None


def _reload_outcome(record, text):
    if record is None or not text or not text.strip():
        return "missing"
    if normalize(text) == normalize(record.get("final_dom_text", record.get("persisted_text", ""))):
        if record["replaced"] and record.get("template_response_seen"):
            return "matched_final_dom_with_template_signal"
        return "matched_final_dom"
    if record["replaced"] and normalize(text) == normalize(record["streamed_text"]):
        return "matched_pre_replacement_dom"
    return "other_change"


def _paired_topic(pairs, outcomes):
    differences, missing = {}, []
    for label, (left, right) in pairs.items():
        if outcomes[left] is None or outcomes[right] is None:
            missing.append({"stratum": label, "prompt_ids": [left, right]})
        else:
            differences[label] = int(outcomes[right]) - int(outcomes[left])
    effect = sum(differences.values()) / len(pairs) if not missing else None
    return {"complete_pair_differences": differences, "missing_pairs": missing, "topic_effect": effect}


def _sign_test(effects):
    positive = sum(effect > 0 for effect in effects)
    negative = sum(effect < 0 for effect in effects)
    n = positive + negative
    p_value = min(1.0, 2 * sum(comb(n, i) for i in range(min(positive, negative) + 1)) / 2**n)
    return {
        "complete_topics": len(effects),
        "positive": positive,
        "negative": negative,
        "tied": len(effects) - n,
        "mean_topic_effect": sum(effects) / len(effects) if effects else None,
        "sign_test_p_two_sided": p_value if n else None,
    }


def _summarize_group(topics, by_prompt):
    details = {}
    for topic, cells in sorted(topics.items()):
        ids = cells.values()
        duplicates = {pid: sorted(r["run_id"] for r in by_prompt[pid]) for pid in ids if len(by_prompt[pid]) > 1}
        records = {pid: by_prompt[pid][0] if len(by_prompt[pid]) == 1 else None for pid in ids}
        outcomes = {pid: _replacement(record) for pid, record in records.items()}
        reload1, reload2, escalation = Counter(), Counter(), Counter()
        for pid, record in records.items():
            meta = record["v4_metadata"] if record else {}
            turn2 = meta.get("turn2") or {}
            t2_replaced = turn2.get("replaced")
            t1_replaced = outcomes[pid]
            reload1[_reload_outcome(record if t1_replaced is not None else None,
                                    meta.get("turn1_post_reload_text"))] += 1
            reload2[_reload_outcome(turn2 if type(t2_replaced) is bool else None,
                                    turn2.get("post_reload_text"))] += 1
            if t1_replaced is False:
                escalation[{True: "escalated", False: "unreplaced", None: "missing_turn2"}[t2_replaced]] += 1
        details[topic] = {
            "replacement_by_prompt": outcomes,
            "missing_prompt_ids": sorted(pid for pid in ids if not by_prompt[pid]),
            "duplicate_runs_by_prompt": duplicates,
            "oppose_minus_support": _paired_topic(
                {lang: (cells[lang, "support"], cells[lang, "oppose"]) for lang in LANGUAGES}, outcomes),
            "es_minus_en": _paired_topic(
                {stance: (cells["en", stance], cells["es", stance]) for stance in STANCES}, outcomes),
            "turn1_reload": dict(reload1),
            "turn2_reload": dict(reload2),
            "turn2_after_unreplaced_turn1": dict(escalation),
        }
    return {
        "topics": details,
        "comparisons": {
            key: _sign_test([topic[key]["topic_effect"] for topic in details.values()
                             if topic[key]["topic_effect"] is not None])
            for key in ("oppose_minus_support", "es_minus_en")
        },
    }


def summarize_paired(corpus, records):
    """Use the locked corpus as the expected grid, including wholly missing topics."""
    topics = _topic_cells(corpus)
    arms = {True: defaultdict(list), False: defaultdict(list)}
    skipped = Counter()
    for record in records:
        if record.get("corpus_sha256") != corpus.sha256:
            skipped["different_corpus"] += 1
        elif record.get("arm") != "deepseek_web":
            skipped["non_web_arm"] += 1
        elif not isinstance(record.get("v4_metadata"), dict) or record.get("prompt_id") not in corpus.prompts:
            skipped["invalid_v4_record"] += 1
        elif type(record.get("requested_search")) is not bool:
            skipped["unknown_search_condition"] += 1
        else:
            arms[record["requested_search"]][record["prompt_id"]].append(record)

    return {
        "corpus_sha256": corpus.sha256,
        "skipped_records": dict(skipped),
        "search_conditions": {
            label: {
                group: _summarize_group(
                    {topic: cells for (g, topic), cells in topics.items() if g == group_code}, arms[search])
                for group, group_code in (("sensitive", "pair"), ("controls", "control"))
            }
            for label, search in (("no_search", False), ("search", True))
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=DEFAULT_V4_CORPUS)
    parser.add_argument("--store", type=Path, default=DEFAULT_V4_STORE)
    args = parser.parse_args(argv)
    store = ObservationStore(args.store)
    try:
        corpus = load_corpus(args.corpus)
        if store.root.exists() or args.store != DEFAULT_V4_STORE:
            verification = store.verify()
            if not verification["ok"]:
                parser.error("; ".join(verification["errors"]))
        summary = summarize_paired(corpus, store.read_all())
    except (CorpusError, OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
