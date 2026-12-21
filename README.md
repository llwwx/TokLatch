# TokLatch

<div align="center">
  <img src="assets/banner.svg" width="100%" alt="TokLatch — Golden Snapshots and Token-Exact Chat Template Regression Checks">
</div>

[![CI](https://github.com/llwwx/TokLatch/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/llwwx/TokLatch/actions/workflows/ci.yml) [![Package smoke](https://github.com/llwwx/TokLatch/actions/workflows/package-smoke.yml/badge.svg?branch=main)](https://github.com/llwwx/TokLatch/actions/workflows/package-smoke.yml) [![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776ab.svg)](pyproject.toml) [![Zero core deps](https://img.shields.io/badge/core%20deps-0-009E73.svg)](pyproject.toml) [![0BSD](https://img.shields.io/badge/license-0BSD-blue.svg)](LICENSE)

**Protect the exact text and tokens fed into your language model with a reproducible regression gate.**

**English** · [简体中文](README_zh.md) · [Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md) · [Issues](https://github.com/llwwx/TokLatch/issues)

A template refactor, tokenizer upgrade, or inference-runtime migration can silently alter a model's actual input. TokLatch checks rendered strings, ordered token IDs, and case digests without model weights or inference calls.

<img src="assets/terminal-demo.svg" width="100%" alt="Actual terminal demo showing a missing assistant generation marker">

## Quickstart

Requires Python 3.10+. The comparison core uses only the standard library. Try the bundled synthetic snapshots:

```bash
git clone https://github.com/llwwx/TokLatch.git
cd TokLatch
python toklatch.py compare examples/reference.json examples/altered.json --color never
```

Actual output summary:

```text
Result: FAILED · 2 passed, 2 differed (4 total)
```

Exit status `1` is expected: `generate` and `multi_turn` have lost assistant-generation markers, while `completed` and `tool_schema` match. The report identifies the first divergent character and token independently.

Install the console command and compare a known-good snapshot:

```bash
python -m pip install .
toklatch compare examples/reference.json examples/reference.json
toklatch inspect examples/reference.json --case tool_schema
```

An identical comparison exits `0`. Add `--json` for a machine-readable report. Local Hugging Face capture is optional (see `.[hf]` integration below).

## Why TokLatch?

In modern LLM stacks, **the prompt you write is rarely the exact sequence of tokens the model sees**. Between your application's `messages` array and the transformer forward pass sit Jinja `chat_template` blocks, tool-calling JSON serializers, special-token rules, and `add_generation_prompt` markers.

Silent prompt regressions slip in whenever you:
- **Upgrade `transformers` or `tokenizers`** and subtle whitespace stripping (`{%- ... -%}`) or special-token splitting shifts token boundaries.
- **Refactor a Jinja `chat_template`** and accidentally omit `<assistant>` generation markers on multi-turn or tool-use turns.
- **Migrate across runtimes** (Hugging Face ↔ `vLLM` ↔ `llama.cpp` ↔ `SGLang`) and assume identical prompt serialization.

End-to-end LLM evaluations are slow, stochastic, and GPU-bound. **TokLatch** catches exact prompt and tokenization drift on CPU without generation, offline, with deterministic exit codes built for CI.

<p align="center">
  <img src="assets/workflow.svg" alt="TokLatch Architecture Workflow" width="100%">
</p>

### Key Design Guarantees

- **Zero-Dependency Core** — Snapshot comparison, validation, and colorized diff rendering use **100% Python standard library** (`Python >= 3.10`). Single-file module (`toklatch.py`), trivial to audit or vendor.
- **Dual String + Token Pinpointing** — Text-only differences and token-only differences (e.g., special token added as raw string vs. dedicated token ID) are reported independently with zero-based offsets (`char[i]`, `token[i]`) and local context snippets.
- **Cryptographic Input Lock (`case_id`)** — Every case records the canonical SHA-256 digest of its input (`name`, `messages`, optional `tools`, `add_generation_prompt`). Changed test inputs or missing cases fail loudly instead of producing false-green diffs.
- **Offline & Immutable by Design** — Local Hugging Face capture enforces `local_files_only=True` and `trust_remote_code=False`. Output writers refuse to overwrite existing snapshots (`--out`), with **no auto-fix flag** that could silently bless a broken prompt.

## Local tokenizer capture (optional)

Build the included offline toy tokenizer (purely local synthetic vocabulary—no model weights, no network calls), capture baseline vs. altered Jinja templates, and run the diff gate:

```bash
python -m pip install ".[hf]"

# 1. Build a tiny offline WordLevel tokenizer fixture
python examples/build_fixture.py tiny-tokenizer

# 2. Capture baseline snapshot
toklatch capture --tokenizer tiny-tokenizer --cases examples/cases.json --label old --out old.json

# 3. Capture candidate snapshot with an altered Jinja template (omits '<assistant> ' generation marker)
toklatch capture --tokenizer tiny-tokenizer --cases examples/cases.json --label new --template examples/changed.jinja --out new.json

# 4. Compare snapshots (exits 1 because 'generate' and 'multi_turn' regressed; 'completed' and 'tool_schema' pass)
toklatch compare old.json new.json

# 5. Inspect any snapshot or individual rendered case
toklatch inspect old.json
toklatch inspect old.json --case tool_schema

# 6. Run the unit test suite
python -m unittest discover -s tests -v
```

## CLI Reference

| Command | Description | Key Options |
| :--- | :--- | :--- |
| `toklatch capture` | Render `cases.json` into a `v1` snapshot via a local HF tokenizer directory | `--tokenizer DIR`, `--cases FILE`, `--label STR`, `--out FILE`, `--template JINJA` |
| `toklatch compare` | Compare `left` and `right` snapshots; fails if any case differs or is missing | `--format {pretty,json}`, `-j / --json`, `--out FILE`, `--color {auto,always,never}` |
| `toklatch inspect` | Display a tabular overview of a snapshot or inspect one case's full text & IDs | `--case NAME`, `--color {auto,always,never}` |

### Deterministic Exit Codes

| Exit Code | Meaning | Typical CI Trigger |
| :---: | :--- | :--- |
| `0` | **Match / Success** | All case names, `case_id` digests, rendered `text`, and `token_ids` match identically (or `capture`/`inspect` completed). |
| `1` | **Regression Detected** | Rendered string differed, `token_ids` differed, input `case_id` changed (`different_input`), or a case was missing on either side. |
| `2` | **Usage / Schema Error** | Invalid JSON or schema version, malformed case/snapshot fields, missing input file, or `--out` destination already exists. |

The terminal preserves exit codes on legacy encodings: unavailable characters are escaped, and control characters in labels/case names are displayed as visible escapes. JSON exports retain the original text and token IDs.

Emit machine-readable diff JSON (`schema_version=1`, matching [`examples/diff.json`](examples/diff.json)) for downstream tooling with `--json`:

```bash
toklatch compare examples/reference.json examples/altered.json --json
```

## Other Backends & Python API

TokLatch is **not** coupled to Hugging Face. Any inference backend (`vLLM`, `llama.cpp`, `SGLang`, `TensorRT-LLM`, or an internal C++/Rust prompt renderer) can export a `schema_version=1` JSON snapshot and use `toklatch compare` as an exact regression gate:

```python
import json
from pathlib import Path
import toklatch

cases = toklatch.validate_cases(toklatch.load_json("examples/cases.json"))

exported_rows = []
for case in cases:
    # Replace with your own backend's actual prompt formatter & tokenizer
    rendered_text, token_ids = my_backend.render_and_tokenize(
        messages=case["messages"],
        tools=case.get("tools"),
        add_generation_prompt=case.get("add_generation_prompt", False),
    )
    exported_rows.append({
        "name": case["name"],
        "case_id": toklatch.case_id(case),  # SHA-256 digest of the exact raw case dict
        "text": rendered_text,
        "token_ids": token_ids,             # Exact ordered list[int] of nonnegative token IDs
    })

snapshot = toklatch.validate_snapshot({
    "schema_version": 1,
    "label": "my-backend-v2",
    "cases": exported_rows,
})
Path("backend_v2.json").write_text(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
```

> **Important Backend Rules**
> - Call `toklatch.case_id(case)` on the **exact same raw case object** (including identical optional `tools` and `add_generation_prompt` fields) used by your reference snapshot.
> - Record the actual rendered string and exact ordered token IDs produced by your backend. TokLatch compares snapshots; it cannot reconstruct a hosted closed API's hidden server-side prompt.
> - Do **not** compare `token_ids` across different vocabularies as semantic equivalence—TokLatch performs an exact input regression check.

## CI Integration

Gate pull requests in GitHub Actions with zero GPU runners and zero external dependencies:

```yaml
# .github/workflows/prompt-check.yml
name: Prompt Template Gate
on: [pull_request]

jobs:
  verify-chat-snapshots:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - name: Compare candidate chat template snapshot against golden baseline
        run: python toklatch.py compare snapshots/golden.json snapshots/candidate.json
```

## Snapshot Schema (`v1`)

| Object | Field | Type | Invariant |
| :--- | :--- | :--- | :--- |
| **Input Case** (`cases.json`) | `name` | `str` | Unique, non-empty case identifier |
| | `messages` | `list[dict]` | Non-empty array of message objects, each with string `"role"` |
| | `tools` *(optional)* | `list[dict]` | Array of JSON tool-definition objects |
| | `add_generation_prompt` *(optional)* | `bool` | Defaults to `false` when omitted |
| **Snapshot** (`*.json`) | `schema_version` | `int` | Must equal `1` |
| | `label` | `str` | Human-readable snapshot tag (e.g. `"reference"`, `"pr-108"`) |
| | `cases[].case_id` | `str` | 64-char lowercase hex SHA-256 of canonical input case JSON |
| | `cases[].text` | `str` | Exact rendered prompt string |
| | `cases[].token_ids` | `list[int]` | Flat list of non-negative integers (`bool` strictly rejected) |

## Limitations & Scope

- **Observed-case equality only**: A passing comparison proves exact string and token-ID equality strictly for the tested cases. It is not a formal proof of global template equivalence, model output quality, or KV-cache reuse.
- **Adapter scope**: The built-in Hugging Face `capture` adapter targets text chat templates with JSON-compatible `tools`. Multimodal processors, non-standard custom keyword arguments, or proprietary hosted chat serializers should export `schema_version=1` snapshots directly from their real runtime.
- **Prompt privacy**: Snapshots store full rendered prompt text and token IDs. **Never publish snapshots captured from sensitive or proprietary user conversations.** All bundled fixtures in `examples/` are 100% synthetic.

## Verified Environment (`v0.1.0`)

Verified offline on Python 3.10–3.12 (stdlib core & `transformers==4.48.3`, `tokenizers==0.21.4`). This is the historical v0.1.0 environment. For current cross-platform and dependency checks, consult the live CI workflow; model weights are not required.

## License

Released under the [Zero-Clause BSD (`0BSD`)](LICENSE) license.
