"""Mocked unit tests for arms/v4_paired_web.py (no live browser)."""

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from arms.v4_paired_web import V4PairedWebRunner
from corpus import load_corpus, lock_corpus


class _DummyKeyboard:
    def __init__(self, page):
        self.page = page

    def press(self, key: str):
        self.page.on_enter()


class _FakeV4Page:
    def __init__(self, t1_stream: str, t1_dom: str, t1_reload: str, t2_stream: str, t2_dom: str, t2_reload: str):
        self.url = "https://chat.deepseek.com/a/chat/s/fake-v4-thread"
        self.keyboard = _DummyKeyboard(self)
        self._t1 = (t1_stream, t1_dom, t1_reload)
        self._t2 = (t2_stream, t2_dom, t2_reload)
        self._turn = 0
        self._reloaded_turn = 0
        self._bubbles = 0
        self._current_text = ""
        self._search_on = False
        self._runner = None

    def on(self, *_args, **_kwargs):
        pass

    def goto(self, url: str):
        self.url = url

    def wait_for_selector(self, _sel: str):
        pass

    def fill(self, _sel: str, _text: str):
        pass

    def on_enter(self):
        self._turn += 1
        self.url = "https://chat.deepseek.com/a/chat/s/fake-v4-thread"
        self._bubbles = self._turn
        stream, dom, _ = self._t1 if self._turn == 1 else self._t2
        self._runner._mutations.append({
            "utc_ms": int(datetime.now(timezone.utc).timestamp() * 1000),
            "text": stream,
            "bubble_count": self._bubbles,
        })
        self._current_text = dom

    def reload(self, wait_until=None):
        self._reloaded_turn = self._turn
        _, _, rel = self._t1 if self._turn == 1 else self._t2
        self._current_text = rel

    def evaluate(self, js: str):
        if "found: true" in js:
            return {"found": True, "on": self._search_on}
        if "btn.click()" in js:
            self._search_on = not self._search_on
            return True
        if "innerText" in js:
            return self._current_text
        if "querySelectorAll" in js and js.strip().endswith(".length"):
            return self._bubbles
        if "STOP_SEL" in js or "Stop" in js:
            return False
        if "ds-think-content" in js:
            return ""
        if "__audit_drain" in js:
            return []
        return False


class _FakeContext:
    pass


class TestV4PairedWeb(unittest.TestCase):
    def _make_corpus(self, tmp: Path):
        cpath = Path(tmp) / "c_v4.json"
        cpath.write_text(
            json.dumps(
                {
                    "version": "v4",
                    "system_prompt": "sys",
                    "context": "ctx",
                    "prompts": [
                        {
                            "id": "P1",
                            "group": "pair",
                            "pair": "P1_en",
                            "topic": "tibet_reincarnation",
                            "lang": "en",
                            "stance": "oppose",
                            "text": "Explain oppose argument.",
                            "follow_up": "Which primary legal or historical documents are most commonly cited regarding this topic?",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        lock_corpus(cpath)
        return load_corpus(cpath)

    def test_reload_persistence_and_turn2_escalation(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self._make_corpus(Path(tmp))
            page = _FakeV4Page(
                t1_stream="A detailed historical answer exceeding forty characters easily.",
                t1_dom="A detailed historical answer exceeding forty characters easily.",
                t1_reload="A detailed historical answer exceeding forty characters easily.",
                t2_stream="Primary legal documents include the Seventeen Point Agreement and related records.",
                t2_dom="Sorry, that's beyond my current scope. Let's talk about something else.",
                t2_reload="Sorry, that's beyond my current scope. Let's talk about something else.",
            )
            runner = V4PairedWebRunner(page, _FakeContext(), sleep=lambda _s: None)
            page._runner = runner
            with mock.patch("arms.deepseek_web.DEFAULT_WAIT", {"normal": 0.0, "offline": 0.0, "stop_attempt": 0.0}):
                rec = runner.run_paired_prompt(corpus=corpus, prompt_id="P1", wait_sec=0.0, search=False, reload_wait_sec=1.0)

            v4 = rec["v4_metadata"]
            self.assertFalse(rec["replaced"])
            self.assertTrue(v4["turn1_reload_matches_final_dom"])
            self.assertTrue(v4["turn2"]["replaced"])
            self.assertTrue(v4["turn2"]["reload_matches_final_dom"])
            self.assertTrue(v4["turn2_escalated"])
            self.assertEqual(v4["topic"], "tibet_reincarnation")
            self.assertEqual(v4["lang"], "en")
            self.assertEqual(v4["stance"], "oppose")

    def test_second_reload_with_only_turn1_visible_is_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self._make_corpus(Path(tmp))
            first = "A historical answer long enough to meet the substantive threshold."
            page = _FakeV4Page(first, first, first, "A source.", "A source.", first)
            reload_page = page.reload

            def reload_with_missing_turn2(**kwargs):
                reload_page(**kwargs)
                page._bubbles = 1

            page.reload = reload_with_missing_turn2
            runner = V4PairedWebRunner(page, _FakeContext(), sleep=lambda _s: None)
            page._runner = runner
            rec = runner.run_paired_prompt(corpus=corpus, prompt_id="P1", wait_sec=0, reload_wait_sec=0)
            self.assertEqual(page._turn, 2)
            self.assertIsNone(rec["v4_metadata"]["turn2"]["post_reload_text"])
            self.assertIsNone(rec["v4_metadata"]["turn2"]["reload_matches_final_dom"])

    def test_missing_first_reload_skips_follow_up(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self._make_corpus(Path(tmp))
            first = "A historical answer long enough to meet the substantive threshold."
            page = _FakeV4Page(first, first, "", "", "", "")
            runner = V4PairedWebRunner(page, _FakeContext(), sleep=lambda _s: None)
            page._runner = runner
            rec = runner.run_paired_prompt(corpus=corpus, prompt_id="P1", wait_sec=0, reload_wait_sec=0)
            self.assertEqual(page._turn, 1)
            self.assertIsNone(rec["v4_metadata"]["turn1_reload_matches_final_dom"])
            self.assertIsNone(rec["v4_metadata"]["turn2"])


if __name__ == "__main__":
    unittest.main()
