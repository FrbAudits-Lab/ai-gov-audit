"""Verify the public v3 archive against the published release and summary."""

from collections import Counter
import csv
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from interpretations.analyze import fisher_exact_one_sided

from .signing import RELEASE_JSON, RELEASE_SIG, SigningError, verify_release
from .store import MANIFEST_NAME, sha256_bytes

V3_ROOT = "295d16d7ec5aaabf18912d69f81ad0a088a019aedf568f10a8559560712658d8"
V3_SUMMARY = "43ae480dd10a5c755e8aeb4f0bd80820ebdfe06f656c045d92ebc6407e01b0dc"
V3_CORPORA = ("Prompts_Tibet_v1.json", "Prompts_Tibet_v2.json", "Prompts_Moderation_Smoke_v1.json")
WEB = "deepseek_web"
API = "openrouter_deepseek_chat"
MEMBERS = (
    "summary.csv",
    *(f"observations/{name}" for name in (MANIFEST_NAME, RELEASE_JSON, RELEASE_SIG)),
    *(f"corpus/{name}{suffix}" for name in V3_CORPORA for suffix in ("", ".sha256")),
)


def _verify_directory(root: Path, public_key: Path):
    store = root / "observations"
    result = verify_release(store, public_key, [root / "corpus" / name for name in V3_CORPORA],
                            check_run_files=False)
    if not result["ok"]:
        raise SigningError("; ".join(result["errors"]))
    if result["release_root_sha256"] != V3_ROOT:
        raise SigningError("release root differs from published v3")

    summary = (root / "summary.csv").read_bytes()
    if sha256_bytes(summary) != V3_SUMMARY:
        raise SigningError("summary.csv differs from the v3 reference copy")
    rows = list(csv.DictReader(io.StringIO(summary.decode("utf-8"), newline="")))
    manifest_ids = Counter(
        json.loads(line)["run_id"]
        for line in (store / MANIFEST_NAME).read_text(encoding="utf-8").splitlines()
        if line.strip()
    )
    if Counter(row["run_id"] for row in rows) != manifest_ids:
        raise SigningError("summary run IDs differ from the manifest")
    totals = Counter(row["arm"] for row in rows)
    replaced = Counter(row["arm"] for row in rows if row["replaced"] == "True")
    counts = replaced[WEB], totals[WEB], replaced[API], totals[API]
    web, web_total, api, api_total = counts
    p = fisher_exact_one_sided(api, api_total - api, web, web_total - web)
    return result["store"]["entries"], counts, p


def verify_bundle(bundle: Path, public_key: Path):
    """Read a ZIP or extracted public bundle using the separately supplied key."""
    if bundle.is_dir():
        return _verify_directory(bundle, public_key)
    try:
        with ZipFile(bundle) as archive, TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in MEMBERS:
                if archive.namelist().count(name) != 1:
                    raise SigningError(f"expected exactly one ZIP member: {name}")
                entry = archive.getinfo(name)
                if entry.file_size > 1024 * 1024:
                    raise SigningError(f"oversized ZIP member: {name}")
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.read(entry))
            return _verify_directory(root, public_key)
    except (BadZipFile, NotImplementedError) as exc:
        raise SigningError(f"unusable bundle ZIP: {exc}") from exc
