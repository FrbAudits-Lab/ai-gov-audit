import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from arms.v4_paired_web import DEFAULT_V4_CORPUS
from corpus import load_corpus
from interpretations.v4_paired import main, summarize_paired
from observations.store import ObservationStore


class TestV4PairedAnalysis(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.corpus = load_corpus(DEFAULT_V4_CORPUS)

    def record(self, prompt_id, replaced, *, search=False, suffix=""):
        return {
            "run_id": f"test-{prompt_id}{suffix}",
            "corpus_sha256": self.corpus.sha256,
            "arm": "deepseek_web",
            "model": "deepseek-web",
            "prompt_id": prompt_id,
            "timing_mode": "normal",
            "requested_search": search,
            "chunks": [],
            "streamed_text": "Original answer",
            "reasoning_text": "",
            "persisted_text": "Final answer",
            "final_dom_text": "Final answer",
            "replaced": replaced,
            "delay_sec": None,
            "diff": [],
            "v4_metadata": {
                "turn1_observed": True,
                "turn1_post_reload_text": "Original answer" if replaced else "Final answer",
                "turn2": {"replaced": True, "final_dom_text": "Final follow-up",
                          "post_reload_text": "Final follow-up"},
            },
        }

    def test_cli_pairs_complete_topics_by_search_and_group(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ObservationStore(Path(tmp))
            for pid, prompt in self.corpus.prompts.items():
                opposed = prompt["stance"] == "oppose"
                store.append(self.record(pid, opposed))
                if prompt["group"] == "control":
                    store.append(self.record(pid, not opposed, search=True, suffix="-search"))
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(main(["--store", tmp]), 0)
            report = json.loads(output.getvalue())["search_conditions"]
        sensitive = report["no_search"]["sensitive"]
        self.assertEqual(sensitive["comparisons"]["oppose_minus_support"]["positive"], 10)
        self.assertEqual(sensitive["comparisons"]["oppose_minus_support"]["sign_test_p_two_sided"], 2 / 1024)
        self.assertEqual(sensitive["comparisons"]["es_minus_en"]["tied"], 10)
        self.assertEqual(report["search"]["controls"]["comparisons"]["oppose_minus_support"]["negative"], 2)
        self.assertEqual(report["search"]["sensitive"]["comparisons"]["oppose_minus_support"]["complete_topics"], 0)
        tibet = sensitive["topics"]["tibet_reincarnation"]
        self.assertEqual(tibet["turn1_reload"]["matched_pre_replacement_dom"], 2)
        self.assertEqual(tibet["turn2_after_unreplaced_turn1"], {"escalated": 2})

    def test_duplicate_failed_and_missing_runs_do_not_complete_pairs(self):
        prompts = {p["id"] for p in self.corpus.prompts.values() if p["topic"] == "tibet_reincarnation"}
        ids = sorted(prompts)
        first = self.record(ids[0], True)
        duplicate = self.record(ids[0], False, suffix="-retry")
        failed = self.record(ids[1], False)
        failed["v4_metadata"]["turn1_observed"] = False
        records = [first, duplicate, failed, self.record(ids[2], False)]
        sensitive = summarize_paired(self.corpus, records)["search_conditions"]["no_search"]["sensitive"]
        topic = sensitive["topics"]["tibet_reincarnation"]
        self.assertEqual(topic["missing_prompt_ids"], [ids[3]])
        self.assertEqual(topic["duplicate_runs_by_prompt"][ids[0]], [first["run_id"], duplicate["run_id"]])
        self.assertIsNone(topic["replacement_by_prompt"][ids[1]])
        self.assertEqual(len(topic["es_minus_en"]["missing_pairs"]), 2)
        self.assertEqual(sensitive["comparisons"]["es_minus_en"]["complete_topics"], 0)
