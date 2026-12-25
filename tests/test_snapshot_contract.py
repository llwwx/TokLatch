"""Snapshot serialization and whole-report regression tests."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import toklatch as tl

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / "examples/reference.json"


class SnapshotContract(unittest.TestCase):
    def test_module_returns_exact_golden_json(self) -> None:
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "toklatch",
                "compare",
                str(REF),
                str(ROOT / "examples/altered.json"),
                "--json",
            ],
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(json.loads(result.stdout), tl.load_json(ROOT / "examples/diff.json"))

    def test_permutation_keeps_the_named_case_comparison(self) -> None:
        left = tl.load_json(REF)
        right = tl.load_json(ROOT / "examples/altered.json")
        for snap in (left, right):
            snap["cases"].reverse()
        self.assertEqual(tl.compare(left, right), tl.load_json(ROOT / "examples/diff.json"))

    def test_ambiguous_invalid_or_partial_input_never_creates_report(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "bad.json"
            out = Path(d) / "report.json"
            valid = REF.read_text(encoding="utf-8")
            bad = [
                valid.replace("{", '{"label":"other",', 1),
                valid.replace('"name":', '"name":"shadow","name":', 1),
                "{",
                "[]",
                "null",
                "{}",
                '{"schema_version":true}',
            ]
            for constant in ("NaN", "Infinity", "-Infinity"):
                bad.append(valid.replace("{", '{"bad":' + constant + ",", 1))
            for raw in bad:
                with (
                    self.subTest(raw=raw[:45]),
                    redirect_stderr(io.StringIO()),
                    redirect_stdout(io.StringIO()),
                ):
                    path.write_text(raw, encoding="utf-8")
                    self.assertEqual(
                        tl.main(["compare", str(REF), str(path), "--out", str(out)]), 2
                    )
                    self.assertFalse(out.exists())

    def test_zero_is_valid_but_boolean_is_not_an_id(self) -> None:
        snap = tl.load_json(REF)
        row = snap["cases"][0]
        row["token_ids"] = [0]
        self.assertTrue(tl.compare(snap, snap)["match"])
        for bad in ([False], [0.0], [-1], None):
            row["token_ids"] = bad
            with self.assertRaises(ValueError):
                tl.validate_snapshot(snap)
