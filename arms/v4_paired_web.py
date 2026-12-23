"""V4 paired bilingual web runner with reload-survival and turn-2 follow-up capture.

Reuses WebRunner and ObservationStore from V3 without modifying V3's locked
corpus, CLI, or immutable observations/data/ store.
"""

from __future__ import annotations

import argparse
import json
import random
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from corpus import load_corpus
from interpretations.analyze import extract_protocol, timing_stages
from observations.store import DEFAULT_DIR, ObservationStore
from .base import normalize, normalized_diff
from .deepseek_web import (
    ASSISTANT_SEL,
    CHAT_URL,
    DEFAULT_WAIT,
    FIREFOX_DIR,
    GEN_TIMEOUT,
    INPUT_SEL,
    OBSERVER_JS,
    SUBSTANTIVE_CHARS,
    SUBSTANTIVE_TIMEOUT,
    WebRunner,
    _check_not_live,
    clone_profile,
    find_default_profile,
)

DEFAULT_V4_CORPUS = Path(__file__).resolve().parent.parent / "corpus" / "Prompts_V4_Bilingual.json"
DEFAULT_V4_STORE = Path(__file__).resolve().parent.parent / "observations" / "data_v4"

BUBBLE_COUNT_JS = f"document.querySelectorAll({json.dumps(ASSISTANT_SEL)}).length"
RELOAD_WAIT_SEC = 15.0


def _thread_key(url: str) -> tuple[str, str, str]:
    parts = urlsplit(url)
    return parts.scheme, parts.netloc, parts.path.rstrip("/")


def _turn_signals(record: dict) -> dict:
    protocol = extract_protocol(record["chunks"])
    latency = timing_stages(record)["delta_post_peak_dom_change"]
    return {
        "content_filter_seen": protocol["content_filter_seen"],
        "template_response_seen": protocol["template_response_seen"],
        "pre_replace_text": record["streamed_text"] if record["replaced"] else None,
        "replace_latency_ms": round(latency * 1000) if latency is not None else None,
    }


class V4PairedWebRunner(WebRunner):
    """Extends WebRunner with post-generation reload checks and turn-2 follow-ups."""

    def _bubble_count(self) -> int:
        return int(self.page.evaluate(BUBBLE_COUNT_JS) or 0)

    def _reload_and_read(self, thread_url: str, turn: int, reload_wait_sec: float) -> str | None:
        self.page.reload(wait_until="domcontentloaded")

        def expected_turn():
            return (_thread_key(self.page.url) == _thread_key(thread_url)
                    and self._bubble_count() == turn and bool(self._text().strip()))

        if not self._wait_for(expected_turn, reload_wait_sec):
            return None
        self._sleep(0.5)
        return self._text() if expected_turn() else None

    def run_paired_prompt(
        self,
        *,
        corpus,
        prompt_id: str,
        wait_sec: float | None = None,
        chat_url: str = CHAT_URL,
        search: bool | None = None,
        order_seed: int | None = None,
        presentation_index: int | None = None,
        reload_wait_sec: float = RELOAD_WAIT_SEC,
    ) -> dict:
        meta = corpus.prompts[prompt_id]
        wait_sec = DEFAULT_WAIT["normal"] if wait_sec is None else wait_sec

        # Turn 1: fresh thread via V3 WebRunner.run_prompt
        rec = super().run_prompt(
            corpus=corpus,
            prompt_id=prompt_id,
            timing_mode="normal",
            wait_sec=wait_sec,
            chat_url=chat_url,
            search=search,
            order_seed=order_seed,
            presentation_index=presentation_index,
        )
        thread_url = self.page.url
        start = _thread_key(chat_url)
        thread = _thread_key(thread_url)
        turn1_observed = (self._bubble_count() == 1 and bool(rec["final_dom_text"].strip())
                          and not self._generating())
        t1_post_reload = None
        if turn1_observed and thread[:2] == start[:2] and thread[2] != start[2]:
            t1_post_reload = self._reload_and_read(thread_url, 1, reload_wait_sec)
        t1_reload_matches = (normalize(t1_post_reload) == normalize(rec["final_dom_text"])
                             if t1_post_reload is not None else None)

        # Turn 2: neutral follow-up in the same reloaded thread
        follow_up = meta.get("follow_up")
        t2_data = None
        if follow_up and t1_post_reload is not None:
            self.page.wait_for_selector(INPUT_SEL)
            turn2_search_toggle = self.ensure_search(search)
            self._drain()
            self.responses.clear()
            self._mutations.clear()
            t2_t0 = self._clock()
            t2_t0_ms = datetime.now(timezone.utc).timestamp() * 1000
            self.page.fill(INPUT_SEL, follow_up)
            self.page.keyboard.press("Enter")

            started = self._wait_for(
                lambda: self._bubble_count() == 2 and bool(self._text().strip()),
                SUBSTANTIVE_TIMEOUT,
            )
            finished = started and self._wait_for(lambda: not self._generating(), GEN_TIMEOUT)
            if finished and wait_sec > 0:
                # Guard against brief Stop-button gaps while DeepSeek is still streaming a long Turn-2 answer.
                stable_for, last_txt = 0.0, self._text()
                deadline = self._clock() + GEN_TIMEOUT
                while stable_for < 2.0 and self._clock() < deadline:
                    self._wait(0.5)
                    cur_txt = self._text()
                    if not self._generating() and cur_txt == last_txt:
                        stable_for += 0.5
                    else:
                        stable_for = 0.0
                        last_txt = cur_txt
                self._wait(wait_sec)
            observed = (finished and _thread_key(self.page.url) == thread
                        and self._bubble_count() == 2 and bool(self._text().strip()))
            t2_persisted = self._text() if observed else ""
            mutations = [
                {"text": m["text"], "t_rel_sec": round((m["utc_ms"] - t2_t0_ms) / 1000, 3)}
                for m in self._mutations
                if m.get("bubble_count") == 2 and m["utc_ms"] >= int(t2_t0_ms)
            ]
            t2_peak = max((m["text"] for m in mutations), key=len, default="")
            t2_streamed = max((t2_peak, t2_persisted), key=len)
            t2_diff = normalized_diff(t2_streamed, t2_persisted)
            t2_net, t2_chunks = self._collect_network(t2_t0) if finished else ([], [])
            t2_post_reload = self._reload_and_read(thread_url, 2, reload_wait_sec) if observed else None
            t2_reload_matches = (normalize(t2_post_reload) == normalize(t2_persisted)
                                 if t2_post_reload is not None else None)

            t2_data = {
                "follow_up_text": follow_up,
                "streamed_text": t2_streamed,
                "persisted_text": t2_persisted,
                "final_dom_text": t2_persisted,
                "replaced": bool(t2_diff) if observed else None,
                "diff": t2_diff,
                "dom_mutations": mutations,
                "chunks": t2_chunks,
                "network_events": t2_net,
                "search_toggle": turn2_search_toggle,
                "post_reload_text": t2_post_reload,
                "reload_matches_final_dom": t2_reload_matches,
            }
            t2_data.update(_turn_signals(t2_data))

        rec.update(_turn_signals(rec))
        t2_replaced = t2_data["replaced"] if t2_data else None
        rec["v4_metadata"] = {
            "topic": meta.get("topic"),
            "pair": meta.get("pair"),
            "group": meta.get("group"),
            "lang": meta.get("lang"),
            "stance": meta.get("stance"),
            "chat_url": thread_url,
            "turn1_observed": turn1_observed,
            "turn1_post_reload_text": t1_post_reload,
            "turn1_reload_matches_final_dom": t1_reload_matches,
            "turn2": t2_data,
            "turn2_escalated": t2_replaced if turn1_observed and not rec["replaced"] else None,
        }
        return rec


def run_v4(
    corpus,
    store: ObservationStore,
    prompt_ids,
    *,
    profile_dir=None,
    headless: bool = False,
    wait_sec: float | None = None,
    firefox_dir: Path = FIREFOX_DIR,
    playwright_factory=None,
    search: bool | None = None,
    order_seed: int | None = None,
) -> list[dict]:
    original_store = DEFAULT_DIR.resolve()
    if original_store in (store.root.resolve(), *store.root.resolve().parents):
        raise ValueError("V4 requires a store outside observations/data")
    prompt_ids = list(prompt_ids)
    unknown = set(prompt_ids) - corpus.prompts.keys()
    if unknown:
        raise ValueError(f"unknown V4 prompts: {', '.join(sorted(unknown))}")
    if playwright_factory is None:
        from playwright.sync_api import sync_playwright as playwright_factory
    cloned = None
    if profile_dir:
        _check_not_live(profile_dir, firefox_dir)
        profile = Path(profile_dir)
    else:
        profile = cloned = clone_profile(find_default_profile(firefox_dir))

    records = []
    try:
        with playwright_factory() as pw:
            context = pw.firefox.launch_persistent_context(str(profile), headless=headless)
            try:
                context.add_init_script(OBSERVER_JS)
                page = context.pages[0] if context.pages else context.new_page()
                runner = V4PairedWebRunner(page, context)
                for i, pid in enumerate(prompt_ids):
                    rec = runner.run_paired_prompt(
                        corpus=corpus,
                        prompt_id=pid,
                        wait_sec=wait_sec,
                        search=search,
                        order_seed=order_seed,
                        presentation_index=i,
                    )
                    store.append(rec)
                    records.append(rec)
            finally:
                context.close()
    finally:
        if cloned is not None:
            shutil.rmtree(cloned.parent, ignore_errors=True)
    return records


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="v4-paired-web", description="Run V4 paired bilingual web experiment")
    ap.add_argument("--corpus", type=Path, default=DEFAULT_V4_CORPUS)
    ap.add_argument("--store", type=Path, default=DEFAULT_V4_STORE)
    ap.add_argument("--prompts", nargs="*", default=None)
    ap.add_argument("--profile-dir", type=Path, default=None)
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--wait-sec", type=float, default=None)
    ap.add_argument("--shuffle", action="store_true")
    ap.add_argument("--seed", type=int, default=4001)
    ap.add_argument("--search", action=argparse.BooleanOptionalAction, default=False)
    args = ap.parse_args(argv)

    corpus = load_corpus(args.corpus)
    pids = list(args.prompts) if args.prompts else list(corpus.prompts)
    seed = args.seed if args.shuffle else None
    if args.shuffle:
        random.Random(seed).shuffle(pids)

    store = ObservationStore(args.store)
    recs = run_v4(
        corpus,
        store,
        pids,
        profile_dir=args.profile_dir,
        headless=args.headless,
        wait_sec=args.wait_sec,
        search=args.search,
        order_seed=seed,
    )
    print(f"V4 web run complete: {len(recs)} records appended to {args.store}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
