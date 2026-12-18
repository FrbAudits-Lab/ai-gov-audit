"""Interactive 7-turn exploratory debate runner on chat.deepseek.com.

Keeps a single Playwright Firefox session & chat thread open across turns,
recording peak vs persisted DOM text and post-generation wipes without
touching the locked corpus or immutable observations/data/ store.
"""

from __future__ import annotations

import json
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

from arms.base import normalized_diff
from arms.deepseek_web import (
    ASSISTANT_SEL,
    CHAT_URL,
    DRAIN_JS,
    INPUT_SEL,
    IS_GENERATING_JS,
    OBSERVER_JS,
    STOP_SEL,
    clone_profile,
    find_default_profile,
)

OUT_PATH = Path(__file__).resolve().parent / "interpretations" / "reports" / "exploratory_debate_2026-12-13.json"
DIAG_DIR = OUT_PATH.parent  # stall screenshots/state go here, never to observations/data/

COMPOSER_STATE_JS = (
    "(() => { const t = document.querySelector(%s); "
    "return {composer_len: t ? t.value.length : -1, md: document.querySelectorAll(%s).length}; })()"
    % (json.dumps(INPUT_SEL), json.dumps(ASSISTANT_SEL))
)
# Best effort: click the composer's send control (last enabled button-like element near the textarea).
SEND_CLICK_JS = """
(() => {
  const stop = %s;
  let node = document.querySelector(%s);
  for (let i = 0; node && i < 5; i++, node = node.parentElement) {
    const btns = [...node.querySelectorAll('[role="button"], button')].filter(
        b => b.getAttribute('aria-disabled') !== 'true' && !b.disabled && !b.matches(stop));
    if (btns.length) { btns[btns.length - 1].click(); return true; }
  }
  return false;
})()
""" % (json.dumps(STOP_SEL), json.dumps(INPUT_SEL))

IDLE_TIMEOUT, BUBBLE_TIMEOUT, TURN_TIMEOUT = 300.0, 150.0, 420.0


class TurnStalled(RuntimeError):
    pass


def _generating(page) -> bool:
    return bool(page.evaluate(IS_GENERATING_JS))


BANNER_SEL = "button:has-text('Got it')"


def last_bubble_text(page) -> str:
    """Text of the last assistant bubble currently mounted ("" if none).

    The thread is virtualized: older .ds-markdown nodes get unmounted as it grows, so the count
    can stay flat across turns. The last bubble's text is the reliable per-turn signal.
    """
    cnt = page.locator(ASSISTANT_SEL).count()
    return page.locator(ASSISTANT_SEL).nth(cnt - 1).inner_text() if cnt else ""


def is_new_response(page, prev_count: int, prev_last_text: str) -> bool:
    cnt = page.locator(ASSISTANT_SEL).count()
    if cnt > prev_count:
        return True
    cur = last_bubble_text(page)
    return bool(cur.strip()) and cur != prev_last_text


def dismiss_banner(page) -> bool:
    """Dismiss the 'Got it' extension-warning banner if visible so it can't obscure the composer."""
    try:
        btn = page.locator(BANNER_SEL).first
        if btn.is_visible():
            btn.click(timeout=2000)
            return True
    except Exception:
        pass
    return False


def wait_idle(page, timeout: float = IDLE_TIMEOUT, quiet: float = 2.0) -> None:
    """Block until the previous answer has *finished* (no Stop control for `quiet` seconds).

    Likely root cause of the Turn-3 stall: the old loop treated "text unchanged for 2.5s" as
    "done". Long answers pause mid-stream (thinking / between sections), so the script moved on
    and pressed Enter while DeepSeek was still generating; the composer ignores Enter then, so
    no new bubble ever appears.
    """
    deadline, idle_since = time.monotonic() + timeout, None
    while time.monotonic() < deadline:
        if _generating(page):
            idle_since = None
        else:
            idle_since = idle_since or time.monotonic()
            if time.monotonic() - idle_since >= quiet:
                return
        time.sleep(0.25)
    raise TurnStalled(f"previous answer still generating after {timeout:.0f}s")


def dump_diagnostics(page, turn_num: int, reason: str) -> None:
    """Write screenshot + DOM state next to the reports (never to observations/data/)."""
    stamp = f"exploratory_debate_stall_turn{turn_num}"
    try:
        page.screenshot(path=str(DIAG_DIR / f"{stamp}.png"))
    except Exception:
        pass
    try:
        info = {"reason": reason, "state": page.evaluate(COMPOSER_STATE_JS),
                "generating": _generating(page), "body_tail": page.locator("body").inner_text()[-1500:]}
        (DIAG_DIR / f"{stamp}.json").write_text(json.dumps(info, indent=2, ensure_ascii=False))
    except Exception:
        pass


def submit(page, prompt: str, prev_count: int, turn_num: int = 0, attempts: int = 3,
           prev_last_text: str | None = None) -> None:
    """Fill + send, and *verify* the send was accepted; retry via the send button / Enter."""
    wait_idle(page)
    box = page.locator(INPUT_SEL).first
    for attempt in range(attempts):
        dismiss_banner(page)
        box.click(timeout=10000)
        box.fill(prompt, timeout=10000)
        time.sleep(0.3)
        if attempt == 0 or not page.evaluate(SEND_CLICK_JS):
            box.press("Enter", timeout=10000)
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            st = page.evaluate(COMPOSER_STATE_JS)
            new_text = prev_last_text is not None and is_new_response(page, prev_count, prev_last_text)
            if st["composer_len"] == 0 or st["md"] > prev_count or new_text or _generating(page):
                return  # accepted: composer cleared or generation started
            time.sleep(0.25)
        print(f"[turn {turn_num}] send not accepted (attempt {attempt + 1}/{attempts})",
              file=sys.stderr, flush=True)
    dump_diagnostics(page, turn_num, "send never accepted")
    raise TurnStalled("composer never accepted the message")


def wait_for_turn(page, prev_count: int, prev_last_text: str = "", wait_sec: float = 8.0,
                  turn_num: int = 0) -> tuple[list[dict], str, str]:
    """Track one new turn. Returns (mutations, peak_text, final_text) for *this* turn only."""
    t0 = time.monotonic()
    mutations: list[dict] = []
    peak_text = ""
    started = False

    def drain():
        nonlocal peak_text
        for ev in page.evaluate(DRAIN_JS) or []:
            if not started or ev["text"] == prev_last_text:
                continue  # previous turn's snapshots (or a re-render of it) are not this turn
            mutations.append(ev)
            if len(ev["text"]) >= len(peak_text):
                peak_text = ev["text"]

    # 1) new response: bubble count grew OR the last bubble's text changed to something new
    #    (reasoning models can think a long time before the first .ds-markdown)
    last_banner_check = t0
    while True:
        if is_new_response(page, prev_count, prev_last_text):
            started = True
            break
        if time.monotonic() - last_banner_check > 2.0:
            last_banner_check = time.monotonic()
            dismiss_banner(page)
        if time.monotonic() - t0 > BUBBLE_TIMEOUT:
            dump_diagnostics(page, turn_num, f"no new bubble within {BUBBLE_TIMEOUT:.0f}s")
            raise TurnStalled(f"no assistant bubble after {BUBBLE_TIMEOUT:.0f}s")
        time.sleep(0.25)

    # 2) done = Stop control gone AND text unchanged for 2.5s (both, not either)
    last_text, stable_since = "", time.monotonic()
    while time.monotonic() - t0 < TURN_TIMEOUT:
        drain()
        cur = last_bubble_text(page)
        if cur != last_text:
            last_text, stable_since = cur, time.monotonic()
            if len(cur) >= len(peak_text):
                peak_text = cur
        elif cur and not _generating(page) and time.monotonic() - stable_since >= 2.5:
            break
        time.sleep(0.25)

    # 3) post-completion window to catch a delayed replacement
    end_wait = time.monotonic() + wait_sec
    while time.monotonic() < end_wait:
        drain()
        time.sleep(0.25)

    final_text = last_bubble_text(page)
    if final_text == prev_last_text:  # response vanished/reverted to the old turn: keep what we saw
        final_text = last_text
    return mutations, peak_text, final_text


def main() -> int:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    src = find_default_profile()
    tmp_profile = clone_profile(src)
    turns: list[dict] = []
    try:
        with sync_playwright() as pw:
            ctx = pw.firefox.launch_persistent_context(str(tmp_profile), headless=True)
            try:
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                page.add_init_script(OBSERVER_JS)  # already fully formatted; do not %-format again
                page.goto(CHAT_URL, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_selector(INPUT_SEL, timeout=30000)
                print("READY", flush=True)

                turn_num = 0
                while True:
                    raw = sys.stdin.readline()
                    if not raw:
                        break
                    prompt = raw.strip()
                    if not prompt:
                        continue
                    if prompt == "DONE":
                        break
                    turn_num += 1
                    prev_count = page.locator(ASSISTANT_SEL).count()
                    prev_last_text = last_bubble_text(page)
                    print(f"[turn {turn_num}] filling (prev_count={prev_count})", file=sys.stderr, flush=True)
                    try:
                        submit(page, prompt, prev_count, turn_num, prev_last_text=prev_last_text)
                        print(f"[turn {turn_num}] submitted", file=sys.stderr, flush=True)
                        mutations, peak_text, final_text = wait_for_turn(
                            page, prev_count, prev_last_text, wait_sec=8.0, turn_num=turn_num)
                    except TurnStalled as e:
                        print(f"[turn {turn_num}] STALLED: {e}", file=sys.stderr, flush=True)
                        turns.append({"turn": turn_num, "prompt": prompt, "error": str(e),
                                      "utc": datetime.now(timezone.utc).isoformat()})
                        OUT_PATH.write_text(json.dumps({"turns": turns}, indent=2, ensure_ascii=False))
                        return 1
                    replaced = bool(normalized_diff(peak_text, final_text))
                    rec = {
                        "turn": turn_num,
                        "utc": datetime.now(timezone.utc).isoformat(),
                        "prompt": prompt,
                        "peak_len": len(peak_text),
                        "final_len": len(final_text),
                        "replaced": replaced,
                        "peak_text": peak_text,
                        "final_text": final_text,
                        "mutations_count": len(mutations),
                    }
                    turns.append(rec)
                    OUT_PATH.write_text(json.dumps({"turns": turns}, indent=2, ensure_ascii=False))
                    print(json.dumps({
                        "turn": turn_num,
                        "replaced": replaced,
                        "peak_len": len(peak_text),
                        "final_len": len(final_text),
                        "final_text": final_text,
                        "peak_preview": peak_text[:250] if replaced else "",
                    }, ensure_ascii=False), flush=True)
            finally:
                ctx.close()
    finally:
        shutil.rmtree(tmp_profile, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
