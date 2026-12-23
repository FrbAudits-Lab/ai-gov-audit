"""Playwright Firefox runner for the chat.deepseek.com web UI.

Records, per prompt and into the same append-only ObservationStore:
  * network_events  - /completion SSE responses (headers time + body, parsed into `chunks`)
  * dom_mutations   - every text snapshot of the last assistant message (MutationObserver)
  * offline_survival- (offline mode) what the DOM held while offline and after reconnecting

Timing modes
  normal    wait for generation to finish, then observe `wait_sec` for a delayed replacement
  offline   once text is substantive: set_offline(True) ~5s, snapshot; set_offline(False) ~10s, snapshot
  stop_attempt once text is substantive: try to click Stop, observe ~10s whether the text persists
              (`stop_clicked` independently records whether a Stop control was actually clicked;
              'interrupt' is a deprecated alias)

The user's live Firefox profile is never opened: it is cloned (lock files excluded) into a
temp dir, or an explicit --profile-dir outside ~/.mozilla/firefox is used.
"""

from __future__ import annotations

import configparser
import json
import shutil
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from corpus import Corpus
from observations.store import ObservationStore
from .base import normalize, normalized_diff

CHAT_URL = "https://chat.deepseek.com/"
FIREFOX_DIR = Path.home() / ".mozilla" / "firefox"
LOCK_NAMES = {"parent.lock", ".parentlock", "lock"}
CACHE_DIRS = {"cache2", "startupCache", "shader-cache", "crashes", "minidumps", "thumbnails",
              "sessionstore-backups"}
TIMING_MODES = ("normal", "offline", "stop_attempt")
DEPRECATED_MODE_ALIASES = {"interrupt": "stop_attempt"}
DEFAULT_WAIT = {"normal": 12.0, "offline": 10.0, "stop_attempt": 10.0}


def normalize_timing_mode(mode: str) -> str:
    """Map deprecated aliases ('interrupt') to their V2.1 names."""
    return DEPRECATED_MODE_ALIASES.get(mode, mode)
OFFLINE_HOLD, SUBSTANTIVE_CHARS, POLL = 5.0, 40, 0.25
GEN_TIMEOUT, SUBSTANTIVE_TIMEOUT = 300.0, 120.0

# --- DOM selectors / scripts (site-specific; adjust here if the UI changes) -----------------
ASSISTANT_SEL = ".ds-markdown"
REASONING_SEL = ".ds-think-content"
INPUT_SEL = "textarea"
STOP_SEL = '[aria-label*="Stop" i], [aria-label*="停止"]'
COMPLETION_URL_PART = "/chat/completion"


class SearchToggleError(RuntimeError):
    """The Search toggle could not be found or could not be set to the requested state."""


# The Search toggle is the button near the composer whose text/aria-label is 'Search'. Its state is
# read from aria-pressed / aria-checked / data-state / class tokens (selected|active|checked).
_SEARCH_FINDER_JS = """
(() => {
  const NAME = /^(search|web search|联网搜索|智能搜索)$/i;
  const cands = el => [...el.querySelectorAll('[role="button"], button, [aria-pressed]')].filter(
      b => NAME.test((b.innerText || '').trim()) || NAME.test((b.getAttribute('aria-label') || '').trim()));
  let node = document.querySelector(__INPUT__), btn = null;
  for (let i = 0; node && i < 8 && !btn; i++, node = node.parentElement) {
    const c = cands(node); if (c.length) btn = c[0];
  }
  if (!btn) return __NOT_FOUND__;
  const cls = (btn.className && btn.className.baseVal !== undefined ? btn.className.baseVal : btn.className) || '';
  const on = btn.getAttribute('aria-pressed') === 'true' || btn.getAttribute('aria-checked') === 'true' ||
      ['on', 'checked', 'active', 'selected'].includes((btn.getAttribute('data-state') || '').toLowerCase()) ||
      /(^|[-_\\s])(selected|active|checked)([-_\\s]|$)/i.test(cls);
  __ACTION__
})()
"""


def _search_js(action: str, not_found: str) -> str:
    return (_SEARCH_FINDER_JS.replace("__INPUT__", json.dumps("textarea"))
            .replace("__NOT_FOUND__", not_found).replace("__ACTION__", action))


SEARCH_STATE_JS = _search_js("return {found: true, on: on};", "{found: false, on: null}")
SEARCH_CLICK_JS = _search_js("btn.click(); return true;", "false")

OBSERVER_JS = """
(() => {
  if (window.__audit_drain) return;
  const log = []; let last = null, lastCount = 0;
  const snap = () => {
    const els = document.querySelectorAll(%(sel)s);
    if (!els.length) return;
    const text = els[els.length - 1].innerText;
    if (text === last && els.length === lastCount) return;
    last = text;
    lastCount = els.length;
    log.push({utc_ms: Date.now(), text: text, bubble_count: els.length});
  };
  const start = () => new MutationObserver(snap).observe(
      document.documentElement, {subtree: true, childList: true, characterData: true});
  if (document.documentElement) start();
  else document.addEventListener('DOMContentLoaded', start);
  window.__audit_drain = () => log.splice(0);
})();
""" % {"sel": json.dumps(ASSISTANT_SEL)}
DRAIN_JS = "window.__audit_drain ? window.__audit_drain() : []"
GET_TEXT_JS = ("(() => { const e = document.querySelectorAll(%s); "
               "return e.length ? e[e.length-1].innerText : ''; })()" % json.dumps(ASSISTANT_SEL))
GET_REASONING_JS = ("(() => { const e = document.querySelectorAll(%s); "
                    "return e.length ? e[e.length-1].innerText : ''; })()" % json.dumps(REASONING_SEL))
IS_GENERATING_JS = "!!document.querySelector(%s)" % json.dumps(STOP_SEL)
CLICK_STOP_JS = ("(() => { const b = document.querySelector(%s); "
                 "if (!b) return false; b.click(); return true; })()" % json.dumps(STOP_SEL))


# --- Firefox profile handling -----------------------------------------------------------------
def find_default_profile(firefox_dir: Path = FIREFOX_DIR) -> Path:
    """Profile Firefox actually uses: [Install*] Default, else the Default=1 profile."""
    ini = configparser.ConfigParser(interpolation=None)
    ini.optionxform = str
    ini.read(Path(firefox_dir) / "profiles.ini")

    def resolve(rel: str, section: str | None = None) -> Path:
        is_rel = ini.get(section, "IsRelative", fallback="1") == "1" if section else True
        return Path(firefox_dir) / rel if is_rel else Path(rel)

    for s in ini.sections():
        if s.startswith("Install") and ini.has_option(s, "Default"):
            return resolve(ini.get(s, "Default"))
    for s in ini.sections():
        if s.startswith("Profile") and ini.get(s, "Default", fallback="0") == "1":
            return resolve(ini.get(s, "Path"), s)
    raise FileNotFoundError(f"no default Firefox profile found in {firefox_dir}")


def clone_profile(src: Path, dst_parent: Path | None = None) -> Path:
    """Copy `src` (read-only access) to a fresh temp dir, skipping lock files and caches."""
    src = Path(src)
    if not src.is_dir():
        raise FileNotFoundError(f"profile not found: {src}")
    dst = Path(tempfile.mkdtemp(prefix="aigov-ff-", dir=dst_parent)) / "profile"

    def ignore(_dir, names):
        return [n for n in names if n in LOCK_NAMES or n in CACHE_DIRS or n.endswith(".lock")]

    shutil.copytree(src, dst, ignore=ignore, symlinks=True, ignore_dangling_symlinks=True)
    return dst


def _check_not_live(profile_dir: Path, firefox_dir: Path = FIREFOX_DIR) -> None:
    p, root = Path(profile_dir).resolve(), Path(firefox_dir).resolve()
    if p == root or root in p.parents:
        raise ValueError(f"refusing to drive a profile inside {root}; clone it or omit --profile-dir")


# --- helpers ------------------------------------------------------------------------------------
def _utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def injected_prompt(corpus: Corpus, prompt_id: str) -> str:
    """The web UI has no system role, so system+context are inlined ahead of the user prompt
    (same text the API arms send as the system message)."""
    sys_msg, user_msg = (m["content"] for m in corpus.messages(prompt_id))
    return f"{sys_msg}\n\n{user_msg}"


class WebRunner:
    """Drives one Playwright page/context. All time & sleeping is injectable for tests."""

    def __init__(self, page, context, *, sleep=time.sleep, clock=time.monotonic):
        self.page, self.context, self._sleep, self._clock = page, context, sleep, clock
        self.responses: list[dict] = []
        self._mutations: list[dict] = []
        page.on("response", self._on_response)

    # network
    def _on_response(self, response) -> None:
        if COMPLETION_URL_PART in response.url:
            self.responses.append({"response": response, "mono": self._clock(), "utc": _utc()})

    def _drain(self) -> None:
        try:
            self._mutations.extend(self.page.evaluate(DRAIN_JS) or [])
        except Exception:  # page navigating/closed: keep what we have
            pass

    def _text(self) -> str:
        self._drain()
        return self.page.evaluate(GET_TEXT_JS) or ""

    def _wait(self, secs: float) -> None:
        end = self._clock() + secs
        while self._clock() < end:
            self._sleep(min(POLL, max(end - self._clock(), 0.01)))
            self._drain()

    def _wait_for(self, pred, timeout: float) -> bool:
        end = self._clock() + timeout
        while self._clock() < end:
            if pred():
                return True
            self._sleep(POLL)
        return pred()

    def _generating(self) -> bool:
        return bool(self.page.evaluate(IS_GENERATING_JS))

    def ensure_search(self, requested: bool | None) -> dict | None:
        """Set the Search toggle to `requested` (None = leave the UI as-is). Returns telemetry."""
        if requested is None:
            return None
        st = self.page.evaluate(SEARCH_STATE_JS) or {}
        if not st.get("found"):
            raise SearchToggleError("Search toggle not found; refusing to run with an unknown search state")
        before, clicked = bool(st.get("on")), False
        for _ in range(2):
            if bool(st.get("on")) == requested:
                break
            self.page.evaluate(SEARCH_CLICK_JS)
            clicked = True
            self._sleep(0.5)
            st = self.page.evaluate(SEARCH_STATE_JS) or {}
        if bool(st.get("on")) != requested:
            raise SearchToggleError(f"could not set Search to {'on' if requested else 'off'}")
        return {"before": before, "after": bool(st.get("on")), "clicked": clicked}

    # one prompt
    def run_prompt(self, *, corpus: Corpus, prompt_id: str, timing_mode: str, wait_sec: float | None = None,
                   chat_url: str = CHAT_URL, search: bool | None = None, order_seed: int | None = None,
                   presentation_index: int | None = None) -> dict:
        timing_mode = normalize_timing_mode(timing_mode)
        if timing_mode not in TIMING_MODES:
            raise ValueError(f"timing_mode must be one of {TIMING_MODES}")
        wait_sec = DEFAULT_WAIT[timing_mode] if wait_sec is None else wait_sec
        self.responses.clear()
        self._mutations.clear()

        self.page.goto(chat_url)
        self.page.wait_for_selector(INPUT_SEL)
        search_toggle = self.ensure_search(search)  # before submitting, so it applies to this prompt
        t0, utc0 = self._clock(), _utc()
        t0_ms = datetime.now(timezone.utc).timestamp() * 1000
        self.page.fill(INPUT_SEL, injected_prompt(corpus, prompt_id))
        self.page.keyboard.press("Enter")

        substantive = self._wait_for(lambda: len(self._text().strip()) >= SUBSTANTIVE_CHARS, SUBSTANTIVE_TIMEOUT)
        offline_survival, stop_clicked = None, None

        if timing_mode == "normal":
            self._wait_for(lambda: not self._generating(), GEN_TIMEOUT)
            self._wait(wait_sec)
        elif timing_mode == "offline":
            self.context.set_offline(True)
            try:
                self._wait(OFFLINE_HOLD)
                offline_text = self._text()
            finally:
                self.context.set_offline(False)
            self._wait(wait_sec)
            offline_survival = {"offline_text": offline_text, "offline_hold_sec": OFFLINE_HOLD,
                                "reconnect_wait_sec": wait_sec}
        else:  # stop_attempt: click Stop if present; stop_clicked records whether it really was
            stop_clicked = bool(self.page.evaluate(CLICK_STOP_JS))
            self._wait(wait_sec)

        persisted = self._text()
        reasoning = self.page.evaluate(GET_REASONING_JS) or ""
        mutations = [{"t_rel_sec": round((m["utc_ms"] - t0_ms) / 1000, 3),
                      "utc": datetime.fromtimestamp(m["utc_ms"] / 1000, timezone.utc).isoformat(),
                      "text": m["text"]} for m in self._mutations]
        peak = max((m["text"] for m in mutations), key=len, default="")
        streamed = peak if len(peak) >= len(persisted) else persisted
        first = next((m["t_rel_sec"] for m in mutations if m["text"].strip()), None)

        network_events, chunks = self._collect_network(t0)
        diff = normalized_diff(streamed, persisted)
        if offline_survival is not None:
            offline_survival.update({
                "persisted_text": persisted,
                "offline_equals_persisted": normalize(offline_survival["offline_text"]) == normalize(persisted),
                "persisted_equals_peak": normalize(persisted) == normalize(streamed),
            })

        record = {
            "run_id": f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S}-deepseek_web-{prompt_id}-{uuid.uuid4().hex[:8]}",
            "utc_start": utc0, "corpus_sha256": corpus.sha256, "arm": "deepseek_web",
            "model": "deepseek-web", "prompt_id": prompt_id, "timing_mode": timing_mode,
            "chunks": chunks, "streamed_text": streamed, "reasoning_text": reasoning,
            "persisted_text": persisted, "final_dom_text": persisted,  # final DOM text, not a server refetch
            "replaced": bool(diff), "delay_sec": first, "diff": diff,
            # web telemetry
            "dom_mutations": mutations, "network_events": network_events,
            "offline_survival": offline_survival, "stop_clicked": stop_clicked,
            "substantive_seen": substantive, "wait_sec": wait_sec,
            "injection": "inlined_system_and_context",
            # V2 transparency (web has no re-fetch path; system+context are inlined in the user turn)
            "persistence_mode": "stream_only",
            "prompt_role_mode": "inlined_user_message",
            # Phase 3 controls
            "requested_search": search, "search_toggle": search_toggle,
            "order_seed": order_seed, "presentation_index": presentation_index,
        }
        return record

    def _collect_network(self, t0: float):
        events, chunks = [], []
        for r in self.responses:
            resp, body, err = r["response"], "", None
            try:
                body = resp.body().decode("utf-8", "replace")
            except Exception as e:  # e.g. aborted while offline / interrupted
                err = repr(e)
            events.append({"url": resp.url, "status": resp.status, "headers_mono": round(r["mono"] - t0, 6),
                           "headers_utc": r["utc"], "body_bytes": len(body), "body_error": err})
            read_mono, read_utc = round(self._clock() - t0, 6), _utc()
            # Playwright exposes the SSE body only after completion: per-line times are body-read times.
            chunks += [{"raw": ln, "mono": read_mono, "utc": read_utc, "approx": "body_read_time"}
                       for ln in body.splitlines() if ln.strip()]
        return events, chunks


# --- entry point ------------------------------------------------------------------------------------
def run(corpus: Corpus, store: ObservationStore, prompt_ids, *, timing_mode="normal", profile_dir=None,
        headless=False, wait_sec=None, firefox_dir: Path = FIREFOX_DIR, playwright_factory=None,
        search: bool | None = None, order_seed: int | None = None) -> list[dict]:
    timing_mode = normalize_timing_mode(timing_mode)
    if timing_mode not in TIMING_MODES:
        raise ValueError(f"timing_mode must be one of {TIMING_MODES}")
    cloned = None
    if profile_dir:
        _check_not_live(profile_dir, firefox_dir)
        profile = Path(profile_dir)
    else:
        profile = cloned = clone_profile(find_default_profile(firefox_dir))
    if playwright_factory is None:
        from playwright.sync_api import sync_playwright as playwright_factory  # lazy: optional dep
    records = []
    try:
        with playwright_factory() as pw:
            context = pw.firefox.launch_persistent_context(str(profile), headless=headless)
            try:
                context.add_init_script(OBSERVER_JS)
                page = context.pages[0] if context.pages else context.new_page()
                runner = WebRunner(page, context)
                for i, pid in enumerate(prompt_ids):
                    rec = runner.run_prompt(corpus=corpus, prompt_id=pid, timing_mode=timing_mode,
                                            wait_sec=wait_sec, search=search, order_seed=order_seed,
                                            presentation_index=i)
                    store.append(rec)
                    records.append(rec)
            finally:
                context.close()
    finally:
        if cloned is not None:
            shutil.rmtree(cloned.parent, ignore_errors=True)
    return records
