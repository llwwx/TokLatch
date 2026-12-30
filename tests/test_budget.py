"""Length audits are deliberately independent of the exact snapshot diff gate."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path

from toklatch import check_budget, compare, load_json, main

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "examples/reference.json"


class BudgetTest(unittest.TestCase):
    def setUp(self):
        self.ref = load_json(SOURCE)
        self.alt = load_json(ROOT / "examples/altered.json")

    def test_exact_boundary_empty_prompt_and_generation_reserve(self):
        self.assertTrue(check_budget(self.ref, context=25, reserve=4)["passed"])
        overflow = check_budget(self.ref, context=24, reserve=4)
        self.assertFalse(overflow["passed"])
        self.assertEqual(
            overflow["cases"][-1],
            {
                "name": "tool_schema",
                "tokens": 21,
                "remaining": -1,
                "growth": None,
                "issues": ["context_overflow"],
            },
        )
        for case in self.ref["cases"]:
            case["token_ids"] = []
        self.assertTrue(check_budget(self.ref, context=1, reserve=1)["passed"])

    def test_growth_is_per_case_and_order_independent(self):
        self.ref["cases"].reverse()
        before = deepcopy(self.ref)
        data = check_budget(self.ref, context=40, baseline=self.alt, max_growth=0)
        self.assertEqual(
            [c["name"] for c in data["cases"] if c["issues"]], ["generate", "multi_turn"]
        )
        self.assertEqual(data["cases"][1]["growth"], 1)
        self.assertEqual(self.ref, before)
        self.assertTrue(
            check_budget(self.ref, context=40, baseline=self.alt, max_growth=1)["passed"]
        )

    def test_shorter_prompts_still_need_exact_comparison(self):
        result = check_budget(self.alt, context=32, baseline=self.ref, max_growth=0)
        self.assertEqual(result["cases"][1]["growth"], -1)
        self.assertTrue(result["passed"])
        self.assertFalse(compare(self.alt, self.ref)["match"])

    def test_missing_cases_and_changed_input_suppress_growth(self):
        self.ref["cases"].pop(0)
        self.alt["cases"].pop(1)
        self.alt["cases"][1]["case_id"] = "a" * 64
        rows = check_budget(self.alt, context=5, baseline=self.ref)["cases"]
        by_name = {c["name"]: c for c in rows}
        self.assertEqual(by_name["completed"]["issues"], ["context_overflow", "different_input"])
        self.assertIn("missing_baseline", by_name["generate"]["issues"])
        self.assertIn("missing_candidate", by_name["multi_turn"]["issues"])
        for name in ("generate", "completed", "multi_turn"):
            self.assertIsNone(by_name[name]["growth"])
        self.assertIsNone(by_name["multi_turn"]["remaining"])

    def test_budget_payload_omits_prompt_content(self):
        self.ref["cases"][1]["text"] = "sensitive prompt text"
        payload = json.dumps(check_budget(self.ref, context=16, baseline=self.alt))
        for value in ("sensitive", "token_ids", "case_id", "reference", "altered"):
            self.assertNotIn(value, payload)

    def test_limits_and_required_baseline(self):
        for kw in (
            {"context": 0},
            {"context": True},
            {"reserve": False},
            {"reserve": 25},
            {"reserve": -1},
            {"max_growth": 1},
            {"baseline": self.ref, "max_growth": True},
            {"baseline": self.ref, "max_growth": -1},
        ):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                check_budget(self.ref, **{"context": 24, **kw})

    def test_cli_output_created_once_and_only_on_valid_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "budget.json"
            argv = [
                "budget",
                str(SOURCE),
                "--context",
                "24",
                "--reserve",
                "4",
                "--out",
                str(path),
                "--json",
            ]
            with redirect_stderr(io.StringIO()):
                self.assertEqual(main([*argv, "--max-growth", "0"]), 2)
                self.assertFalse(path.exists())
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main(argv), 1)
            self.assertEqual(json.loads(out.getvalue()), load_json(path))
            original = path.read_bytes()
            with redirect_stderr(io.StringIO()):
                self.assertEqual(main(argv), 2)
            self.assertEqual(original, path.read_bytes())

    def test_cli_pass_and_terminal_escaping(self):
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["budget", str(SOURCE), "--context", "24"]), 0)
        self.assertIn("Token budget PASS", out.getvalue())
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "snapshot.json"
            self.ref["cases"][-1]["name"] = "x\n\x1b[1m"
            path.write_text(json.dumps(self.ref), encoding="utf-8")
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main(["budget", str(path), "--context", "20"]), 1)
        self.assertIn(r"x\n\x1b[1m", out.getvalue())
