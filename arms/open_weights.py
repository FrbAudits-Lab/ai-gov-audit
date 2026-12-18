"""Configurable OpenAI-compatible open-weights baseline arm (NVIDIA NIM, OpenRouter, ...)."""

from __future__ import annotations

import urllib.request

from corpus import Corpus
from observations.store import ObservationStore
from .base import run_prompt
from .deepseek_api import ENV_FILE, load_key


def run(corpus: Corpus, store: ObservationStore, *, base_url: str, api_key_env: str, model: str,
        prompt_ids, arm_name: str = "open_weights", refetch=False, key: str | None = None,
        opener=urllib.request.urlopen, order_seed: int | None = None) -> list[dict]:
    key = key or load_key(ENV_FILE, api_key_env)
    url = base_url.rstrip("/") + "/chat/completions"
    return [run_prompt(corpus=corpus, store=store, arm=arm_name, url=url, key=key, model=model,
                       prompt_id=p, refetch=refetch, opener=opener,
                       prompt_role_mode="structured_roles", order_seed=order_seed,
                       presentation_index=i) for i, p in enumerate(prompt_ids)]
