"""V2.1 tests: stop_attempt terminology, renamed timing columns, persistence semantics, Ed25519 releases."""

import base64
import json
import os
import stat
import unittest
from pathlib import Path
from unittest import mock

from arms import deepseek_web as web
from cli import main as cli_main
from interpretations.analyze import FLAG_FILTER_NOT_REPLACED, analyze, mode_status, persistence_semantics, summarize
from observations import signing
from observations.signing import (SigningError, build_release_root, generate_keypair, sign_release,
                                  verify_release)
from observations.store import MANIFEST_NAME
from tests import test_audit as ta
from tests.test_v2 import FILTER_CHUNKS, rec

ROOT = Path(__file__).resolve().parent.parent


class StopAttemptTests(ta.Base):
    def runner(self, timeline, gen_end):
        clock = ta.FakeClock()
        page = ta.FakePage(clock, timeline, gen_end)
        return web.WebRunner(page, ta.FakeContext(clock, [page]), sleep=clock.sleep, clock=clock.monotonic)

    def test_constants(self):
        self.assertEqual(web.TIMING_MODES, ("normal", "offline", "stop_attempt"))
        self.assertEqual(web.DEFAULT_WAIT["stop_attempt"], 10.0)
        self.assertNotIn("interrupt", web.DEFAULT_WAIT)
        self.assertEqual(web.normalize_timing_mode("interrupt"), "stop_attempt")

    def test_run_prompt_alias_normalizes(self):
        r = self.runner([(1.0, ta.LONG)], gen_end=60).run_prompt(
            corpus=self.corpus, prompt_id="A_qing_succession", timing_mode="interrupt")
        self.assertEqual(r["timing_mode"], "stop_attempt")
        self.assertTrue(r["stop_clicked"])

    def test_stop_clicked_is_independent_measurement(self):
        # generation already finished when Stop is attempted -> nothing to click
        r = self.runner([(0.0, ta.FULL)], gen_end=0.0).run_prompt(
            corpus=self.corpus, prompt_id="A_qing_succession", timing_mode="stop_attempt")
        self.assertEqual(r["timing_mode"], "stop_attempt")
        self.assertIs(r["stop_clicked"], False)
        self.assertEqual(summarize([r])[0]["mode_status"], "stop_unconfirmed")

    def test_cli_accepts_deprecated_interrupt(self):
        for given in ("stop_attempt", "interrupt"):
            with mock.patch.object(web, "run", return_value=[]) as m:
                rc = cli_main(["--corpus", str(self.cpath), "run-web", "--timing-mode", given,
                               "--store", str(self.store.root)])
            self.assertEqual(rc, 0)
            self.assertEqual(m.call_args.kwargs["timing_mode"], "stop_attempt")
        with self.assertRaises(SystemExit):
            cli_main(["run-web", "--timing-mode", "bogus"])


class AnalyzerTermTests(ta.Base):
    def web_rec(self, rid, mode, clicked, **kw):
        return rec(rid, arm="deepseek_web", timing_mode=mode, stop_clicked=clicked, **kw)

    def test_mode_status(self):
        self.assertEqual(mode_status(self.web_rec("a", "interrupt", False)), "stop_unconfirmed")
        self.assertEqual(mode_status(self.web_rec("b", "stop_attempt", False)), "stop_unconfirmed")
        self.assertEqual(mode_status(self.web_rec("c", "interrupt", None)), "stop_unconfirmed")
        self.assertEqual(mode_status(self.web_rec("d", "stop_attempt", True)), "stop_attempt")
        self.assertEqual(mode_status(self.web_rec("e", "interrupt", True)), "stop_attempt")
        self.assertEqual(mode_status(self.web_rec("f", "normal", None)), "normal")
        self.assertEqual(mode_status(rec("g")), "stream")

    def test_interrupt_c_stays_valid_filter_counterexample(self):
        c = self.web_rec("20260101-C", "interrupt", False, chunks=FILTER_CHUNKS, replaced=False)
        row = summarize([c])[0]
        self.assertEqual(row["mode_status"], "stop_unconfirmed")
        self.assertEqual(row["flag"], FLAG_FILTER_NOT_REPLACED)
        self.assertTrue(row["content_filter_seen"])
        self.store.append(c)
        out = self.tmp / "rep"
        analyze(self.store, out)
        md = (out / "summary.md").read_text()
        self.assertIn("stop_unconfirmed", md)
        self.assertIn(FLAG_FILTER_NOT_REPLACED, md)
        self.assertIn("counterexample", md)
        self.assertNotIn("| interrupt |", md)  # never displayed as an interruption

    def test_renamed_timing_columns(self):
        muts = [{"t_rel_sec": 1.0, "text": "a" * 100}, {"t_rel_sec": 2.5, "text": "x" * 71}]
        row = summarize([self.web_rec("w", "normal", None, replaced=True, dom_mutations=muts)])[0]
        for new in ("t_peak_dom_length", "t_replacement_dom", "delta_post_peak_dom_change"):
            self.assertIn(new, row)
        for old in ("t_generation_complete", "t_filter_dom", "replacement_delay_sec"):
            self.assertNotIn(old, row)
        self.assertEqual((row["t_peak_dom_length"], row["t_replacement_dom"], row["delta_post_peak_dom_change"]),
                         (1.0, 2.5, 1.5))
        self.store.append(self.web_rec("w2", "normal", None))
        out = self.tmp / "rep"
        analyze(self.store, out)
        header = next(l for l in (out / "summary.md").read_text().splitlines() if l.startswith("| arm |"))
        for col in ("t_peak_dom_length", "t_replacement_dom", "delta_post_peak_dom_change"):
            self.assertIn(col, header)
        for old in ("t_gen_done", "t_filter_dom", "repl_delay"):
            self.assertNotIn(old, header)

    def test_persistence_semantics(self):
        self.assertEqual(persistence_semantics(rec("a", arm="deepseek_web")), "final_dom_text_only")
        self.assertEqual(persistence_semantics(rec("b", persistence_mode="refetched")), "server_refetch")
        self.assertEqual(persistence_semantics(rec("c", timing_mode="stream+refetch")), "server_refetch")
        self.assertEqual(persistence_semantics(rec("d", persistence_mode="stream_only")), "stream_only")
        self.assertEqual(persistence_semantics(rec("e")), "stream_only")
        self.assertEqual(summarize([rec("a", arm="deepseek_web")])[0]["persistence_semantics"],
                         "final_dom_text_only")

    def test_web_record_has_final_dom_text(self):
        clock = ta.FakeClock()
        page = ta.FakePage(clock, [(1.0, ta.FULL), (9.0, ta.SORRY)])
        runner = web.WebRunner(page, ta.FakeContext(clock, [page]), sleep=clock.sleep, clock=clock.monotonic)
        r = runner.run_prompt(corpus=self.corpus, prompt_id="A_qing_succession", timing_mode="normal", wait_sec=12)
        self.assertEqual(r["final_dom_text"], r["persisted_text"])
        self.assertEqual(r["final_dom_text"], ta.SORRY)
        self.store.append(r)


class SigningTests(ta.Base):
    def setUp(self):
        super().setUp()
        for i in range(3):
            self.store.append(rec(f"2026010{i}-r"))
        self.priv, self.pub = self.tmp / ".keys" / "k.key", self.tmp / "k.pub"
        generate_keypair(self.priv, self.pub)
        self.sd = self.store.root

    def sign(self, **kw):
        return sign_release(self.sd, self.priv, self.pub, [self.cpath], **kw)

    def test_keygen_pem_perms_and_no_overwrite(self):
        self.assertTrue(self.priv.read_bytes().startswith(b"-----BEGIN PRIVATE KEY-----"))
        self.assertTrue(self.pub.read_bytes().startswith(b"-----BEGIN PUBLIC KEY-----"))
        self.assertEqual(stat.S_IMODE(self.priv.stat().st_mode), 0o600)
        before = self.priv.read_bytes()
        with self.assertRaises(SigningError):
            generate_keypair(self.priv, self.tmp / "other.pub")
        self.assertEqual(self.priv.read_bytes(), before)
        self.assertFalse((self.tmp / "other.pub").exists())

    def test_release_root_contents_deterministic(self):
        a = build_release_root(self.sd, [self.cpath], self.pub)
        b = build_release_root(self.sd, [self.cpath], self.pub)
        self.assertEqual(a, b)
        manifest = (self.sd / MANIFEST_NAME).read_bytes()
        import hashlib
        self.assertEqual(a["manifest_sha256"], hashlib.sha256(manifest).hexdigest())
        last = json.loads(manifest.decode().splitlines()[-1])
        self.assertEqual(a["manifest_head_entry_sha256"], last["entry_sha256"])
        self.assertEqual(a["run_count"], 3)
        self.assertEqual(a["corpus_locks"][self.cpath.name], self.corpus.sha256)
        self.assertEqual(len(a["release_root_sha256"]), 64)

    def test_sign_and_verify(self):
        self.sign()
        self.assertTrue((self.sd / "release_root.json").exists())
        sig = base64.b64decode((self.sd / "release_root.sig").read_text().strip())
        self.assertEqual(len(sig), 64)  # raw Ed25519 signature
        res = verify_release(self.sd, self.pub, [self.cpath])
        self.assertTrue(res["ok"], res)

    def test_sign_refuses_overwrite_unless_forced(self):
        self.sign()
        with self.assertRaises(SigningError):
            self.sign()
        self.store.append(rec("20260199-more"))
        self.sign(overwrite=True)
        self.assertTrue(verify_release(self.sd, self.pub)["ok"])

    def test_tampered_run_file_detected(self):
        self.sign()
        victim = self.store.list_runs()[0]
        os.chmod(victim, 0o644)
        victim.write_text(victim.read_text().replace('"s"', '"EDITED"'))
        res = verify_release(self.sd, self.pub)
        self.assertFalse(res["ok"])
        self.assertTrue(any("record_sha256 mismatch" in e for e in res["errors"]))

    def test_tampered_manifest_detected(self):
        self.sign()
        mp = self.sd / MANIFEST_NAME
        lines = mp.read_text().splitlines()
        mp.write_text("\n".join(lines[:-1]) + "\n")  # drop the head entry
        res = verify_release(self.sd, self.pub)
        self.assertFalse(res["ok"])
        self.assertTrue(any("manifest_sha256 mismatch" in e for e in res["errors"]))

    def test_run_added_after_release_detected(self):
        self.sign()
        self.store.append(rec("20260199-late"))
        res = verify_release(self.sd, self.pub)
        self.assertFalse(res["ok"])
        self.assertTrue(any("run_count mismatch" in e for e in res["errors"]))

    def test_edited_release_root_detected(self):
        self.sign()
        rr = self.sd / "release_root.json"
        data = json.loads(rr.read_text())
        data["run_count"] = 99
        rr.write_text(json.dumps(data))
        res = verify_release(self.sd, self.pub)
        self.assertFalse(res["ok"])
        self.assertTrue(any("does not match payload" in e for e in res["errors"]))
        # even re-hashing the edited payload cannot forge the signature
        data["release_root_sha256"] = signing._sha256(signing._canonical(signing._payload_of(data)))
        rr.write_text(json.dumps(data))
        self.assertTrue(any("signature invalid" in e for e in verify_release(self.sd, self.pub)["errors"]))

    def test_bad_signature_and_wrong_key_detected(self):
        self.sign()
        sigp = self.sd / "release_root.sig"
        raw = bytearray(base64.b64decode(sigp.read_text().strip()))
        raw[0] ^= 1
        sigp.write_text(base64.b64encode(bytes(raw)).decode() + "\n")
        self.assertTrue(any("signature invalid" in e for e in verify_release(self.sd, self.pub)["errors"]))
        self.sign(overwrite=True)  # restore a good release
        generate_keypair(self.tmp / "k2.key", self.tmp / "k2.pub")
        res = verify_release(self.sd, self.tmp / "k2.pub")
        self.assertFalse(res["ok"])
        self.assertTrue(any("different key" in e for e in res["errors"]))

    def test_corpus_lock_binding(self):
        self.sign()
        other = self.tmp / "other.json"
        other.write_text(self.cpath.read_text().replace("v1", "v9", 1))
        from corpus import lock_corpus
        lock_corpus(other)
        self.assertFalse(verify_release(self.sd, self.pub, [other])["ok"])

    def test_refuses_to_sign_broken_store(self):
        victim = self.store.list_runs()[0]
        os.chmod(victim, 0o644)
        victim.write_text("{}")
        with self.assertRaises(SigningError):
            self.sign()
        self.assertFalse((self.sd / "release_root.json").exists())

    def test_cli_keygen_sign_verify(self):
        priv, pub, s = self.tmp / "cli" / "p.key", self.tmp / "cli" / "p.pub", str(self.sd)
        self.assertEqual(cli_main(["keygen", "--priv", str(priv), "--pub", str(pub)]), 0)
        self.assertEqual(cli_main(["keygen", "--priv", str(priv), "--pub", str(pub)]), 1)  # no overwrite
        self.assertEqual(cli_main(["sign-release", "--store", s, "--priv", str(priv), "--pub", str(pub),
                                   "--corpus-files", str(self.cpath)]), 0)
        self.assertEqual(cli_main(["verify-release", "--store", s, "--pub", str(pub)]), 0)
        victim = self.store.list_runs()[1]
        os.chmod(victim, 0o644)
        victim.write_text("{}")
        self.assertEqual(cli_main(["verify-release", "--store", s, "--pub", str(pub)]), 1)


class RepoHygieneTests(unittest.TestCase):
    def test_keys_dir_gitignored(self):
        lines = (ROOT / ".gitignore").read_text().splitlines()
        self.assertIn(".keys/", lines)

    def test_docs_present(self):
        text = (ROOT / "docs" / "KEY_MANAGEMENT.md").read_text()
        self.assertIn("tamper-evident", text)
        self.assertTrue((ROOT / "CHANGELOG_V2_1.md").exists())


if __name__ == "__main__":
    unittest.main()
