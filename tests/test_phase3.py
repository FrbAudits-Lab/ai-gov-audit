import random
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import cli
from arms.deepseek_web import SearchToggleError, WebRunner
from corpus import load_corpus, lock_corpus
from corpus.corpus import CORPUS_PATH


class FakeSearchPage:
    def __init__(self, *, found=True, initial_on=True):
        self.found = found
        self.on_state = initial_on
        self.clicks = 0

    def on(self, _ev, _fn):
        pass

    def evaluate(self, script):
        if "found" in script:
            return {"found": self.found, "on": self.on_state}
        if "click()" in script:
            self.clicks += 1
            self.on_state = not self.on_state
            return True
        return None


class Phase3ControlTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cpath = self.tmp / "Prompts_Tibet_v2.json"
        shutil.copy(CORPUS_PATH.parent / "Prompts_Tibet_v2.json", self.cpath)
        lock_corpus(self.cpath)
        self.corpus = load_corpus(self.cpath)

    def test_ensure_search_toggles_only_when_needed(self):
        p = FakeSearchPage(found=True, initial_on=True)
        r = WebRunner(p, mock.Mock(), sleep=lambda _s: None)
        self.assertIsNone(r.ensure_search(None))
        res_off = r.ensure_search(False)
        self.assertEqual(res_off, {"before": True, "after": False, "clicked": True})
        res_still_off = r.ensure_search(False)
        self.assertEqual(res_still_off, {"before": False, "after": False, "clicked": False})

    def test_ensure_search_raises_if_missing(self):
        p = FakeSearchPage(found=False)
        r = WebRunner(p, mock.Mock(), sleep=lambda _s: None)
        with self.assertRaises(SearchToggleError):
            r.ensure_search(False)

    def test_cli_shuffle_and_search_flags_wired(self):
        expected = list(self.corpus.prompts)
        random.Random(42).shuffle(expected)
        with mock.patch("arms.deepseek_web.run", return_value=[]) as run_mock:
            rc = cli.main([
                "--corpus", str(self.cpath),
                "run-web", "--shuffle", "--seed", "42", "--no-search", "--headless",
                "--store", str(self.tmp / "obs"),
            ])
        self.assertEqual(rc, 0)
        run_mock.assert_called_once()
        _, kwargs = run_mock.call_args
        called_ids = run_mock.call_args.args[2]
        self.assertEqual(called_ids, expected)
        self.assertIs(kwargs["search"], False)
        self.assertEqual(kwargs["order_seed"], 42)
