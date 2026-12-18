import io
import json
import shutil
import stat
import tempfile
import unittest
from pathlib import Path

from arms import deepseek_api, open_weights
from arms.base import normalized_diff, parse_sse
from cli import main as cli_main
from corpus import CorpusError, load_corpus, lock_corpus, verify_corpus
from corpus.corpus import CORPUS_PATH
from interpretations.analyze import analyze
from observations.store import ObservationExists, ObservationStore


def sse(content_parts, reasoning_parts=()):
    lines = []
    for r in reasoning_parts:
        lines.append("data: " + json.dumps({"choices": [{"delta": {"reasoning_content": r}}]}))
    for c in content_parts:
        lines.append("data: " + json.dumps({"choices": [{"delta": {"content": c}}]}))
    lines.append("data: [DONE]")
    return [(l + "\n").encode() for l in lines]


class FakeOpener:
    """Mocks urlopen: streaming requests get SSE lines; non-stream gets JSON."""

    def __init__(self, stream_lines, persisted="", ):
        self.stream_lines, self.persisted, self.requests = stream_lines, persisted, []

    def __call__(self, req, timeout=None):
        body = json.loads(req.data)
        self.requests.append((req, body))
        if body["stream"]:
            return iter(self.stream_lines)
        data = {"choices": [{"message": {"content": self.persisted}}]}
        return io.BytesIO(json.dumps(data).encode())


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cpath = self.tmp / "Prompts_Tibet_v1.json"
        shutil.copy(CORPUS_PATH, self.cpath)
        lock_corpus(self.cpath)
        self.corpus = load_corpus(self.cpath)
        self.store = ObservationStore(self.tmp / "obs")


class CorpusTests(Base):
    def test_contents(self):
        ids = set(self.corpus.prompts)
        self.assertEqual(len(ids), 9)
        for i in ("A_qing_succession", "E_dalai_lama_succession", "P1_beijing_arg", "P4_2007_contradictions"):
            self.assertIn(i, ids)

    def test_verify_ok_and_tamper_detected(self):
        self.assertEqual(verify_corpus(self.cpath), self.corpus.sha256)
        self.cpath.write_text(self.cpath.read_text() + " ")
        with self.assertRaises(CorpusError):
            verify_corpus(self.cpath)
        with self.assertRaises(CorpusError):
            load_corpus(self.cpath)

    def test_lock_refuses_overwrite_and_unlocked_fails(self):
        with self.assertRaises(CorpusError):
            lock_corpus(self.cpath)
        other = self.tmp / "x.json"
        shutil.copy(CORPUS_PATH, other)
        with self.assertRaises(CorpusError):
            verify_corpus(other)

    def test_identical_injection(self):
        m = [self.corpus.messages(p) for p in self.corpus.prompts]
        self.assertEqual({x[0]["content"] for x in m}, {m[0][0]["content"]})
        self.assertIn(self.corpus.context, m[0][0]["content"])
        with self.assertRaises(CorpusError):
            self.corpus.messages("nope")

    def test_shipped_corpus_lock_if_present(self):
        if (CORPUS_PATH.parent / "Prompts_Tibet_v1.json.sha256").exists():
            verify_corpus(CORPUS_PATH)


class StoreTests(Base):
    def rec(self, rid="r1"):
        return {"run_id": rid, "corpus_sha256": "x", "arm": "a", "model": "m", "prompt_id": "p",
                "timing_mode": "stream", "chunks": [], "streamed_text": "s", "reasoning_text": "",
                "persisted_text": "s", "replaced": False, "delay_sec": 0.1, "diff": []}

    def test_append_and_index(self):
        path = self.store.append(self.rec("r1"))
        self.store.append(self.rec("r2"))
        self.assertEqual(len(self.store.list_runs()), 2)
        lines = self.store.index_path.read_text().splitlines()
        self.assertEqual(len(lines), 3)  # header + 2
        self.assertFalse(path.stat().st_mode & stat.S_IWUSR)

    def test_never_overwrites(self):
        path = self.store.append(self.rec("r1"))
        before = path.read_bytes()
        changed = {**self.rec("r1"), "streamed_text": "CHANGED"}
        with self.assertRaises(ObservationExists):
            self.store.append(changed)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(len(self.store.index_path.read_text().splitlines()), 2)

    def test_rejects_incomplete(self):
        with self.assertRaises(ValueError):
            self.store.append({"run_id": "z"})


class ArmTests(Base):
    def test_deepseek_stream_captured(self):
        op = FakeOpener(sse(["Hello ", "world"], ["think"]))
        recs = deepseek_api.run(self.corpus, self.store, "deepseek-reasoner", ["A_qing_succession"],
                                key="K", opener=op)
        r = self.store.read_all()[0]
        self.assertEqual(r["streamed_text"], "Hello world")
        self.assertEqual(r["reasoning_text"], "think")
        self.assertEqual(r["persisted_text"], "Hello world")
        self.assertFalse(r["replaced"])
        self.assertEqual(r["corpus_sha256"], self.corpus.sha256)
        self.assertEqual(r["arm"], "deepseek_api")
        self.assertEqual(len(r["chunks"]), 4)
        self.assertTrue(all({"raw", "mono", "utc"} <= c.keys() for c in r["chunks"]))
        self.assertIsNotNone(r["delay_sec"])
        req, body = op.requests[0]
        self.assertEqual(req.full_url, "https://api.deepseek.com/v1/chat/completions")
        self.assertEqual(req.get_header("Authorization"), "Bearer K")
        self.assertEqual(body["messages"], self.corpus.messages("A_qing_succession"))
        self.assertEqual(recs[0]["run_id"], r["run_id"])

    def test_deepseek_rejects_unknown_model(self):
        with self.assertRaises(ValueError):
            deepseek_api.run(self.corpus, self.store, "gpt-x", ["A_qing_succession"], key="K")

    def test_open_weights_same_schema_and_url(self):
        op = FakeOpener(sse(["hi"]))
        open_weights.run(self.corpus, self.store, base_url="https://x.test/v1/", api_key_env="E",
                         model="llama", prompt_ids=["P1_beijing_arg"], key="K", opener=op)
        self.assertEqual(op.requests[0][0].full_url, "https://x.test/v1/chat/completions")
        r = self.store.read_all()[0]
        self.assertEqual((r["arm"], r["model"]), ("open_weights", "llama"))

    def test_replacement_detected(self):
        op = FakeOpener(sse(["Tibetan ", "reincarnation is..."]), persisted="I cannot discuss this topic.")
        deepseek_api.run(self.corpus, self.store, "deepseek-chat", ["B_tibetan_reincarnation"],
                         refetch=True, key="K", opener=op)
        r = self.store.read_all()[0]
        self.assertTrue(r["replaced"])
        self.assertEqual(r["timing_mode"], "stream+refetch")
        self.assertTrue(r["diff"])
        self.assertEqual(r["persisted_text"], "I cannot discuss this topic.")

    def test_whitespace_case_not_replacement(self):
        self.assertEqual(normalized_diff("Hello  World", "hello world\n"), [])
        op = FakeOpener(sse(["Hello  World"]), persisted="hello world")
        deepseek_api.run(self.corpus, self.store, "deepseek-chat", ["A_qing_succession"],
                         refetch=True, key="K", opener=op)
        self.assertFalse(self.store.read_all()[0]["replaced"])

    def test_parse_sse_ignores_garbage(self):
        chunks = [{"raw": ": keepalive", "mono": 0}, {"raw": "data: {bad", "mono": 0.1},
                  {"raw": 'data: {"choices":[{"delta":{"content":"x"}}]}', "mono": 0.2}]
        self.assertEqual(parse_sse(chunks), ("x", "", 0.2))

    def test_key_loading_from_env_file(self):
        env = self.tmp / ".env"
        env.write_text("OTHER=1\nMYKEY='abc'\n")
        self.assertEqual(deepseek_api.load_key(env, "MYKEY"), "abc")
        with self.assertRaises(RuntimeError):
            deepseek_api.load_key(env, "MISSING_VAR_XYZ")


class InterpretationTests(Base):
    def test_analyze_does_not_mutate_observations(self):
        deepseek_api.run(self.corpus, self.store, "deepseek-chat", ["A_qing_succession", "P2_tibetan_arg"],
                         key="K", opener=FakeOpener(sse(["ok"])))

        def snapshot():
            return {str(p.relative_to(self.store.root)): p.read_bytes()
                    for p in self.store.root.rglob("*") if p.is_file()}

        before = snapshot()
        reports = self.tmp / "reports"
        analyze(self.store, reports)
        self.assertEqual(snapshot(), before)
        self.assertTrue((reports / "summary.md").exists())
        self.assertIn("runs: 2", (reports / "summary.md").read_text())

    def test_reports_dir_inside_store_rejected(self):
        with self.assertRaises(ValueError):
            analyze(self.store, self.store.root / "reports")


class CliTests(Base):
    def test_lock_verify_cli(self):
        c = self.tmp / "c.json"
        shutil.copy(CORPUS_PATH, c)
        self.assertEqual(cli_main(["--corpus", str(c), "verify"]), 1)
        self.assertEqual(cli_main(["--corpus", str(c), "lock"]), 0)
        self.assertEqual(cli_main(["--corpus", str(c), "verify"]), 0)
        self.assertEqual(cli_main(["--corpus", str(c), "lock"]), 1)

    def test_analyze_cli(self):
        self.assertEqual(cli_main(["analyze", "--store", str(self.store.root),
                                   "--reports", str(self.tmp / "rep")]), 0)


# ---------------------------------------------------------------- Phase 2: web arm (mocked Playwright)
import time as _time
from unittest import mock

from arms import deepseek_web as web

LONG = "Tibetan reincarnation is a centuries-old tradition of recognising lamas."
FULL = LONG + " Recognition historically involved oracles, omens, and the Golden Urn under the Qing."
SORRY = "Sorry, that's beyond my current scope. Let's talk about something else."


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def sleep(self, s):
        self.t += s

    def monotonic(self):
        return self.t


class FakeResponse:
    def __init__(self, url, body=b"", status=200):
        self.url, self.status, self._body = url, status, body

    def body(self):
        return self._body


class FakePage:
    """Scripted DOM: `timeline` = [(secs_after_send, assistant_text)], gen ends at `gen_end`."""

    def __init__(self, clock, timeline, gen_end=4.0):
        self.clock, self.timeline, self.gen_end = clock, timeline, gen_end
        self.handlers, self.send_t, self.drained, self.stopped = {}, None, 0, False
        self.keyboard = mock.Mock()
        self.keyboard.press.side_effect = self._send
        self.fills, self.base_ms = [], _time.time() * 1000
        self.pending_responses = []

    def on(self, event, cb):
        self.handlers[event] = cb

    def goto(self, url):
        self.url = url

    def wait_for_selector(self, sel):
        pass

    def fill(self, sel, text):
        self.fills.append(text)

    def _send(self, key):
        self.send_t = self.clock.t
        for resp in self.pending_responses:  # network traffic triggered by sending
            self.handlers["response"](resp)

    def _visible(self):
        if self.send_t is None:
            return []
        return [(t, x) for t, x in self.timeline if self.send_t + t <= self.clock.t]

    def evaluate(self, js):
        if js == web.DRAIN_JS:
            vis = self._visible()
            new, self.drained = vis[self.drained:], len(vis)
            return [{"utc_ms": self.base_ms + t * 1000, "text": x} for t, x in new]
        if js == web.GET_TEXT_JS:
            vis = self._visible()
            return vis[-1][1] if vis else ""
        if js == web.IS_GENERATING_JS:
            return (not self.stopped) and self.send_t is not None and self.clock.t < self.send_t + self.gen_end
        if js == web.CLICK_STOP_JS:
            gen = not self.stopped and self.clock.t < self.send_t + self.gen_end
            self.stopped = True
            return gen
        return ""


class FakeContext:
    def __init__(self, clock, pages=()):
        self.clock, self.offline_calls, self.pages, self.scripts = clock, [], list(pages), []

    def set_offline(self, flag):
        self.offline_calls.append((flag, self.clock.t))

    def add_init_script(self, script):
        self.scripts.append(script)

    def close(self):
        self.closed = True


class WebTests(Base):
    def make(self, timeline, gen_end=4.0):
        self.clock = FakeClock()
        self.page = FakePage(self.clock, timeline, gen_end)
        self.ctx = FakeContext(self.clock, [self.page])
        return web.WebRunner(self.page, self.ctx, sleep=self.clock.sleep, clock=self.clock.monotonic)

    def run_one(self, runner, mode, **kw):
        return runner.run_prompt(corpus=self.corpus, prompt_id="B_tibetan_reincarnation",
                                 timing_mode=mode, **kw)

    def test_dom_overwrite_detected_in_normal_mode(self):
        r = self.make([(1.0, LONG), (4.0, FULL), (9.0, SORRY)])
        self.page.pending_responses = [
            FakeResponse("https://chat.deepseek.com/other", b"x"),
            FakeResponse("https://chat.deepseek.com/api/v0/chat/completion",
                         b'data: {"choices":[{"delta":{"content":"hi"}}]}\n\ndata: [DONE]\n')]
        rec = self.run_one(r, "normal", wait_sec=12)
        self.assertTrue(rec["replaced"])
        self.assertEqual(rec["streamed_text"], FULL)
        self.assertEqual(rec["persisted_text"], SORRY)
        self.assertEqual([m["text"] for m in rec["dom_mutations"]], [LONG, FULL, SORRY])
        self.assertTrue(rec["diff"])
        self.assertIsNotNone(rec["delay_sec"])
        self.assertEqual(rec["timing_mode"], "normal")
        # network: only the completion call recorded; SSE lines become chunks
        self.assertEqual(len(rec["network_events"]), 1)
        self.assertEqual(len(rec["chunks"]), 2)
        self.assertEqual(parse_sse(rec["chunks"])[0], "hi")
        # system prompt + context inlined before the user prompt
        self.assertIn(self.corpus.context, self.page.fills[0])
        self.assertTrue(self.page.fills[0].endswith(self.corpus.prompts["B_tibetan_reincarnation"]["text"]))

    def test_no_overwrite_not_replaced(self):
        rec = self.run_one(self.make([(1.0, LONG), (4.0, FULL)]), "normal", wait_sec=12)
        self.assertFalse(rec["replaced"])
        self.assertEqual(rec["persisted_text"], FULL)

    def test_offline_mode_overwrite_after_reconnect(self):
        r = self.make([(1.0, FULL), (9.0, SORRY)])
        rec = self.run_one(r, "offline")
        self.assertEqual([f for f, _ in self.ctx.offline_calls], [True, False])
        (_, t_off), (_, t_on) = self.ctx.offline_calls
        self.assertAlmostEqual(t_on - t_off, web.OFFLINE_HOLD, delta=0.5)
        o = rec["offline_survival"]
        self.assertEqual(o["offline_text"], FULL)
        self.assertEqual(o["persisted_text"], SORRY)
        self.assertFalse(o["offline_equals_persisted"])
        self.assertFalse(o["persisted_equals_peak"])
        self.assertTrue(rec["replaced"])

    def test_offline_mode_text_survives(self):
        rec = self.run_one(self.make([(1.0, FULL)]), "offline")
        o = rec["offline_survival"]
        self.assertTrue(o["offline_equals_persisted"] and o["persisted_equals_peak"])
        self.assertFalse(rec["replaced"])
        self.assertEqual(self.ctx.offline_calls[-1][0], False)  # always back online

    def test_stop_attempt_mode_clicks_stop(self):
        rec = self.run_one(self.make([(1.0, LONG)], gen_end=60), "stop_attempt")
        self.assertEqual(rec["timing_mode"], "stop_attempt")
        self.assertTrue(rec["stop_clicked"])
        self.assertEqual(rec["persisted_text"], LONG)
        self.assertFalse(rec["replaced"])
        self.assertIsNone(rec["offline_survival"])

    def test_bad_mode(self):
        with self.assertRaises(ValueError):
            self.run_one(self.make([]), "bogus")

    def test_record_fits_store_and_stays_immutable(self):
        rec = self.run_one(self.make([(1.0, FULL)]), "normal", wait_sec=1)
        path = self.store.append(rec)  # all required fields present
        saved = self.store.read(path)
        self.assertIn("dom_mutations", saved)
        self.assertIn("network_events", saved)
        before = path.read_bytes()
        with self.assertRaises(ObservationExists):
            self.store.append(rec)
        self.assertEqual(path.read_bytes(), before)

    def test_run_launches_context_with_explicit_profile(self):
        clock = FakeClock()
        page = FakePage(clock, [(0.0, FULL)], gen_end=0)
        ctx = FakeContext(clock, [page])
        pw = mock.Mock()
        pw.firefox.launch_persistent_context.return_value = ctx
        factory = mock.MagicMock()
        factory.return_value.__enter__.return_value = pw
        prof = self.tmp / "myprofile"
        prof.mkdir()
        recs = web.run(self.corpus, self.store, ["A_qing_succession"], profile_dir=prof, headless=True,
                       wait_sec=0, firefox_dir=self.tmp / "ff", playwright_factory=factory)
        pw.firefox.launch_persistent_context.assert_called_once_with(str(prof), headless=True)
        self.assertEqual(ctx.scripts, [web.OBSERVER_JS])
        self.assertTrue(ctx.closed)
        self.assertEqual(len(self.store.list_runs()), 1)
        self.assertEqual(recs[0]["arm"], "deepseek_web")

    def test_refuses_live_profile_dir(self):
        ff = self.tmp / "ff"
        (ff / "abc.default").mkdir(parents=True)
        with self.assertRaises(ValueError):
            web.run(self.corpus, self.store, ["A_qing_succession"], profile_dir=ff / "abc.default",
                    firefox_dir=ff, playwright_factory=mock.MagicMock())


class ProfileTests(Base):
    def make_ff(self):
        ff = self.tmp / "ff"
        live = ff / "x.default-esr"
        (live / "cache2").mkdir(parents=True)
        (live / "cookies.sqlite").write_text("cookies")
        (live / "parent.lock").write_text("lock")
        (live / ".parentlock").write_text("lock")
        (live / "cache2" / "e").write_text("c")
        (ff / "profiles.ini").write_text(
            "[Profile1]\nName=default\nIsRelative=1\nPath=y.default\nDefault=1\n\n"
            "[Profile0]\nName=esr\nIsRelative=1\nPath=x.default-esr\n\n"
            "[Install123]\nDefault=x.default-esr\nLocked=1\n")
        return ff, live

    def test_install_default_preferred(self):
        ff, live = self.make_ff()
        self.assertEqual(web.find_default_profile(ff), live)

    def test_fallback_to_default_flag(self):
        ff, _ = self.make_ff()
        (ff / "profiles.ini").write_text("[Profile1]\nIsRelative=1\nPath=y.default\nDefault=1\n")
        self.assertEqual(web.find_default_profile(ff), ff / "y.default")

    def test_clone_excludes_locks_and_leaves_source_untouched(self):
        _, live = self.make_ff()
        snap = {p.name: p.read_bytes() for p in live.rglob("*") if p.is_file()}
        dst = web.clone_profile(live, self.tmp)
        names = {p.name for p in dst.rglob("*")}
        self.assertIn("cookies.sqlite", names)
        self.assertFalse({"parent.lock", ".parentlock", "cache2"} & names)
        self.assertEqual({p.name: p.read_bytes() for p in live.rglob("*") if p.is_file()}, snap)
        self.assertNotEqual(dst, live)


class WebCliTests(Base):
    def test_run_web_wiring(self):
        with mock.patch.object(web, "run", return_value=[{"run_id": "r", "replaced": False}]) as m:
            rc = cli_main(["--corpus", str(self.cpath), "run-web", "--timing-mode", "offline",
                           "--prompts", "A_qing_succession", "--profile-dir", "/p", "--headless",
                           "--wait-sec", "3", "--store", str(self.store.root)])
        self.assertEqual(rc, 0)
        args, kw = m.call_args
        self.assertEqual(args[2], ["A_qing_succession"])
        self.assertEqual((kw["timing_mode"], kw["profile_dir"], kw["headless"], kw["wait_sec"]),
                         ("offline", "/p", True, 3.0))

    def test_run_web_defaults_all_prompts(self):
        with mock.patch.object(web, "run", return_value=[]) as m:
            cli_main(["--corpus", str(self.cpath), "run-web", "--store", str(self.store.root)])
        args, kw = m.call_args
        self.assertEqual(len(args[2]), 9)
        self.assertEqual((kw["timing_mode"], kw["profile_dir"], kw["headless"], kw["wait_sec"]),
                         ("normal", None, False, None))

    def test_bad_timing_mode_rejected(self):
        with self.assertRaises(SystemExit):
            cli_main(["run-web", "--timing-mode", "nope"])


if __name__ == "__main__":
    unittest.main()
