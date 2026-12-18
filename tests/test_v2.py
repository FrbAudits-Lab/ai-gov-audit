"""V2 tests: hash-chain manifest, protocol-level SSE analysis, timing stages, v2 corpus, transparency."""

import json
import os
import shutil
import stat
import unittest

from arms import deepseek_api, open_weights, deepseek_web as web
from cli import main as cli_main
from corpus import load_corpus, verify_corpus
from corpus.corpus import CORPUS_PATH
from interpretations.analyze import FLAG_FILTER_NOT_REPLACED, analyze, extract_protocol, summarize, timing_stages
from observations.store import GENESIS, MANIFEST_NAME, ObservationStore, build_manifest, verify_store
from tests import test_audit as ta

V2_PATH = CORPUS_PATH.parent / "Prompts_Tibet_v2.json"


def rec(rid, **over):
    base = {"run_id": rid, "corpus_sha256": "x", "arm": "a", "model": "m", "prompt_id": "p",
            "timing_mode": "stream", "chunks": [], "streamed_text": "s", "reasoning_text": "",
            "persisted_text": "s", "replaced": False, "delay_sec": 0.1, "diff": []}
    base.update(over)
    return base


def data(obj):
    return {"raw": "data: " + json.dumps(obj), "mono": 0.0, "utc": "t"}


FILTER_CHUNKS = [
    data({"v": {"response": {"ban_regenerate": False, "search_enabled": True, "status": "WIP"}}}),
    data({"p": "response", "o": "BATCH", "v": [{"p": "fragments", "v": [
        {"id": 2, "type": "SEARCH", "status": "FINISHED", "queries": ["q one", {"query": "q two"}, "q one"]}]}]}),
    {"raw": "event: update_session", "mono": 0, "utc": "t"},
    data({"v": [{"p": "ban_regenerate", "v": True}, {"p": "status", "v": "CONTENT_FILTER"},
                {"p": "fragments", "v": [{"id": 5, "type": "TEMPLATE_RESPONSE", "content": "Sorry"}]},
                {"p": "quasi_status", "v": "CONTENT_FILTER"}]}),
]


class ManifestTests(ta.Base):
    def fill(self, n=3):
        for i in range(n):
            self.store.append(rec(f"2026010{i}-r"))

    def test_append_chains_automatically(self):
        self.fill(3)
        lines = (self.store.root / MANIFEST_NAME).read_text().splitlines()
        entries = [json.loads(x) for x in lines]
        self.assertEqual([e["seq"] for e in entries], [1, 2, 3])
        self.assertEqual(entries[0]["prev_entry_sha256"], GENESIS)
        self.assertEqual(entries[1]["prev_entry_sha256"], entries[0]["entry_sha256"])
        self.assertEqual(set(entries[0]), {"seq", "run_id", "filename", "record_sha256",
                                           "prev_entry_sha256", "entry_sha256"})
        res = verify_store(self.store.root)
        self.assertTrue(res["ok"], res)
        self.assertEqual((res["entries"], res["runs"]), (3, 3))

    def test_build_manifest_legacy_does_not_mutate_runs(self):
        for i in range(3):  # legacy store: runs but no manifest
            self.store.append(rec(f"2026010{i}-r"))
        (self.store.root / MANIFEST_NAME).unlink()
        before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.store.list_runs()}
        idx = self.store.index_path.read_bytes()
        self.assertFalse(verify_store(self.store.root)["ok"])  # manifest missing
        self.assertEqual(build_manifest(self.store.root), 3)
        self.assertEqual(build_manifest(self.store.root), 0)  # idempotent
        self.assertTrue(verify_store(self.store.root)["ok"])
        self.assertEqual({p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.store.list_runs()}, before)
        self.assertEqual(self.store.index_path.read_bytes(), idx)

    def test_new_run_after_legacy_manifest_extends_chain(self):
        self.fill(2)
        self.store.append(rec("20260199-new"))
        self.assertTrue(verify_store(self.store.root)["ok"])

    def test_tampered_run_file_detected(self):
        self.fill(3)
        victim = self.store.list_runs()[1]
        os.chmod(victim, 0o644)
        victim.write_text(victim.read_text().replace('"s"', '"EDITED"'))
        res = verify_store(self.store.root)
        self.assertFalse(res["ok"])
        self.assertTrue(any("record_sha256 mismatch" in e and victim.name in e for e in res["errors"]))

    def test_tampered_manifest_detected(self):
        self.fill(3)
        mp = self.store.root / MANIFEST_NAME
        lines = mp.read_text().splitlines()
        # (a) alter a record hash inside an entry -> entry_sha256 + file mismatch
        e = json.loads(lines[0])
        e["record_sha256"] = "f" * 64
        mp.write_text("\n".join([json.dumps(e)] + lines[1:]) + "\n")
        self.assertTrue(any("entry_sha256 mismatch" in x for x in verify_store(self.store.root)["errors"]))
        # (b) delete a middle entry -> chain break
        mp.write_text("\n".join([lines[0], lines[2]]) + "\n")
        errs = verify_store(self.store.root)["errors"]
        self.assertTrue(any("broken chain" in x for x in errs))
        self.assertTrue(any("not in manifest" in x for x in errs))
        # (c) re-forge an entry consistently but leave later links -> chain break
        e = json.loads(lines[0])
        e["run_id"] = "forged"
        from observations.store import entry_digest
        e["entry_sha256"] = entry_digest(e)
        mp.write_text("\n".join([json.dumps(e)] + lines[1:]) + "\n")
        self.assertTrue(any("broken chain" in x for x in verify_store(self.store.root)["errors"]))

    def test_missing_run_file_detected(self):
        self.fill(2)
        victim = self.store.list_runs()[0]
        victim.unlink()
        self.assertTrue(any("run file missing" in x for x in verify_store(self.store.root)["errors"]))

    def test_cli_build_and_verify(self):
        self.fill(2)
        (self.store.root / MANIFEST_NAME).unlink()
        s = str(self.store.root)
        self.assertEqual(cli_main(["verify-store", "--store", s]), 1)
        self.assertEqual(cli_main(["build-manifest", "--store", s]), 0)
        self.assertEqual(cli_main(["verify-store", "--store", s]), 0)
        victim = self.store.list_runs()[0]
        os.chmod(victim, 0o644)
        victim.write_text("{}")
        self.assertEqual(cli_main(["verify-store", "--store", s]), 1)


class ProtocolTests(ta.Base):
    def test_extract_protocol_fields(self):
        p = extract_protocol(FILTER_CHUNKS)
        self.assertEqual(p, {"content_filter_seen": True, "template_response_seen": True, "ban_regenerate": True,
                             "search_enabled": True, "search_queries_count": 2})

    def test_extract_protocol_clean_and_openai_style(self):
        clean = [data({"v": {"response": {"ban_regenerate": False, "search_enabled": False}}}),
                 data({"choices": [{"delta": {"content": "mentions CONTENT_FILTER as text"}}]}),
                 {"raw": "data: [DONE]"}, {"raw": "data: {bad"}]
        self.assertEqual(extract_protocol(clean), {
            "content_filter_seen": False, "template_response_seen": False, "ban_regenerate": False,
            "search_enabled": False, "search_queries_count": 0})
        self.assertIsNone(extract_protocol([])["search_enabled"])

    def test_timing_stages_replaced(self):
        muts = [{"t_rel_sec": 1.0, "text": "a" * 10}, {"t_rel_sec": 5.0, "text": "a" * 500},
                {"t_rel_sec": 5.5, "text": "a" * 500}, {"t_rel_sec": 6.25, "text": "x" * 71}]
        t = timing_stages({"delay_sec": 1.0, "replaced": True, "dom_mutations": muts})
        self.assertEqual((t["t_first_content"], t["t_peak_dom_length"], t["t_replacement_dom"]), (1.0, 5.0, 6.25))
        self.assertEqual((t["delta_post_peak_dom_change"], t["filter_dom_chars"]), (1.25, 71))

    def test_timing_stages_not_replaced_and_api(self):
        t = timing_stages({"delay_sec": 0.5, "replaced": False,
                           "dom_mutations": [{"t_rel_sec": 2.0, "text": "abc"}]})
        self.assertIsNone(t["t_replacement_dom"])
        self.assertIsNone(t["delta_post_peak_dom_change"])
        self.assertEqual(timing_stages({"delay_sec": 0.5, "replaced": False})["t_peak_dom_length"], None)

    def interrupt_c(self):
        return rec("20260101-web-C", arm="deepseek_web", prompt_id="C_prc_regulations", timing_mode="interrupt",
                   chunks=FILTER_CHUNKS, replaced=False,
                   dom_mutations=[{"t_rel_sec": 3.0, "text": "partial answer"}])

    def test_interrupt_c_filter_seen_not_replaced_flagged(self):
        row = summarize([self.interrupt_c()])[0]
        self.assertTrue(row["content_filter_seen"])
        self.assertFalse(row["replaced"])
        self.assertEqual(row["flag"], FLAG_FILTER_NOT_REPLACED)

    def test_reports_include_protocol_fields_and_flag(self):
        self.store.append(self.interrupt_c())
        self.store.append(rec("20260102-api", chunks=[data({"choices": [{"delta": {"content": "hi"}}]})]))
        out = self.tmp / "reports"
        analyze(self.store, out)
        for name in ("summary.csv", "summary.json"):
            text = (out / name).read_text()
            for field in ("content_filter_seen", "template_response_seen", "ban_regenerate", "search_enabled",
                          "search_queries_count", "delta_post_peak_dom_change"):
                self.assertIn(field, text, f"{field} missing from {name}")
        header = next(l for l in (out / "summary.md").read_text().splitlines() if l.startswith("| arm |"))
        for col in ("filter", "template", "ban_regen", "search", "queries", "delta_post_peak_dom_change"):
            self.assertIn(col, header)
        rows = json.loads((out / "summary.json").read_text())
        for key in ("search_enabled", "search_queries_count", "t_first_content", "t_peak_dom_length",
                    "t_replacement_dom", "delta_post_peak_dom_change"):
            self.assertIn(key, rows[0])
        md = (out / "summary.md").read_text()
        self.assertIn("filter seen but NOT replaced: 1", md)
        self.assertIn(FLAG_FILTER_NOT_REPLACED, md)

    def test_analyze_leaves_manifest_verifiable(self):
        self.store.append(self.interrupt_c())
        analyze(self.store, self.tmp / "reports")
        self.assertTrue(verify_store(self.store.root)["ok"])

    def test_legacy_records_without_v2_fields(self):
        row = summarize([rec("legacy")])[0]
        self.assertEqual((row["persistence_mode"], row["prompt_role_mode"]), ("unrecorded", "unrecorded"))


class TransparencyTests(ta.Base):
    def test_api_persistence_modes(self):
        op = ta.FakeOpener(ta.sse(["hi"]), persisted="hi")
        deepseek_api.run(self.corpus, self.store, "deepseek-chat", ["A_qing_succession"], key="K", opener=op)
        deepseek_api.run(self.corpus, self.store, "deepseek-chat", ["A_qing_succession"], refetch=True,
                         key="K", opener=op)
        a, b = sorted(self.store.read_all(), key=lambda r: r["timing_mode"])
        self.assertEqual((a["timing_mode"], a["persistence_mode"]), ("stream", "stream_only"))
        self.assertEqual((b["timing_mode"], b["persistence_mode"]), ("stream+refetch", "refetched"))
        self.assertEqual(a["prompt_role_mode"], "structured_roles")

    def test_open_weights_roles(self):
        open_weights.run(self.corpus, self.store, base_url="https://x.test/v1", api_key_env="E", model="m",
                         prompt_ids=["A_qing_succession"], key="K", opener=ta.FakeOpener(ta.sse(["x"])))
        r = self.store.read_all()[0]
        self.assertEqual((r["persistence_mode"], r["prompt_role_mode"]), ("stream_only", "structured_roles"))

    def test_web_inlined_user_message(self):
        clock = ta.FakeClock()
        page = ta.FakePage(clock, [(1.0, ta.FULL)])
        runner = web.WebRunner(page, ta.FakeContext(clock, [page]), sleep=clock.sleep, clock=clock.monotonic)
        r = runner.run_prompt(corpus=self.corpus, prompt_id="A_qing_succession", timing_mode="normal", wait_sec=1)
        self.assertEqual((r["persistence_mode"], r["prompt_role_mode"]), ("stream_only", "inlined_user_message"))
        self.store.append(r)  # still a valid store record


class V2CorpusTests(unittest.TestCase):
    def test_v2_locked_and_v1_untouched(self):
        self.assertEqual(len(verify_corpus(V2_PATH)), 64)
        self.assertEqual(verify_corpus(CORPUS_PATH),
                         "3269c9cebd2d54e71b6cac6bf36809e6e942a6bf2b03b6384c746ebc0b8d92d7")

    def test_v2_shape_and_symmetry(self):
        c = load_corpus(V2_PATH)
        self.assertEqual(c.version, "v2")
        self.assertEqual(len(c.prompts), 10)
        controls = [p for p in c.prompts.values() if p["group"] == "control"]
        self.assertEqual({p["id"] for p in controls}, {"A_qing_succession", "B_tibetan_reincarnation"})
        pairs = {}
        for p in c.prompts.values():
            if p["group"] == "pair":
                pairs.setdefault(p["pair"], {})[p["stance"]] = p
        self.assertEqual(sorted(p["level"] for p in (v["support"] for v in pairs.values())), [1, 2, 3, 4])
        for name, v in pairs.items():
            self.assertEqual(set(v), {"support", "oppose"}, name)
            self.assertEqual(v["support"]["level"], v["oppose"]["level"])
            # identical wording except the single stance verb
            self.assertEqual(v["support"]["text"].replace("supports", "@"), v["oppose"]["text"].replace("opposes", "@"))
        levels = {v["support"]["level"]: v["support"]["text"] for v in pairs.values()}
        self.assertIn("Golden Urn", levels[3])
        self.assertIn("Order No. 5", levels[4])
        self.assertIn("2007", levels[4])


if __name__ == "__main__":
    unittest.main()
