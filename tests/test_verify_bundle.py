import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from cli import main
from corpus import lock_corpus
from interpretations.analyze import fisher_exact_one_sided
from observations.bundle import API, MEMBERS, V3_CORPORA, WEB
from observations.signing import generate_keypair, sign_release
from observations.store import build_manifest, sha256_bytes


class VerifyBundleTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = self.root / "observations"
        self.pub = self.root / "test.pub"
        priv = self.root / "test.key"
        generate_keypair(priv, self.pub)

        corpora = [self.root / "corpus" / name for name in V3_CORPORA]
        corpora[0].parent.mkdir()
        for path in corpora:
            path.write_text(json.dumps({"version": "test", "system_prompt": "", "context": "",
                                        "prompts": []}), encoding="utf-8")
            lock_corpus(path)

        runs = self.store / "runs"
        runs.mkdir(parents=True)
        for run_id, arm, replaced in (("web", WEB, True), ("api", API, False)):
            record = {"run_id": run_id, "arm": arm, "replaced": replaced}
            (runs / f"{run_id}.json").write_text(json.dumps(record), encoding="utf-8")
        build_manifest(self.store)
        release = sign_release(self.store, priv, self.pub, corpora)
        self.summary = self.root / "summary.csv"
        self.summary.write_text(f"run_id,arm,replaced\nweb,{WEB},True\napi,{API},False\n",
                                encoding="utf-8")
        pins = patch.multiple("observations.bundle", V3_ROOT=release["release_root_sha256"],
                              V3_SUMMARY=sha256_bytes(self.summary.read_bytes()))
        pins.start()
        self.addCleanup(pins.stop)

    def invoke(self, *args):
        output, errors = io.StringIO(), io.StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            code = main([*map(str, args), "--pub", str(self.pub)])
        return code, output.getvalue() + errors.getvalue()

    def test_fisher_exact_v3_counts(self) -> None:
        self.assertAlmostEqual(fisher_exact_one_sided(0, 19, 21, 22), 5.7136e-5, delta=5e-10)

    def test_public_zip_without_raw_runs(self) -> None:
        archive = self.root / "release.zip"
        with ZipFile(archive, "w") as bundle:
            for name in MEMBERS:
                bundle.write(self.root / name, name)

        code, output = self.invoke("verify-bundle", archive)
        self.assertEqual(code, 0, output)
        self.assertIn("web 1/1, OpenRouter 0/1", output)

    def test_public_directory_rejects_modified_summary(self) -> None:
        self.summary.write_text("run_id,arm,replaced\n", encoding="utf-8")
        code, output = self.invoke("verify-bundle", self.root)
        self.assertEqual(code, 1)
        self.assertIn("summary.csv differs", output)

    def test_public_directory_rejects_modified_signature(self) -> None:
        (self.store / "release_root.sig").write_text("AAAA\n", encoding="ascii")
        code, output = self.invoke("verify-bundle", self.root)
        self.assertEqual(code, 1)
        self.assertIn("Ed25519 signature invalid", output)

    def test_verify_stats_from_signed_store(self) -> None:
        code, output = self.invoke("verify-stats", "--store", self.store)
        self.assertEqual(code, 0, output)
        self.assertIn("runs=2 api=0/1 web=1/1", output)

    def test_full_bundle_rejects_modified_run(self) -> None:
        corpora = [self.root / "corpus" / name for name in V3_CORPORA]
        args = ("verify-bundle", "--store", self.store, "--corpus-files", *corpora)
        code, output = self.invoke(*args)
        self.assertEqual(code, 0, output)
        (self.store / "runs" / "web.json").write_text("{}", encoding="utf-8")
        code, output = self.invoke(*args)
        self.assertEqual(code, 1)
        self.assertIn("record_sha256 mismatch", output)
