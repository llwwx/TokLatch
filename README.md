[![CI](https://github.com/llwwx/TokLatch/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/llwwx/TokLatch/actions/workflows/ci.yml)

<div align="center">
  <img src="assets/banner.svg" alt="TokLatch — Golden Snapshots &amp; Token-Exact Regression Checks for LLM Chat Templates" width="100%">

  <p>
    <img src="assets/badge-python.svg" alt="Python 3.10+">
    <img src="assets/badge-deps.svg" alt="Zero Core Dependencies">
    <img src="assets/badge-hf.svg" alt="Hugging Face Optional">
    <img src="assets/badge-schema.svg" alt="Snapshot Schema v1">
    <a href="LICENSE"><img src="assets/badge-license.svg" alt="License: 0BSD"></a>
  </p>

  <p>
    <strong>English</strong> · <a href="README_zh.md">简体中文</a>
  </p>

  <p>
    <a href="#why-toklatch">Why TokLatch?</a> ·
    <a href="#quickstart">Quickstart</a> ·
    <a href="#cli-reference">CLI Reference</a> ·
    <a href="#other-backends--python-api">Other Backends</a> ·
    <a href="#ci-integration">CI Gate</a> ·
    <a href="#limitations--scope">Scope &amp; Limits</a>
  </p>
</div>

**TokLatch** compares rendered chat-template strings and exact integer `token_ids` across model versions, Jinja edits, or inference backends—**without loading model weights or making a single inference call**.

<p align="center">
  <img src="assets/terminal-demo.svg" alt="TokLatch Terminal Diff Output" width="100%">
</p>

Try the bundled regression check right now using only the Python standard library:

```bash
python toklatch.py compare examples/reference.json examples/altered.json
```

## Why TokLatch?

In modern LLM stacks, **the prompt you write is rarely the exact sequence of tokens the model sees**. Between your application's `messages` array and the transformer forward pass sit Jinja `chat_template` blocks, tool-calling JSON serializers, special-token rules, and `add_generation_prompt` markers.

Silent prompt regressions slip in whenever you:
- **Upgrade `transformers` or `tokenizers`** and subtle whitespace stripping (`{%- ... -%}`) or special-token splitting shifts token boundaries.
- **Refactor a Jinja `chat_template`** and accidentally omit `<assistant>` generation markers on multi-turn or tool-use turns.
- **Migrate across runtimes** (Hugging Face ↔ `vLLM` ↔ `llama.cpp` ↔ `SGLang`) and assume identical prompt serialization.

End-to-end LLM evaluations are slow, stochastic, and GPU-bound. **TokLatch** catches exact prompt and tokenization drift in **milliseconds on CPU**, offline, with deterministic exit codes built for CI.

<p align="center">
  <img src="assets/workflow.svg" alt="TokLatch Architecture Workflow" width="100%">
</p>

### Key Design Guarantees

- **Zero-Dependency Core** — Snapshot comparison, validation, and colorized diff rendering use **100% Python standard library** (`Python >= 3.10`). Single-file module (`toklatch.py`), trivial to audit or vendor.
- **Dual String + Token Pinpointing** — Text-only differences and token-only differences (e.g., special token added as raw string vs. dedicated token ID) are reported independently with zero-based offsets (`char[i]`, `token[i]`) and local context snippets.
- **Cryptographic Input Lock (`case_id`)** — Every case records the canonical SHA-256 digest of its input (`name`, `messages`, optional `tools`, `add_generation_prompt`). Changed test inputs or missing cases fail loudly instead of producing false-green diffs.
- **Offline & Immutable by Design** — Local Hugging Face capture enforces `local_files_only=True` and `trust_remote_code=False`. Output writers refuse to overwrite existing snapshots (`--out`), with **no auto-fix flag** that could silently bless a broken prompt.

## Installation

```bash
# Compare & inspect only (zero external dependencies)
pip install .

# Include local Hugging Face tokenizer capture support (tested with transformers 4.48.3)
pip install ".[hf]"
```

You can also invoke `python toklatch.py` directly from a checkout without installing anything.

## Quickstart

Build the included offline toy tokenizer (purely local synthetic vocabulary—no model weights, no network calls), capture baseline vs. altered Jinja templates, and run the diff gate:

```bash
pip install "transformers==4.48.3" tokenizers "jinja2>=3.1.0"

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

Verified offline on Python 3.10–3.12 (stdlib core & `transformers==4.48.3`, `tokenizers==0.21.4`). All unit tests and local fixture integration checks pass offline without model downloads.

## License

Released under the [Zero-Clause BSD (`0BSD`)](LICENSE) license.
