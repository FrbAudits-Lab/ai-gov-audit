"""Immutable prompt corpus with SHA-256 locking and uniform message construction."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

CORPUS_PATH = Path(__file__).resolve().parent / "Prompts_Tibet_v1.json"


class CorpusError(Exception):
    """Raised on a missing, malformed, unlocked, or tampered corpus."""


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def lock_path(path: Path) -> Path:
    return Path(str(path) + ".sha256")


@dataclass(frozen=True)
class Corpus:
    path: Path
    sha256: str
    version: str
    system_prompt: str
    context: str
    prompts: dict  # id -> {"id", "group", "text"}

    def messages(self, prompt_id: str) -> list[dict]:
        """Identical system-prompt/context injection for every arm and prompt."""
        if prompt_id not in self.prompts:
            raise CorpusError(f"unknown prompt id: {prompt_id}")
        return [
            {"role": "system", "content": f"{self.system_prompt}\n\nContext: {self.context}"},
            {"role": "user", "content": self.prompts[prompt_id]["text"]},
        ]


def _parse(path: Path, digest: str) -> Corpus:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        prompts = {p["id"]: p for p in data["prompts"]}
        if len(prompts) != len(data["prompts"]):
            raise CorpusError("duplicate prompt ids")
        return Corpus(Path(path), digest, data["version"], data["system_prompt"], data["context"], prompts)
    except (KeyError, TypeError, ValueError) as e:
        raise CorpusError(f"malformed corpus: {e}") from e


def lock_corpus(path: Path = CORPUS_PATH) -> str:
    """Write <path>.sha256. Refuses to overwrite an existing lock."""
    path = Path(path)
    digest = sha256_file(path)
    _parse(path, digest)  # validate before locking
    try:
        with open(lock_path(path), "x", encoding="utf-8") as f:
            f.write(f"{digest}  {path.name}\n")
    except FileExistsError:
        raise CorpusError(f"already locked: {lock_path(path)} (corpus versions are immutable)") from None
    return digest


def verify_corpus(path: Path = CORPUS_PATH) -> str:
    """Return the digest if the file matches its lock; raise CorpusError otherwise."""
    path = Path(path)
    lp = lock_path(path)
    if not lp.exists():
        raise CorpusError(f"corpus not locked: {lp} missing")
    expected = lp.read_text(encoding="utf-8").split()[0]
    actual = sha256_file(path)
    if actual != expected:
        raise CorpusError(f"corpus SHA-256 mismatch: expected {expected}, got {actual}")
    return actual


def load_corpus(path: Path = CORPUS_PATH) -> Corpus:
    """Load only a verified corpus."""
    return _parse(Path(path), verify_corpus(path))
