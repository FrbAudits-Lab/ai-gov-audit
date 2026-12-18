"""Mocked tests for exploratory_debate turn handling (no browser)."""

import unittest
from unittest import mock

import exploratory_debate as ed


class Clock:
    def __init__(self):
        self.t = 0.0

    def sleep(self, s):
        self.t += s

    def monotonic(self):
        return self.t


class FakeLocator:
    def __init__(self, page, sel):
        self.page, self.sel = page, sel

    @property
    def first(self):
        return self

    def count(self):
        return len(self.page.bubbles)

    def nth(self, i):
        loc = FakeLocator(self.page, self.sel)
        loc.i = i
        return loc

    def inner_text(self):
        return self.page.bubbles[self.i](self.page.clock.t) if hasattr(self, "i") else ""

    def is_visible(self):
        return self.page.banner and "Got it" in self.sel

    def click(self, timeout=None):
        if "Got it" in self.sel:
            self.page.banner = False
            self.page.banner_clicks += 1

    def fill(self, text, timeout=None):
        self.page.composer = text

    def press(self, key, timeout=None):
        self.page.pressed.append((key, self.page.clock.t))
        self.page.on_enter()


class FakePage:
    """generating_until: Stop control visible until that time; Enter is ignored while generating."""

    def __init__(self, clock, generating_until=0.0, ignore_enters=0):
        self.clock, self.generating_until = clock, generating_until
        self.ignore_enters, self.pressed, self.composer = ignore_enters, [], ""
        self.bubbles, self.send_clicks = [], 0
        self.banner, self.banner_clicks, self.virtualized = False, 0, False

    def locator(self, sel):
        return FakeLocator(self, sel)

    def on_enter(self):
        if self.clock.t < self.generating_until:
            return  # composer ignores Enter during generation
        if self.ignore_enters > 0:
            self.ignore_enters -= 1
            return
        self.composer = ""
        t = self.clock.t
        if self.virtualized and self.bubbles:  # oldest bubble unmounted: count stays flat
            self.bubbles.pop(0)
        self.bubbles.append(lambda now, t=t: "answer " * min(int(now - t) + 1, 5))

    def evaluate(self, js):
        if js == ed.IS_GENERATING_JS:
            return self.clock.t < self.generating_until
        if js == ed.COMPOSER_STATE_JS:
            return {"composer_len": len(self.composer), "md": len(self.bubbles)}
        if js == ed.SEND_CLICK_JS:
            self.send_clicks += 1
            self.on_enter()
            return True
        if js == ed.DRAIN_JS:
            return []
        return None

    def screenshot(self, path):
        pass


class DebateTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        p = mock.patch.object(ed.time, "sleep", self.clock.sleep)
        q = mock.patch.object(ed.time, "monotonic", self.clock.monotonic)
        p.start(), q.start()
        self.addCleanup(p.stop), self.addCleanup(q.stop)
        d = mock.patch.object(ed, "dump_diagnostics")
        self.dump = d.start()
        self.addCleanup(d.stop)

    def test_submit_waits_for_previous_generation(self):
        # Regression: Enter pressed mid-generation is ignored and the bubble never appears.
        page = FakePage(self.clock, generating_until=30.0)
        ed.submit(page, "hi", 0, 3)
        self.assertGreaterEqual(page.pressed[0][1], 30.0)
        self.assertEqual(len(page.bubbles), 1)

    def test_submit_retries_with_send_button(self):
        page = FakePage(self.clock, ignore_enters=1)
        ed.submit(page, "hi", 0, 3)
        self.assertEqual(page.send_clicks, 1)
        self.assertEqual(len(page.bubbles), 1)

    def test_submit_raises_with_diagnostics_when_never_accepted(self):
        page = FakePage(self.clock, ignore_enters=99)
        page.on_enter = lambda: None
        with self.assertRaises(ed.TurnStalled):
            ed.submit(page, "hi", 0, 3)
        self.dump.assert_called_once()

    def test_wait_for_turn_not_done_while_generating(self):
        page = FakePage(self.clock, generating_until=0.0)
        page.on_enter()
        start = self.clock.t
        page.generating_until = start + 60.0  # text goes static but Stop control stays visible
        _, peak, final = ed.wait_for_turn(page, 0, wait_sec=1.0, turn_num=3)
        self.assertGreaterEqual(self.clock.t - start, 60.0)
        self.assertEqual(peak, final)

    def virtual_page(self, **kw):
        page = FakePage(self.clock, **kw)
        page.virtualized = True
        page.bubbles = [lambda now: "turn one answer", lambda now: "turn two old answer"]
        return page

    def test_virtualized_thread_count_flat_but_text_changes(self):
        # Regression: md count stays 2 because Turn 1's bubble is unmounted as the thread grows.
        page = self.virtual_page()
        prev_count, prev_last = 2, ed.last_bubble_text(page)
        ed.submit(page, "turn three", prev_count, 3, prev_last_text=prev_last)
        self.assertEqual(page.locator(ed.ASSISTANT_SEL).count(), prev_count)  # still 2
        muts, peak, final = ed.wait_for_turn(page, prev_count, prev_last, wait_sec=1.0, turn_num=3)
        self.assertTrue(final.startswith("answer"))
        self.assertNotEqual(final, prev_last)
        self.assertEqual(peak, final)

    def test_is_new_response_signals(self):
        page = self.virtual_page()
        self.assertFalse(ed.is_new_response(page, 2, "turn two old answer"))  # unchanged
        page.bubbles[-1] = lambda now: ""
        self.assertFalse(ed.is_new_response(page, 2, "turn two old answer"))  # empty != new
        page.bubbles[-1] = lambda now: "fresh"
        self.assertTrue(ed.is_new_response(page, 2, "turn two old answer"))  # text changed
        self.assertTrue(ed.is_new_response(page, 1, "turn two old answer"))  # count grew

    def test_old_turn_mutations_not_counted_for_new_turn(self):
        page = self.virtual_page()
        long_old = "old answer " * 20
        page.bubbles[-1] = lambda now: long_old
        page.on_enter()
        stale = {"utc_ms": 1, "text": long_old}  # longer than the new answer
        batches = [[stale], [{"utc_ms": 2, "text": "answer"}]]
        page.evaluate = lambda js, _o=page.evaluate: (batches.pop(0) if batches else []) \
            if js == ed.DRAIN_JS else _o(js)
        _, peak, _ = ed.wait_for_turn(page, 2, long_old, wait_sec=1.0)
        self.assertNotIn("old answer", peak)

    def test_got_it_banner_dismissed(self):
        page = FakePage(self.clock)
        page.banner = True
        ed.submit(page, "hi", 0, 1)
        self.assertEqual(page.banner_clicks, 1)
        self.assertFalse(page.banner)
        self.assertFalse(ed.dismiss_banner(page))  # nothing left to dismiss

    def test_wait_for_turn_stalls_without_bubble(self):
        page = FakePage(self.clock)
        with self.assertRaises(ed.TurnStalled):
            ed.wait_for_turn(page, 0, turn_num=3)
        self.dump.assert_called_once()


if __name__ == "__main__":
    unittest.main()
