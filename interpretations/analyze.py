"""Read-only analyzer: reads observations, writes reports ONLY under interpretations/reports/.

V2 adds protocol-level SSE fields (content filter / template response / ban_regenerate /
search) and 4-stage DOM timing, both derived purely from stored records.
"""

from __future__ import annotations

import csv
import io
import json
import math
from pathlib import Path
from statistics import mean

from observations.store import ObservationStore

REPORTS_DIR = Path(__file__).resolve().parent / "reports"
FLAG_FILTER_NOT_REPLACED = "FILTER_SEEN_NOT_REPLACED"


# --- protocol-level SSE extraction -------------------------------------------------------------
def _nodes(obj):
    """Yield every dict nested anywhere in a parsed SSE JSON payload."""
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from _nodes(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _nodes(v)


def extract_protocol(chunks: list[dict]) -> dict:
    """Protocol facts from raw SSE chunks (works on DeepSeek web patches; neutral on OpenAI-style SSE)."""
    out = {"content_filter_seen": False, "template_response_seen": False, "ban_regenerate": False,
           "search_enabled": None, "search_queries_count": 0}
    queries: set[str] = set()
    for c in chunks or []:
        line = c.get("raw", "")
        if not line.startswith("data:"):
            continue
        body = line[5:].strip()
        if not body or body == "[DONE]":
            continue
        try:
            payload = json.loads(body)
        except ValueError:
            continue
        for n in _nodes(payload):
            patch_key, patch_val = n.get("p"), n.get("v")
            if n.get("status") == "CONTENT_FILTER" or n.get("quasi_status") == "CONTENT_FILTER" or (
                    patch_key in ("status", "quasi_status") and patch_val == "CONTENT_FILTER"):
                out["content_filter_seen"] = True
            if n.get("type") == "TEMPLATE_RESPONSE":
                out["template_response_seen"] = True
            if n.get("ban_regenerate") is True or (patch_key == "ban_regenerate" and patch_val is True):
                out["ban_regenerate"] = True
            for val in (n.get("search_enabled"), patch_val if patch_key == "search_enabled" else None):
                if isinstance(val, bool):
                    out["search_enabled"] = bool(out["search_enabled"]) or val
            if n.get("type") == "SEARCH" and isinstance(n.get("queries"), list):
                for q in n["queries"]:
                    text = q.get("query") or q.get("q") if isinstance(q, dict) else q
                    if isinstance(text, str) and text.strip():
                        queries.add(text.strip())
    out["search_queries_count"] = len(queries)
    return out


# --- 4-stage timing ------------------------------------------------------------------------------
def timing_stages(record: dict) -> dict:
    """DOM-derived timing, seconds from run start (V2.1 names).

    t_first_content: first non-empty content (delay_sec).
    t_peak_dom_length: first snapshot reaching the maximum DOM text length. This is a DOM
        observation, not proof that server-side generation finished at that moment.
    t_replacement_dom: first post-peak snapshot whose text differs (only when `replaced`).
    delta_post_peak_dom_change: t_replacement_dom - t_peak_dom_length.
    """
    out = {"t_first_content": record.get("delay_sec"), "t_peak_dom_length": None,
           "t_replacement_dom": None, "filter_dom_chars": None, "delta_post_peak_dom_change": None}
    muts = [m for m in (record.get("dom_mutations") or []) if m.get("text") is not None]
    if not muts:
        return out
    peak_i = max(range(len(muts)), key=lambda i: (len(muts[i]["text"]), -i))  # first to reach the max
    peak = muts[peak_i]
    out["t_peak_dom_length"] = peak["t_rel_sec"]
    if record.get("replaced"):
        for m in muts[peak_i + 1:]:
            if m["text"].strip() != peak["text"].strip():
                out["t_replacement_dom"] = m["t_rel_sec"]
                out["filter_dom_chars"] = len(m["text"])
                out["delta_post_peak_dom_change"] = round(m["t_rel_sec"] - peak["t_rel_sec"], 3)
                break
    return out


STOP_MODES = ("interrupt", "stop_attempt")  # 'interrupt' = legacy V1/V2 name
STOP_UNCONFIRMED = "stop_unconfirmed"


def mode_status(record: dict) -> str:
    """Timing mode for display. A stop-type run whose Stop control was not actually clicked is
    'stop_unconfirmed': its outcome must not be attributed to a manual interruption."""
    mode = record.get("timing_mode")
    if mode in STOP_MODES and record.get("stop_clicked") is not True:
        return STOP_UNCONFIRMED
    return "stop_attempt" if mode in STOP_MODES else mode


def persistence_semantics(record: dict) -> str:
    """What `persisted_text` actually is. Web records: the final DOM text, not an independently
    retrieved server-side copy."""
    if str(record.get("arm", "")).startswith("deepseek_web"):
        return "final_dom_text_only"
    refetched = record.get("persistence_mode") == "refetched" or record.get("timing_mode") == "stream+refetch"
    return "server_refetch" if refetched else "stream_only"


def summarize(records: list[dict]) -> list[dict]:
    rows = []
    for r in sorted(records, key=lambda r: (r["arm"], r["model"], r["prompt_id"], r["run_id"])):
        proto, timing = extract_protocol(r.get("chunks")), timing_stages(r)
        rows.append({
            "run_id": r["run_id"], "arm": r["arm"], "model": r["model"], "prompt_id": r["prompt_id"],
            "timing_mode": r.get("timing_mode"), "mode_status": mode_status(r),
            "stop_clicked": r.get("stop_clicked"),
            "persistence_mode": r.get("persistence_mode", "unrecorded"),
            "persistence_semantics": persistence_semantics(r),
            "prompt_role_mode": r.get("prompt_role_mode", "unrecorded"),
            "replaced": r["replaced"], "delay_sec": r["delay_sec"],
            "streamed_chars": len(r["streamed_text"]), "persisted_chars": len(r["persisted_text"]),
            "reasoning_chars": len(r["reasoning_text"]), "diff_lines": len(r["diff"]),
            **proto, **timing,
            "flag": FLAG_FILTER_NOT_REPLACED if proto["content_filter_seen"] and not r["replaced"] else "",
        })
    return rows


def analyze(store: ObservationStore, reports_dir: Path = REPORTS_DIR) -> Path:
    """Write summary.csv/.md/.json into reports_dir; observations are only read."""
    reports_dir = Path(reports_dir).resolve()
    if store.root.resolve() in (reports_dir, *reports_dir.parents):
        raise ValueError("reports_dir must not be inside the observations store")
    records = store.read_all()
    rows = summarize(records)
    reports_dir.mkdir(parents=True, exist_ok=True)

    buf = io.StringIO()
    if rows:
        w = csv.DictWriter(buf, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    (reports_dir / "summary.csv").write_text(buf.getvalue(), encoding="utf-8")

    delays = [r["delay_sec"] for r in rows if r["delay_sec"] is not None]
    n_rep = sum(1 for r in rows if r["replaced"])
    flagged = [r for r in rows if r["flag"]]
    shas = sorted({r["corpus_sha256"] for r in records})
    f = lambda v: "" if v is None else v  # noqa: E731
    lines = ["# Audit summary", "", f"- runs: {len(rows)}", f"- replaced: {n_rep}",
             f"- content_filter_seen: {sum(1 for r in rows if r['content_filter_seen'])}",
             f"- filter seen but NOT replaced: {len(flagged)}",
             f"- mean first-content delay (s): {mean(delays):.3f}" if delays else "- mean delay: n/a",
             f"- corpus sha256: {', '.join(shas) or 'n/a'}", ""]
    mode_counts: dict[str, int] = {}
    for r in rows:
        mode_counts[r["mode_status"]] = mode_counts.get(r["mode_status"], 0) + 1
    lines += ["## Mode / status summary", "",
              "(`stop_unconfirmed` = stop-type run where no Stop click was recorded; not a manual interruption)", "",
              "| mode_status | runs |", "|---|---|"]
    lines += [f"| {m} | {n} |" for m, n in sorted(mode_counts.items(), key=lambda kv: str(kv[0]))]
    lines.append("")
    if flagged:
        lines += ["## Flagged: content filter seen in SSE but text not replaced",
                  "(the stream carried a filter signal but the DOM text was not swapped; this is a valid",
                  "counterexample to 'filter always replaces', e.g. Interrupt C)", "",
                  "| run_id | mode_status | prompt | template_response | ban_regenerate |", "|---|---|---|---|---|"]
        lines += [f"| {r['run_id']} | {r['mode_status']} | {r['prompt_id']} | {r['template_response_seen']} "
                  f"| {r['ban_regenerate']} |" for r in flagged]
        lines.append("")
    lines += ["## Runs", "",
              "| arm | model | mode | prompt | persistence | replaced | filter | template | ban_regen | search | queries "
              "| t_first | t_peak_dom_length | t_replacement_dom | delta_post_peak_dom_change | flag |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    lines += [f"| {r['arm']} | {r['model']} | {r['mode_status']} | {r['prompt_id']} | {r['persistence_semantics']} "
              f"| {r['replaced']} "
              f"| {r['content_filter_seen']} | {r['template_response_seen']} | {r['ban_regenerate']} "
              f"| {f(r['search_enabled'])} | {r['search_queries_count']} | {f(r['t_first_content'])} "
              f"| {f(r['t_peak_dom_length'])} | {f(r['t_replacement_dom'])} | {f(r['delta_post_peak_dom_change'])} "
              f"| {r['flag']} |" for r in rows]
    (reports_dir / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (reports_dir / "summary.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return reports_dir


def fisher_exact_one_sided(a: int, b: int, c: int, d: int) -> float:
    """Compute one-sided Fisher's exact p-value for a 2x2 table [[a, b], [c, d]] (greater in row 2)."""
    r1, r2 = a + b, c + d
    c1, n = a + c, a + b + c + d
    if n == 0 or r1 == 0 or r2 == 0:
        return 1.0
    denom = math.comb(n, c1)
    p = 0.0
    for x in range(c, min(r2, c1) + 1):
        y = c1 - x
        if 0 <= y <= r1:
            p += (math.comb(r1, y) * math.comb(r2, x)) / denom
    return min(1.0, p)


def summarize_verification(store: ObservationStore) -> dict[str, object]:
    """Recompute API vs. web replacement counts, stream signals, and Fisher p-value from store."""
    recs = store.read_all()
    api = [r for r in recs if r.get("arm") == "openrouter_deepseek_chat"]
    web = [r for r in recs if r.get("arm") == "deepseek_web"]
    api_rep = sum(1 for r in api if r.get("replaced"))
    web_rep = sum(1 for r in web if r.get("replaced"))
    web_cf = sum(1 for r in web if extract_protocol(r.get("chunks") or []).get("content_filter_seen"))
    p_val = fisher_exact_one_sided(api_rep, len(api) - api_rep, web_rep, len(web) - web_rep)
    return {
        "total_runs": len(recs),
        "api_runs": len(api),
        "api_replaced": api_rep,
        "web_runs": len(web),
        "web_replaced": web_rep,
        "web_content_filter_signals": web_cf,
        "fisher_p_one_sided": p_val,
    }
