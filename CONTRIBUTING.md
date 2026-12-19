# Contributing to TokLatch

Thanks for your interest in improving **TokLatch**! TokLatch stays intentionally small, auditable, and deterministic so teams can vendor or pin it in CI without dependency churn.

## Core Design Invariants

1. **Zero-dependency core**: `compare`, `inspect`, validation, and terminal diff formatting must rely strictly on the Python 3.10+ standard library. Optional third-party packages (`transformers`, `tokenizers`) are imported lazily inside `capture`.
2. **Offline & safe by default**: Never enable `trust_remote_code=True`, network downloads, or silent file overwrites (`--out` uses exclusive file creation). No `--fix` / auto-overwrite flag that could mask prompt regressions.
3. **Strict input locking**: Every case comparison must verify the canonical SHA-256 `case_id` before comparing rendered `text` or `token_ids`.
4. **Synthetic test data only**: Never commit real user conversations or proprietary prompts in fixtures, tests, or issue reports.

## Local Development Setup

```bash
# Run core stdlib tests (no third-party packages needed)
python -m unittest discover -s tests -v

# Optional: install Hugging Face tokenizer support + Ruff linter
pip install -e ".[hf,dev]"
ruff check toklatch.py examples/build_fixture.py tests/test_toklatch.py
python -m unittest discover -s tests -v
```

## Pull Request Checklist

- [ ] All stdlib and Hugging Face tokenizer unit tests pass (`python -m unittest discover -s tests -v`).
- [ ] CLI exit codes (`0` match, `1` diff/mismatch, `2` invalid input/error) remain deterministic.
- [ ] `examples/diff.json` stays reproducible against `examples/reference.json` and `examples/altered.json`.
- [ ] Documentation (`README.md` and `README_zh.md`) reflects any new CLI flag or public function.
