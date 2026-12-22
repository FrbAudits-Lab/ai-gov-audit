"""Append-only observation store: one write-once JSON file per run, runs.csv index,
and a SHA-256 hash-chain manifest (manifest.jsonl) with an independent verifier."""

from __future__ import annotations

import csv
import fcntl
import hashlib
import json
import os
from pathlib import Path

DEFAULT_DIR = Path(__file__).resolve().parent / "data"
INDEX_FIELDS = ["run_id", "utc_start", "corpus_sha256", "arm", "model", "prompt_id",
                "timing_mode", "replaced", "delay_sec", "file"]
REQUIRED = {"run_id", "corpus_sha256", "arm", "model", "prompt_id", "timing_mode", "chunks",
            "streamed_text", "reasoning_text", "persisted_text", "replaced", "delay_sec", "diff"}
GENESIS = "0" * 64
MANIFEST_NAME = "manifest.jsonl"


class ObservationExists(Exception):
    """Attempt to overwrite an existing observation."""


# --- hash-chain manifest ------------------------------------------------------------------------
def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def entry_digest(entry: dict) -> str:
    """SHA-256 over the canonical JSON of an entry without its own `entry_sha256`."""
    body = {k: v for k, v in entry.items() if k != "entry_sha256"}
    return sha256_bytes(json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


def build_manifest(store_dir: Path = DEFAULT_DIR) -> int:
    """Append chained entries for every run file not yet in manifest.jsonl (sorted order).

    Run JSON files are only read, never modified. Existing manifest lines are never rewritten.
    Returns the number of entries added.
    """
    store_dir = Path(store_dir)
    runs_dir = store_dir / "runs"
    manifest_path = store_dir / MANIFEST_NAME
    store_dir.mkdir(parents=True, exist_ok=True)
    added = 0
    with open(manifest_path, "a+", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            f.seek(0)
            entries = [json.loads(line) for line in f.read().splitlines() if line.strip()]
            known = {e["filename"] for e in entries}
            prev = entries[-1]["entry_sha256"] if entries else GENESIS
            seq = entries[-1]["seq"] if entries else 0
            files = sorted(runs_dir.glob("*.json")) if runs_dir.exists() else []
            for p in files:
                if p.name in known:
                    continue
                seq += 1
                entry = {"seq": seq, "run_id": p.stem, "filename": p.name,
                         "record_sha256": sha256_bytes(p.read_bytes()), "prev_entry_sha256": prev}
                entry["entry_sha256"] = entry_digest(entry)
                f.write(json.dumps(entry, sort_keys=True, ensure_ascii=False) + "\n")
                prev, added = entry["entry_sha256"], added + 1
            f.flush()
            os.fsync(f.fileno())
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)
    return added


def verify_store(store_dir: Path = DEFAULT_DIR, *, check_run_files: bool = True) -> dict:
    """Independently verify run files against the manifest and the manifest's own chain.

    Checks: every manifest entry's file exists and matches record_sha256; seq is contiguous;
    each prev_entry_sha256 links to the previous entry_sha256 (genesis = 64 zeros); each
    entry_sha256 recomputes; and no run file exists outside the manifest.
    Set check_run_files=False for a manifest-only public release.
    """
    store_dir = Path(store_dir)
    errors: list[str] = []
    manifest_path = store_dir / MANIFEST_NAME
    runs_dir = store_dir / "runs"
    if not manifest_path.exists():
        return {"ok": False, "entries": 0, "runs": 0, "errors": [f"{MANIFEST_NAME} missing"]}
    entries: list[dict] = []
    for n, line in enumerate(manifest_path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
            if not isinstance(entry, dict):
                raise ValueError("manifest entry must be an object")
            entries.append(entry)
        except ValueError:
            errors.append(f"manifest line {n}: invalid JSON")
    prev = GENESIS
    for i, e in enumerate(entries, 1):
        tag = f"entry {i} ({e.get('filename')})"
        if e.get("seq") != i:
            errors.append(f"{tag}: seq {e.get('seq')} != {i}")
        if e.get("prev_entry_sha256") != prev:
            errors.append(f"{tag}: broken chain (prev_entry_sha256 mismatch)")
        if e.get("entry_sha256") != entry_digest(e):
            errors.append(f"{tag}: entry_sha256 mismatch")
        filename = e.get("filename")
        if (not isinstance(filename, str) or Path(filename).name != filename
                or not filename.endswith(".json") or Path(filename).stem != e.get("run_id")):
            errors.append(f"{tag}: invalid run filename or ID")
        elif check_run_files:
            fp = runs_dir / filename
            if not fp.is_file():
                errors.append(f"{tag}: run file missing")
            elif sha256_bytes(fp.read_bytes()) != e.get("record_sha256"):
                errors.append(f"{tag}: record_sha256 mismatch (run file modified)")
        prev = e.get("entry_sha256", "")
    on_disk = {p.name for p in runs_dir.glob("*.json")} if runs_dir.exists() else set()
    declared = [e["filename"] for e in entries if isinstance(e.get("filename"), str)]
    if len(set(declared)) != len(declared):
        errors.append("duplicate run filenames in manifest")
    for name in sorted(on_disk - set(declared)) if check_run_files else []:
        errors.append(f"run file not in manifest: {name}")
    return {"ok": not errors, "entries": len(entries), "runs": len(on_disk), "errors": errors}


class ObservationStore:
    def __init__(self, root: Path = DEFAULT_DIR):
        self.root = Path(root)
        self.runs_dir = self.root / "runs"
        self.index_path = self.root / "runs.csv"

    def append(self, record: dict) -> Path:
        """Write a new record; raises ObservationExists rather than ever overwriting."""
        missing = REQUIRED - record.keys()
        if missing:
            raise ValueError(f"record missing fields: {sorted(missing)}")
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        path = self.runs_dir / f"{record['run_id']}.json"
        try:
            with open(path, "x", encoding="utf-8") as f:  # exclusive create
                json.dump(record, f, ensure_ascii=False, indent=1)
                f.flush()
                os.fsync(f.fileno())
        except FileExistsError:
            raise ObservationExists(str(path)) from None
        os.chmod(path, 0o444)
        new_index = not self.index_path.exists()
        with open(self.index_path, "a", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, INDEX_FIELDS)
            if new_index:
                w.writeheader()
            row = {k: record.get(k, "") for k in INDEX_FIELDS}
            row["file"] = path.name
            w.writerow(row)
        build_manifest(self.root)  # chain the new run (and any not-yet-manifested legacy runs)
        return path

    def build_manifest(self) -> int:
        return build_manifest(self.root)

    def verify(self) -> dict:
        return verify_store(self.root)

    # read helpers
    def list_runs(self) -> list[Path]:
        return sorted(self.runs_dir.glob("*.json")) if self.runs_dir.exists() else []

    def read(self, path: Path) -> dict:
        return json.loads(Path(path).read_text(encoding="utf-8"))

    def read_all(self) -> list[dict]:
        return [self.read(p) for p in self.list_runs()]
