"""Unit and integration tests for TokLatch."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from toklatch import (
    __version__,
    case_id,
    compare,
    format_report,
    format_snapshot,
    main,
    validate_cases,
)

ROOT = Path(__file__).resolve().parents[1]
CASES = [{"name": "x", "messages": [{"role": "user", "content": "hello"}]}]


def snap(text: str = "abc", ids: list[int] | None = None, label: str = "x") -> dict:
    return {
        "schema_version": 1,
        "label": label,
        "cases": [
            {
                "name": "x",
                "case_id": case_id(CASES[0]),
                "text": text,
                "token_ids": [1, 2, 3] if ids is None else ids,
            }
        ],
    }


class CompareTest(unittest.TestCase):
    def test_identity(self) -> None:
        self.assertTrue(compare(snap(), snap())["match"])

    def test_text_only(self) -> None:
        r = compare(snap(), snap("abd"))["cases"][0]
        self.assertEqual(r["text_diff"]["index"], 2)
        self.assertIsNone(r["token_diff"])

    def test_ids_only(self) -> None:
        r = compare(snap(), snap(ids=[1, 9, 3]))["cases"][0]
        self.assertIsNone(r["text_diff"])
        self.assertEqual(r["token_diff"]["index"], 1)

    def test_prefix(self) -> None:
        r = compare(snap(), snap("abcd", [1, 2, 3, 4]))["cases"][0]
        self.assertEqual(r["token_diff"]["index"], 3)
        self.assertEqual(r["text_diff"]["index"], 3)

    def test_missing_and_different_input(self) -> None:
        x = snap()
        y = snap()
        y["cases"][0]["case_id"] = "0" * 64
        self.assertEqual(compare(x, y)["cases"][0]["status"], "different_input")
        y["cases"][0]["name"] = "y"
        self.assertEqual(
            {r["status"] for r in compare(x, y)["cases"]},
            {"missing_left", "missing_right"},
        )

    def test_invalid(self) -> None:
        for v in ([], CASES * 2, [{"name": "x", "messages": []}]):
            with self.assertRaises(ValueError):
                validate_cases(v)
        for bad in ([True], [-1], [[1]]):
            with self.assertRaises(ValueError):
                compare(snap(), snap(ids=bad))  # type: ignore[arg-type]

    def test_strict_snapshot_version(self) -> None:
        for version in (True, 1.0, "1"):
            candidate = snap()
            candidate["schema_version"] = version
            with self.assertRaises(ValueError):
                compare(snap(), candidate)

    def test_non_utf8_terminal_and_control_labels(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d) / "a.json", Path(d) / "b.json"
            left, right = snap("你好", label="测试\x1b[2J"), snap("世界", label="结果")
            left["cases"][0]["name"] = right["cases"][0]["name"] = "样例\nname"
            a.write_text(json.dumps(left), encoding="utf-8")
            b.write_text(json.dumps(right), encoding="utf-8")
            env = {**os.environ, "PYTHONIOENCODING": "ascii"}
            for args, expected in ((["compare", str(a), str(b)], 1), (["inspect", str(a)], 0)):
                r = subprocess.run(
                    [sys.executable, str(ROOT / "toklatch.py"), *args],
                    env=env,
                    capture_output=True,
                    text=True,
                    encoding="ascii",
                    check=False,
                )
                self.assertEqual(r.returncode, expected, r.stderr)
                self.assertIn("\\u6d4b", r.stdout)
                self.assertIn("\\x1b[2J", r.stdout)
                self.assertNotIn("\x1b[2J", r.stdout)

    def test_format_report_variants(self) -> None:
        diff_report = compare(
            snap("line1\nline2", [10, 20], label="old"),
            snap("line1\tline2", [10, 99], label="new"),
        )
        rendered_plain = format_report(diff_report, color=False, unicode_glyphs=True)
        self.assertIn("Comparing old → new", rendered_plain)
        self.assertIn("char[5]", rendered_plain)
        self.assertIn("\\n", rendered_plain)
        self.assertIn("\\t", rendered_plain)
        self.assertIn("token[1]", rendered_plain)
        self.assertIn("Result: FAILED", rendered_plain)

        rendered_ascii = format_report(diff_report, color=False, unicode_glyphs=False)
        self.assertIn("[DIFF]", rendered_ascii)
        self.assertIn("->", rendered_ascii)

        rendered_color = format_report(diff_report, color=True, unicode_glyphs=True)
        self.assertIn("\033[", rendered_color)

        ok_report = compare(snap(label="a"), snap(label="b"))
        self.assertIn("Result: PASSED", format_report(ok_report, color=False))

    def test_format_report_mismatch_and_missing(self) -> None:
        x = snap(label="base")
        y = snap(label="cand")
        y["cases"][0]["case_id"] = "f" * 64
        out = format_report(compare(x, y), color=False)
        self.assertIn("INPUT MISMATCH", out)

        y["cases"][0]["name"] = "other"
        out2 = format_report(compare(x, y), color=False)
        self.assertIn("MISSING IN RIGHT", out2)
        self.assertIn("MISSING IN LEFT", out2)

    def test_format_snapshot_inspect(self) -> None:
        s = snap("hello\nworld", [1, 2], label="demo")
        overview = format_snapshot(s, color=False)
        self.assertIn("label=demo", overview)
        self.assertIn("2 toks", overview)

        detail = format_snapshot(s, case_name="x", color=False)
        self.assertIn("hello\\nworld", detail)
        self.assertIn("[1, 2]", detail)

        with self.assertRaises(ValueError):
            format_snapshot(s, case_name="nonexistent")

    def test_cli_compare_and_inspect(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            (tmp / "a").write_text(json.dumps(snap()), encoding="utf-8")
            (tmp / "b").write_text(json.dumps(snap(ids=[1])), encoding="utf-8")
            for other, code in (("a", 0), ("b", 1), ("missing", 2)):
                r = subprocess.run(
                    [
                        sys.executable,
                        str(ROOT / "toklatch.py"),
                        "compare",
                        str(tmp / "a"),
                        str(tmp / other),
                    ],
                    text=True,
                    capture_output=True,
                )
                self.assertEqual(r.returncode, code, r.stderr)

            # JSON output mode & --out file export
            out_path = tmp / "report.json"
            r_json = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "toklatch.py"),
                    "compare",
                    str(tmp / "a"),
                    str(tmp / "b"),
                    "--json",
                    "--out",
                    str(out_path),
                ],
                text=True,
                capture_output=True,
            )
            self.assertEqual(r_json.returncode, 1)
            parsed = json.loads(r_json.stdout)
            self.assertFalse(parsed["match"])
            self.assertEqual(parsed, json.loads(out_path.read_text(encoding="utf-8")))

            # Refuses overwriting existing --out
            err_buf = io.StringIO()
            with contextlib.redirect_stderr(err_buf):
                rc = main(["compare", str(tmp / "a"), str(tmp / "b"), "--out", str(out_path)])
            self.assertEqual(rc, 2)
            self.assertIn("refusing to overwrite", err_buf.getvalue())

            # Inspect subcommand
            r_ins = subprocess.run(
                [sys.executable, str(ROOT / "toklatch.py"), "inspect", str(tmp / "a")],
                text=True,
                capture_output=True,
            )
            self.assertEqual(r_ins.returncode, 0, r_ins.stderr)
            self.assertIn("TokLatch Snapshot", r_ins.stdout)

            # Version flag
            r_ver = subprocess.run(
                [sys.executable, str(ROOT / "toklatch.py"), "--version"],
                text=True,
                capture_output=True,
            )
            self.assertEqual(r_ver.returncode, 0)
            self.assertIn(__version__, r_ver.stdout)

    def test_examples_diff_reproducibility(self) -> None:
        ref_path = ROOT / "examples" / "reference.json"
        alt_path = ROOT / "examples" / "altered.json"
        diff_path = ROOT / "examples" / "diff.json"
        if ref_path.exists() and alt_path.exists() and diff_path.exists():
            computed = compare(
                json.loads(ref_path.read_text(encoding="utf-8")),
                json.loads(alt_path.read_text(encoding="utf-8")),
            )
            expected = json.loads(diff_path.read_text(encoding="utf-8"))
            self.assertEqual(computed, expected)


@unittest.skipUnless(
    importlib.util.find_spec("transformers") and importlib.util.find_spec("tokenizers"),
    "optional local Hugging Face tokenizer libraries required",
)
class HFTest(unittest.TestCase):
    def test_real_tokenizer_capture_and_compare(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            subprocess.run(
                [sys.executable, str(ROOT / "examples/build_fixture.py"), str(tmp / "tok")],
                check=True,
                capture_output=True,
                text=True,
            )
            base = [
                sys.executable,
                str(ROOT / "toklatch.py"),
                "capture",
                "--tokenizer",
                str(tmp / "tok"),
                "--cases",
                str(ROOT / "examples/cases.json"),
                "--label",
                "test",
            ]
            for name, extra in (
                ("a", []),
                ("b", ["--template", str(ROOT / "examples/changed.jinja")]),
            ):
                result = subprocess.run(
                    base + ["--out", str(tmp / name)] + extra,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
            r = compare(
                json.loads((tmp / "a").read_text(encoding="utf-8")),
                json.loads((tmp / "b").read_text(encoding="utf-8")),
            )
            status = {c["name"]: c["status"] for c in r["cases"]}
            self.assertEqual(
                status,
                {
                    "generate": "different",
                    "multi_turn": "different",
                    "completed": "match",
                    "tool_schema": "match",
                },
            )
            self.assertIn(
                "lookup",
                next(
                    c["text"]
                    for c in json.loads((tmp / "a").read_text(encoding="utf-8"))["cases"]
                    if c["name"] == "tool_schema"
                ),
            )


if __name__ == "__main__":
    unittest.main()
