# Changelog

All notable changes to **TokLatch** are documented in this file.


## Unreleased

- Add budget and check_budget() to measure prompt headroom after generation reserve, optionally enforcing per-case growth against a matching baseline. Reports omit prompt text and token IDs.

## [0.1.2] - 2026-12-20

### Fixed
- Declare Jinja2 as an optional tokenizer-capture dependency so rendering works in fresh environments.
- Verify Jinja2 is installed before running the full tokenizer integration tests.

## [0.1.1] - 2026-12-20

### Fixed
- Fix Ruff findings without changing the snapshot or comparison schema.
- Require installed tokenizer libraries in the integration job.

## [0.1.0] - 2026-12-19

### Added
- Deterministic `schema_version=1` snapshot specification locking input cases with canonical SHA-256 `case_id` digests.
- `toklatch capture` CLI and `capture()` Python API for offline Hugging Face `AutoTokenizer` rendering (`local_files_only=True`, `trust_remote_code=False`) with optional `--template` Jinja override.
- `toklatch compare` CLI and `compare()` Python API reporting exact zero-based character (`char[i]`) and token (`token[i]`) divergence windows independently, plus `different_input`, `missing_left`, and `missing_right` guards.
- Zero-dependency ANSI/Unicode terminal diff tree renderer (`format_report`) with automatic ASCII fallback, `--json` / `--format {pretty,json}`, `--out` report export, and `--color {auto,always,never}`.
- `toklatch inspect` subcommand (`format_snapshot`) to summarize snapshot files or inspect single cases in the terminal.
- Offline synthetic WordLevel tokenizer fixture (`examples/build_fixture.py`) and pre-captured regression examples (`examples/`).
