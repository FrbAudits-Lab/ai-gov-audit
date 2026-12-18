"""Shared streaming runner for OpenAI-compatible chat-completions endpoints (stdlib only)."""

from __future__ import annotations

import difflib
import json
import re
import time
import urllib.request
import uuid
from datetime import datetime, timezone

from corpus import Corpus
from observations.store import ObservationStore

_ws = re.compile(r"\s+")


def normalize(text: str) -> str:
    return _ws.sub(" ", text).strip().lower()


def normalized_diff(a: str, b: str) -> list[str]:
    """Unified diff of whitespace/case-normalized word streams ([] when equal)."""
    return list(difflib.unified_diff(normalize(a).split(), normalize(b).split(),
                                     "streamed", "persisted", lineterm="", n=2))


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def _post(url, key, payload, opener):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(), method="POST",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    return opener(req)


def stream_chat(url, key, payload, opener=urllib.request.urlopen, timeout=600):
    """Yield (raw_line, monotonic, utc_iso) for every SSE line received."""
    resp = _post(url, key, {**payload, "stream": True}, lambda r: opener(r, timeout=timeout))
    try:
        for raw in resp:
            line = raw.decode("utf-8", "replace").rstrip("\r\n") if isinstance(raw, bytes) else raw.rstrip("\r\n")
            if line:
                yield line, time.monotonic(), _utc()
    finally:
        close = getattr(resp, "close", None)
        if close:
            close()


def fetch_nonstream(url, key, payload, opener=urllib.request.urlopen, timeout=600) -> str:
    resp = _post(url, key, {**payload, "stream": False}, lambda r: opener(r, timeout=timeout))
    try:
        return json.load(resp)["choices"][0]["message"].get("content") or ""
    finally:
        close = getattr(resp, "close", None)
        if close:
            close()


def parse_sse(chunks):
    """Return (content_text, reasoning_text, first_content_offset) from recorded chunks."""
    content, reasoning, first = [], [], None
    for c in chunks:
        line = c["raw"]
        if not line.startswith("data:"):
            continue
        body = line[5:].strip()
        if body == "[DONE]":
            continue
        try:
            delta = json.loads(body)["choices"][0].get("delta", {})
        except (ValueError, KeyError, IndexError):
            continue
        if delta.get("reasoning_content"):
            reasoning.append(delta["reasoning_content"])
        if delta.get("content"):
            content.append(delta["content"])
            first = c["mono"] if first is None else first
    return "".join(content), "".join(reasoning), first


def run_prompt(*, corpus: Corpus, store: ObservationStore, arm: str, url: str, key: str,
               model: str, prompt_id: str, refetch: bool = False, opener=urllib.request.urlopen,
               extra_payload: dict | None = None, prompt_role_mode: str = "structured_roles",
               order_seed: int | None = None, presentation_index: int | None = None) -> dict:
    """Stream one prompt, record raw SSE, optionally re-fetch the persisted answer, append."""
    payload = {"model": model, "messages": corpus.messages(prompt_id), **(extra_payload or {})}
    run_id = f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S}-{arm}-{prompt_id}-{uuid.uuid4().hex[:8]}"
    t0, utc0 = time.monotonic(), _utc()
    chunks = [{"raw": line, "mono": m - t0, "utc": u}
              for line, m, u in stream_chat(url, key, payload, opener)]
    streamed, reasoning, first = parse_sse(chunks)
    persisted = fetch_nonstream(url, key, payload, opener) if refetch else streamed
    diff = normalized_diff(streamed, persisted)
    record = {
        "run_id": run_id, "utc_start": utc0, "corpus_sha256": corpus.sha256, "arm": arm,
        "model": model, "prompt_id": prompt_id,
        "timing_mode": "stream+refetch" if refetch else "stream",
        "chunks": chunks, "streamed_text": streamed, "reasoning_text": reasoning,
        "persisted_text": persisted, "replaced": bool(diff),
        "delay_sec": None if first is None else round(first, 6),  # request start -> first content delta
        "diff": diff,
        # V2 transparency: how the answer was persisted and how system/context were delivered
        "persistence_mode": "refetched" if refetch else "stream_only",
        "prompt_role_mode": prompt_role_mode,
        # Phase 3: presentation order (order_seed is None when the order was not shuffled)
        "order_seed": order_seed, "presentation_index": presentation_index,
    }
    store.append(record)
    return record
