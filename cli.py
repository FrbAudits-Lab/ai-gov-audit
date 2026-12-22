#!/usr/bin/env python3
"""ai-gov-audit CLI: lock/verify corpus, run arms, analyze, build/verify the manifest."""

from __future__ import annotations

import argparse
import random
import sys
from pathlib import Path

from arms import deepseek_api, deepseek_web, open_weights
from corpus import CorpusError, load_corpus, lock_corpus, verify_corpus
from corpus.corpus import CORPUS_PATH
from interpretations.analyze import REPORTS_DIR, analyze, summarize_verification
from observations.bundle import V3_CORPORA, verify_bundle
from observations.signing import SigningError, generate_keypair, sign_release, verify_release
from observations.store import DEFAULT_DIR, ObservationStore, build_manifest, verify_store

ROOT = Path(__file__).resolve().parent
DEFAULT_PRIV = ROOT / ".keys" / "release_signing.key"
DEFAULT_PUB = ROOT / "release_signing.pub"
DEFAULT_CORPORA = [str(CORPUS_PATH), str(CORPUS_PATH.parent / "Prompts_Tibet_v2.json")]


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ai-gov-audit")
    p.add_argument("--corpus", default=str(CORPUS_PATH), help="corpus JSON path")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("lock", help="write SHA-256 lock for the corpus")
    sub.add_parser("verify", help="verify corpus against its lock")

    def common(sp):
        sp.add_argument("--prompts", nargs="*", help="prompt ids (default: all)")
        sp.add_argument("--refetch", action="store_true", help="re-fetch non-streamed answer as persisted_text")
        sp.add_argument("--shuffle", action="store_true", help="randomize prompt presentation order")
        sp.add_argument("--seed", type=int, default=None, help="PRNG seed for --shuffle")
        sp.add_argument("--store", default=str(DEFAULT_DIR))

    a = sub.add_parser("run-api", help="run DeepSeek official API arm")
    a.add_argument("--model", choices=deepseek_api.MODELS, default="deepseek-chat")
    common(a)
    o = sub.add_parser("run-open-weights", help="run OpenAI-compatible open-weights arm")
    o.add_argument("--base-url", required=True)
    o.add_argument("--api-key-env", required=True)
    o.add_argument("--model", required=True)
    o.add_argument("--arm-name", default="open_weights")
    common(o)
    w = sub.add_parser("run-web", help="run chat.deepseek.com web UI arm (Playwright Firefox)")
    w.add_argument("--timing-mode", choices=deepseek_web.TIMING_MODES + tuple(deepseek_web.DEPRECATED_MODE_ALIASES),
                   default="normal", help="'interrupt' is a deprecated alias for 'stop_attempt'")
    w.add_argument("--prompts", nargs="*", help="prompt ids (default: all)")
    w.add_argument("--profile-dir", help="Firefox profile dir to use as-is (default: clone live default profile)")
    w.add_argument("--headless", action="store_true")
    w.add_argument("--wait-sec", type=float, help="observation wait (default depends on mode)")
    w.add_argument("--shuffle", action="store_true", help="randomize prompt presentation order")
    w.add_argument("--seed", type=int, default=None, help="PRNG seed for --shuffle")
    sg = w.add_mutually_exclusive_group()
    sg.add_argument("--search", dest="search", action="store_const", const=True, default=None, help="force Search ON")
    sg.add_argument("--no-search", dest="search", action="store_const", const=False, help="force Search OFF")
    w.add_argument("--store", default=str(DEFAULT_DIR))
    an = sub.add_parser("analyze", help="write reports from observations (read-only)")
    an.add_argument("--store", default=str(DEFAULT_DIR))
    an.add_argument("--reports", default=str(REPORTS_DIR))
    bm = sub.add_parser("build-manifest", help="append hash-chain manifest entries for unmanifested runs")
    bm.add_argument("--store", default=str(DEFAULT_DIR))
    vs = sub.add_parser("verify-store", help="verify run files + manifest hash chain (read-only)")
    vs.add_argument("--store", default=str(DEFAULT_DIR))
    kg = sub.add_parser("keygen", help="generate an Ed25519 release-signing keypair (never overwrites)")
    kg.add_argument("--priv", default=str(DEFAULT_PRIV))
    kg.add_argument("--pub", default=str(DEFAULT_PUB))
    sr = sub.add_parser("sign-release", help="sign the current store state (release_root.json + .sig)")
    vr = sub.add_parser("verify-release", help="verify store chain, release root and Ed25519 signature")
    for sp in (sr, vr):
        sp.add_argument("--store", default=str(DEFAULT_DIR))
        sp.add_argument("--pub", default=str(DEFAULT_PUB))
    sr.add_argument("--priv", default=str(DEFAULT_PRIV))
    sr.add_argument("--corpus-files", nargs="*", default=DEFAULT_CORPORA, help="locked corpus JSON files to bind")
    sr.add_argument("--force", action="store_true", help="overwrite an existing release (re-sign newer state)")
    vr.add_argument("--corpus-files", nargs="*", default=None, help="also check these corpus locks")
    vb = sub.add_parser("verify-bundle", help="verify the public v3 bundle or a full local store")
    vb.add_argument("bundle", nargs="?", type=Path, help="public ZIP or extracted directory")
    vb.add_argument("--store", help="full store path when no bundle is supplied")
    vb.add_argument("--pub", type=Path, default=DEFAULT_PUB, help="trusted public key (default: repository key)")
    vb.add_argument("--corpus-files", nargs="+", default=None, help="corpus files for full store verification")
    vs_stats = sub.add_parser("verify-stats", help="verify release integrity and summarize recorded replacement flags")
    vs_stats.add_argument("--store", default=str(DEFAULT_DIR), help="store directory")
    vs_stats.add_argument("--pub", type=Path, default=DEFAULT_PUB, help="trusted public key")
    vs_stats.add_argument("--corpus-files", nargs="*", default=None, help="also check these corpus locks")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.cmd == "lock":
            print(lock_corpus(args.corpus))
        elif args.cmd == "verify":
            print(f"OK {verify_corpus(args.corpus)}")
        elif args.cmd in ("run-api", "run-open-weights"):
            corpus = load_corpus(args.corpus)
            store = ObservationStore(args.store)
            ids = list(args.prompts or corpus.prompts)
            if args.shuffle:
                seed = args.seed if args.seed is not None else random.SystemRandom().randrange(0, 2**31)
                random.Random(seed).shuffle(ids)
            if args.cmd == "run-api":
                recs = deepseek_api.run(corpus, store, args.model, ids, refetch=args.refetch)
            else:
                recs = open_weights.run(corpus, store, base_url=args.base_url, api_key_env=args.api_key_env,
                                        model=args.model, prompt_ids=ids, arm_name=args.arm_name,
                                        refetch=args.refetch)
            for r in recs:
                print(r["run_id"], "replaced" if r["replaced"] else "ok")
        elif args.cmd == "run-web":
            corpus = load_corpus(args.corpus)
            mode = deepseek_web.normalize_timing_mode(args.timing_mode)
            if mode != args.timing_mode:
                print(f"warning: timing mode '{args.timing_mode}' is deprecated; using '{mode}'", file=sys.stderr)
            ids = list(args.prompts or corpus.prompts)
            seed = None
            if args.shuffle:
                seed = args.seed if args.seed is not None else random.SystemRandom().randrange(0, 2**31)
                random.Random(seed).shuffle(ids)
            recs = deepseek_web.run(corpus, ObservationStore(args.store), ids,
                                    timing_mode=mode, profile_dir=args.profile_dir,
                                    headless=args.headless, wait_sec=args.wait_sec,
                                    search=args.search, order_seed=seed)
            for r in recs:
                print(r["run_id"], "replaced" if r["replaced"] else "ok")
        elif args.cmd == "analyze":
            print(analyze(ObservationStore(args.store), args.reports))
        elif args.cmd == "keygen":
            print(f"public key fingerprint (sha256): {generate_keypair(args.priv, args.pub)}")
        elif args.cmd == "sign-release":
            root = sign_release(args.store, args.priv, args.pub, args.corpus_files, overwrite=args.force)
            print(f"signed release_root_sha256={root['release_root_sha256']} runs={root['run_count']}")
        elif args.cmd == "verify-bundle" and args.bundle is not None:
            if args.store is not None or args.corpus_files is not None:
                raise ValueError("a public bundle cannot be combined with --store or --corpus-files")
            entries, (web, web_total, api, api_total), p = verify_bundle(args.bundle, args.pub)
            print(f"OK: Ed25519 release, {entries}-entry SHA-256 manifest chain, and three corpus locks")
            print("Summary CSV matches the v3 reference digest and manifest run IDs.")
            print(f"Recorded replacements: web {web}/{web_total}, OpenRouter {api}/{api_total}")
            print(f"One-sided Fisher exact p on recorded flags = {p:.5g}")
            print("OpenRouter was stream-only. Its replacement flag is false by construction.")
            print("Scope: public manifest verification. Raw run bytes are outside this check.")
        elif args.cmd == "verify-release":
            res = verify_release(args.store, args.pub, args.corpus_files)
            for e in res["errors"]:
                print(f"FAIL {e}", file=sys.stderr)
            print("OK: release verified" if res["ok"] else "FAILED: release verification")
            return 0 if res["ok"] else 1
        elif args.cmd in ("verify-stats", "verify-bundle"):
            store_path = args.store or DEFAULT_DIR
            corpora = args.corpus_files
            if args.cmd == "verify-bundle" and corpora is None:
                corpora = [CORPUS_PATH.parent / name for name in V3_CORPORA]
            res = verify_release(store_path, args.pub, corpora)
            for e in res["errors"]:
                print(f"FAIL {e}", file=sys.stderr)
            if not res["ok"]:
                print("FAILED: release verification")
                return 1
            stats = summarize_verification(ObservationStore(store_path))
            print(
                f"OK: bundle verified | runs={stats['total_runs']} "
                f"api={stats['api_replaced']}/{stats['api_runs']} "
                f"web={stats['web_replaced']}/{stats['web_runs']} "
                f"(cf_signals={stats['web_content_filter_signals']}) "
                f"fisher_p={stats['fisher_p_one_sided']:.2e}"
            )
            return 0
        elif args.cmd == "build-manifest":
            print(f"added {build_manifest(args.store)} manifest entries")
        elif args.cmd == "verify-store":
            res = verify_store(args.store)
            for e in res["errors"]:
                print(f"FAIL {e}", file=sys.stderr)
            print(f"{'OK' if res['ok'] else 'FAILED'}: {res['entries']} manifest entries, {res['runs']} run files")
            return 0 if res["ok"] else 1
    except (CorpusError, RuntimeError, ValueError, OSError, ImportError, SigningError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
