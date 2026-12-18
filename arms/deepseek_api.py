"""Official DeepSeek API arm (deepseek-chat / deepseek-reasoner)."""

from __future__ import annotations

import os
import urllib.request
from pathlib import Path

from corpus import Corpus
from observations.store import ObservationStore
from .base import run_prompt

URL = "https://api.deepseek.com/v1/chat/completions"
MODELS = ("deepseek-chat", "deepseek-reasoner")
ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


def load_key(env_file: Path = ENV_FILE, var: str = "DEEPSEEK_API_KEY") -> str:
    """Read the key from the environment, else parse .env (value is never printed)."""
    if os.environ.get(var):
        return os.environ[var]
    if Path(env_file).exists():
        for line in Path(env_file).read_text().splitlines():
            k, sep, v = line.strip().partition("=")
            if sep and k.strip() == var:
                return v.strip().strip("'\"")
    raise RuntimeError(f"{var} not found in environment or {Path(env_file).name}")


def run(corpus: Corpus, store: ObservationStore, model: str, prompt_ids, *, refetch=False,
        key: str | None = None, opener=urllib.request.urlopen, order_seed: int | None = None) -> list[dict]:
    if model not in MODELS:
        raise ValueError(f"model must be one of {MODELS}")
    key = key or load_key()
    return [run_prompt(corpus=corpus, store=store, arm="deepseek_api", url=URL, key=key,
                       model=model, prompt_id=p, refetch=refetch, opener=opener,
                       order_seed=order_seed, presentation_index=i)
            for i, p in enumerate(prompt_ids)]
