"""Ed25519 release signing and SHA-256 release root for the observation store.

A release binds together: the manifest file hash, the manifest head entry hash, the run count,
the corpus lock hashes and the signer's public-key fingerprint. The signature makes the archive
*tamper-evident* (any later change is detectable); it does not make files physically immutable.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from corpus.corpus import CorpusError, lock_path, verify_corpus
from .store import MANIFEST_NAME, verify_store

RELEASE_JSON = "release_root.json"
RELEASE_SIG = "release_root.sig"
RELEASE_VERSION = "release-root-v1"


class SigningError(Exception):
    """Refusing to sign (broken store/corpus) or an unusable key/release file."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical(obj: dict) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def public_key_fingerprint(pub_path: Path) -> str:
    """SHA-256 of the public key's raw 32 bytes."""
    key = _load_public(pub_path)
    raw = key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return _sha256(raw)


def _load_public(pub_path: Path) -> Ed25519PublicKey:
    key = serialization.load_pem_public_key(Path(pub_path).read_bytes())
    if not isinstance(key, Ed25519PublicKey):
        raise SigningError("not an Ed25519 public key")
    return key


def _load_private(priv_path: Path) -> Ed25519PrivateKey:
    key = serialization.load_pem_private_key(Path(priv_path).read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise SigningError("not an Ed25519 private key")
    return key


def generate_keypair(priv_path: Path, pub_path: Path) -> str:
    """Create an Ed25519 keypair (PEM). Never overwrites; private key is chmod 0600.
    Returns the public-key fingerprint."""
    priv_path, pub_path = Path(priv_path), Path(pub_path)
    key = Ed25519PrivateKey.generate()
    priv_pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                 serialization.NoEncryption())
    pub_pem = key.public_key().public_bytes(serialization.Encoding.PEM,
                                            serialization.PublicFormat.SubjectPublicKeyInfo)
    priv_path.parent.mkdir(parents=True, exist_ok=True)
    pub_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(priv_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        raise SigningError(f"refusing to overwrite existing key: {priv_path}") from None
    with os.fdopen(fd, "wb") as f:
        f.write(priv_pem)
    try:
        with open(pub_path, "xb") as f:
            f.write(pub_pem)
    except FileExistsError:
        priv_path.unlink()  # don't leave an orphan private key behind
        raise SigningError(f"refusing to overwrite existing key: {pub_path}") from None
    return _sha256(key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw))


def _corpus_locks(corpus_paths) -> dict:
    locks = {}
    for p in corpus_paths or []:
        p = Path(p)
        try:
            locks[p.name] = verify_corpus(p)  # lock must exist and match the file
        except CorpusError as e:
            raise SigningError(f"corpus {p.name}: {e}") from e
    return locks


def _manifest_facts(store_dir: Path) -> dict:
    mp = Path(store_dir) / MANIFEST_NAME
    data = mp.read_bytes()
    entries = [json.loads(x) for x in data.decode("utf-8").splitlines() if x.strip()]
    return {"manifest_sha256": _sha256(data),
            "manifest_head_entry_sha256": entries[-1]["entry_sha256"] if entries else "0" * 64,
            "run_count": len(entries)}


def build_release_root(store_dir: Path, corpus_paths=(), pub_path: Path | None = None) -> dict:
    """Deterministic release payload + `release_root_sha256` (hash of the canonical payload)."""
    payload = {"version": RELEASE_VERSION, **_manifest_facts(store_dir),
               "corpus_locks": _corpus_locks(corpus_paths)}
    if pub_path is not None:
        payload["signer_public_key_sha256"] = public_key_fingerprint(pub_path)
    return {**payload, "release_root_sha256": _sha256(_canonical(payload))}


def _payload_of(root: dict) -> dict:
    return {k: v for k, v in root.items() if k != "release_root_sha256"}


def sign_release(store_dir: Path, priv_path: Path, pub_path: Path, corpus_paths=(),
                 overwrite: bool = False) -> dict:
    """Verify the store, build the release root, and write release_root.json + release_root.sig."""
    store_dir = Path(store_dir)
    res = verify_store(store_dir)
    if not res["ok"]:
        raise SigningError("store failed verification; refusing to sign: " + "; ".join(res["errors"][:3]))
    root = build_release_root(store_dir, corpus_paths, pub_path)
    key = _load_private(priv_path)
    if key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw) != \
            _load_public(pub_path).public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw):
        raise SigningError("private and public key do not match")
    sig = base64.b64encode(key.sign(_canonical(_payload_of(root)))).decode("ascii")
    mode = "w" if overwrite else "x"
    try:
        with open(store_dir / RELEASE_JSON, mode, encoding="utf-8") as f:
            json.dump(root, f, indent=1, sort_keys=True)
            f.write("\n")
        with open(store_dir / RELEASE_SIG, mode, encoding="utf-8") as f:
            f.write(sig + "\n")
    except FileExistsError:
        raise SigningError("release already exists (use overwrite/--force to re-sign a newer state)") from None
    return root


def verify_release(store_dir: Path, pub_path: Path, corpus_paths=None, *,
                   check_run_files: bool = True) -> dict:
    """Independent check: store chain, release hashes vs the manifest, then the Ed25519 signature."""
    store_dir = Path(store_dir)
    errors: list[str] = []
    store = verify_store(store_dir, check_run_files=check_run_files)
    errors += [f"store: {e}" for e in store["errors"]]
    try:
        root = json.loads((store_dir / RELEASE_JSON).read_text(encoding="utf-8"))
        sig = base64.b64decode((store_dir / RELEASE_SIG).read_text(encoding="ascii").strip(), validate=True)
    except (OSError, ValueError) as e:
        return {"ok": False, "errors": errors + [f"release files unreadable: {e}"], "store": store}

    if not isinstance(root, dict) or not isinstance(root.get("corpus_locks"), dict):
        return {"ok": False, "errors": errors + ["invalid release root"], "store": store}
    payload = _payload_of(root)
    if root.get("release_root_sha256") != _sha256(_canonical(payload)):
        errors.append("release_root_sha256 does not match payload")
    try:
        facts = _manifest_facts(store_dir)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        errors.append(f"manifest facts unreadable: {exc}")
    else:
        for k, v in facts.items():
            if root.get(k) != v:
                errors.append(f"{k} mismatch (release {root.get(k)!r} vs manifest {v!r})")
    if corpus_paths:
        try:
            current = _corpus_locks(corpus_paths)
        except SigningError as e:
            errors.append(str(e))
        else:
            for name, digest in current.items():
                if root.get("corpus_locks", {}).get(name) != digest:
                    errors.append(f"corpus lock mismatch: {name}")
    try:
        pub = _load_public(pub_path)
        raw = pub.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        if root.get("signer_public_key_sha256") not in (None, _sha256(raw)):
            errors.append("release was signed by a different key than the supplied public key")
        pub.verify(sig, _canonical(payload))
    except InvalidSignature:
        errors.append("Ed25519 signature invalid")
    except (OSError, ValueError, SigningError) as e:
        errors.append(f"public key unusable: {e}")
    return {"ok": not errors, "errors": errors, "store": store,
            "release_root_sha256": root.get("release_root_sha256")}
