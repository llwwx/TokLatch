<h1 align="center">TokLatch</h1>

<div align="center">

**English** · [简体中文](README.zh-CN.md) · [CI](https://github.com/llwwx/TokLatch/actions/workflows/ci.yml) · [License](LICENSE)

</div>

<p align="center"><img src="assets/banner.svg" alt="The 21st prompt token enters the four positions reserved for the answer." width="960"></p>

<p align="center"><strong>Count prompt tokens and catch exact changes to the text a model receives.</strong></p>

<p align="center"><img src="assets/badges.svg" width="635" alt="TokLatch 0.1.2 · Python · stdlib · Ruff"></p>

**One minute from a checkout** · Reserve four tokens for the reply and check all four saved prompts. Python 3.10+ reads the synthetic snapshot without loading a model or tokenizer.

```bash
python toklatch.py budget examples/reference.json --context 24 --reserve 4
```

```text
Token budget FAILED  cases=4  failed=1  prompt_limit=20
  tool_schema: tokens=21 remaining=-1 issues=context_overflow
```

Exit `1` is intentional. With 4 tokens reserved, the 21-token tool prompt exceeds its 20-token limit by one. Counts apply to captured inputs only. Run `compare` separately for exact text and ID equality.

[Why TokLatch?](#why-toklatch) · [Quick start](#quick-start) · [Reading the result](#reading-the-result) · [Input, output and exit codes](#input-output-and-exit-codes) · [Release checks](#release-checks)

## Why TokLatch?

In modern LLM stacks, **the prompt you write is rarely the exact sequence of tokens the model sees**. Between your application's `messages` array and the transformer forward pass sit Jinja `chat_template` blocks, tool-calling JSON serializers, special-token rules, and `add_generation_prompt` markers.

Silent prompt regressions slip in whenever you:
- **Upgrade `transformers` or `tokenizers`** and subtle whitespace stripping (`{%- ... -%}`) or special-token splitting shifts token boundaries.
- **Refactor a Jinja `chat_template`** and accidentally omit a newline, an `<assistant>` generation marker or an `<end>` delimiter on multi-turn or tool-use turns.
- **Migrate across runtimes** (Hugging Face ↔ `vLLM` ↔ `llama.cpp` ↔ `SGLang`) and assume identical prompt serialization.

End-to-end LLM evaluations are slow, stochastic, and GPU-bound. **TokLatch** catches exact prompt and tokenization drift on CPU without generation, offline, with deterministic exit codes built for CI.

### Key Design Guarantees

- **Zero-Dependency Core** — Snapshot comparison, validation, and colorized diff rendering use **100% Python standard library** (`Python >= 3.10`). Single-file module (`toklatch.py`), trivial to audit or vendor.
- **Dual String + Token Pinpointing** — Text-only differences and token-only differences (e.g., special token added as raw string vs. dedicated token ID) are reported independently with zero-based offsets (`char[i]`, `token[i]`) and local context snippets.
- **Track the input (`case_id`)** — Every case records the canonical SHA-256 digest of its input (`name`, `messages`, optional `tools`, `add_generation_prompt`). Changed test inputs or missing cases fail loudly instead of producing false-green diffs.
- **Offline & Immutable by Design** — Local Hugging Face capture enforces `local_files_only=True` and `trust_remote_code=False`. Output writers refuse to overwrite existing snapshots (`--out`), with **no auto-fix flag** that could silently bless a broken prompt.

<p align="center">
  <img src="assets/concept.svg" width="960" alt="The reference ends in assistant ID 3, absent at index 7 in the altered sequence.">
</p>

## Quick start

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

<p align="center">
  <img src="assets/demo.svg" width="960" alt="One prompt is over budget, two changed cases differ and all four self-comparisons pass.">
</p>

## Reading the result

First verify that both snapshots represent the same request. If `case_id` changes, the case has status `different_input` and the comparison skips text and token offsets.

```python
from toklatch import compare, load_json

diff = compare(load_json("examples/reference.json"), load_json("examples/altered.json"))
case = next(c for c in diff["cases"] if c["name"] == "generate")
assert case["text_diff"]["index"] == 43
assert case["token_diff"]["index"] == 7
```

After installing the package, this command can gate a CI job.

```bash
python -m unittest discover -s tests -p test_toklatch.py
```

## Input, output and exit codes

| Item | Contract |
| --- | --- |
| `schema_version` | Integer `1`. A boolean or a decimal is invalid. |
| `name` / `case_id` | Names are unique. Each input digest uses 64 lowercase hexadecimal characters. |
| `token_ids` | A flat array of nonnegative integers. Ordering matters. |

`0` success · `1` difference, missing case or exceeded budget · `2` invalid input or destination.

Selected fields from the example report

```json
{"schema_version": 1, "left": "reference", "right": "altered", "match": false}
```

### Track growth after a template change

```bash
python toklatch.py budget examples/reference.json --context 32 --reserve 8 --baseline examples/altered.json --max-growth 0 --json
```

Restoring the generation marker adds one token each to `generate` and `multi_turn`. Both fit, but both exceed this zero-growth allowance. Each case gets its own limit. The Python API is `check_budget(snapshot, context=32, reserve=8, baseline=old, max_growth=0)`.

- `remaining = context - reserve - tokens`. Zero fits. Context must be positive and reserve must lie between zero and context.
- With a baseline, missing names or mismatched `case_id` values fail even without a growth limit. Only matched inputs get signed `growth`. A nonnegative `--max-growth` requires a baseline.
- The terminal lists failures. `--json` and `--out NEW.json` include every case with counts and issues, omitting prompt text and token IDs. Case names remain visible. Account for any additional runtime tokens when choosing the reserve.

## Local tokenizer capture (optional)

After installing the optional dependencies, the synthetic `WordLevel` tokenizer runs offline without model weights. Use a fresh directory name and new snapshot paths. The comparison at step 4 intentionally exits `1`. Run steps 5 and 6 separately if your shell stops on errors.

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
| `toklatch budget` | Check context headroom and optional per-case growth | `--context N`, `--reserve N`, `--baseline FILE`, `--max-growth N`, `--json`, `--out FILE` |
| `toklatch inspect` | Display a tabular overview of a snapshot or inspect one case's full text & IDs | `--case NAME`, `--color {auto,always,never}` |

### Deterministic Exit Codes

| Exit Code | Meaning | Typical CI Trigger |
| :---: | :--- | :--- |
| `0` | **Match / Success** | All case names, `case_id` digests, rendered `text`, and `token_ids` match identically (or `budget`, `capture` or `inspect` succeeded). |
| `1` | **Regression Detected** | Rendered string differed, `token_ids` differed, input `case_id` changed (`different_input`), a case was missing on either side or a token budget failed. |
| `2` | **Usage / Schema Error** | Invalid JSON or schema version, malformed case/snapshot fields, missing input file, tokenizer rendering error, or `--out` destination already exists. |

The terminal preserves exit codes on legacy encodings: unavailable characters are escaped, and control characters in labels/case names are displayed as visible escapes. JSON exports retain the original text and token IDs.

Emit machine-readable diff JSON (`schema_version=1`, matching [`examples/diff.json`](examples/diff.json)) for downstream tooling with `--json`.

```bash
toklatch compare examples/reference.json examples/altered.json --json
```

## Other Backends & Python API

A `vLLM`, `llama.cpp`, `SGLang`, `TensorRT-LLM` or in-house C++/Rust renderer can export a `schema_version=1` snapshot directly. This runnable adapter reuses `tiny-tokenizer` and `old.json` from the local capture above. For another runtime, replace the tokenizer setup and `render_and_tokenize` with its real output.

```python
import json
from pathlib import Path
from transformers import AutoTokenizer
import toklatch

tokenizer = AutoTokenizer.from_pretrained(
    "tiny-tokenizer", local_files_only=True, trust_remote_code=False
)


def render_and_tokenize(case):
    options = {"add_generation_prompt": case.get("add_generation_prompt", False)}
    if "tools" in case:
        options["tools"] = case["tools"]
    render = tokenizer.apply_chat_template
    text = render(case["messages"], tokenize=False, **options)
    ids = render(case["messages"], tokenize=True, **options)
    return text, ids


cases = toklatch.validate_cases(toklatch.load_json("examples/cases.json"))
rows = []
for case in cases:
    digest = toklatch.case_id(case)
    text, ids = render_and_tokenize(case)
    rows.append({"name": case["name"], "case_id": digest, "text": text, "token_ids": ids})

snapshot = toklatch.validate_snapshot(
    {"schema_version": 1, "label": "my-backend-v2", "cases": rows}
)
with Path("backend_v2.json").open("x", encoding="utf-8") as out:
    json.dump(snapshot, out, indent=2, ensure_ascii=False, allow_nan=False)
    out.write("\n")
```

The example creates `backend_v2.json` once. Choose a new path for another run. Inspect the tool case and compare all four cases to the original local capture.

```bash
toklatch inspect backend_v2.json --case tool_schema
toklatch compare old.json backend_v2.json --color never
```

The final line of the comparison is shown below. The snapshot labels differ, which is allowed.

```text
Result: PASSED · 4 passed (4 total)
```

> **Important Backend Rules**
> - Call `toklatch.case_id(case)` on the **exact same raw case object** (including identical optional `tools` and `add_generation_prompt` fields) used by your reference snapshot.
> - Record the actual rendered string and exact ordered token IDs produced by your backend. TokLatch compares snapshots; it cannot reconstruct a hosted closed API's hidden server-side prompt.
> - Do **not** compare `token_ids` across different vocabularies as semantic equivalence—TokLatch performs an exact input regression check.

## CI Integration

A CPU runner with Python is sufficient for this comparison. Commit your own `snapshots/golden.json` and `snapshots/candidate.json` or generate them before the comparison step.

```yaml
# .github/workflows/prompt-check.yml
name: Prompt Template Gate
on: [pull_request]

jobs:
  verify-chat-snapshots:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1
      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0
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
| | `cases[].name` | `str` | Unique, non-empty name in a non-empty `cases` array |
| | `cases[].case_id` | `str` | 64-char lowercase hex SHA-256 of canonical input case JSON |
| | `cases[].text` | `str` | Exact rendered prompt string |
| | `cases[].token_ids` | `list[int]` | Flat list of non-negative integers (`bool` strictly rejected) |

[Input cases](examples/cases.json) · [Reference snapshot](examples/reference.json) · [Diff report](examples/diff.json)

## Limitations & Scope

- **Observed-case equality only**: A passing comparison proves exact string and token-ID equality strictly for the tested cases. It is not a formal proof of global template equivalence, model output quality, or KV-cache reuse.
- **Adapter scope**: The built-in Hugging Face `capture` adapter targets text chat templates with JSON-compatible `tools`. Multimodal processors, non-standard custom keyword arguments, or proprietary hosted chat serializers should export `schema_version=1` snapshots directly from their real runtime.
- **Prompt privacy**: Snapshots store full rendered prompt text and token IDs. **Never publish snapshots captured from sensitive or proprietary user conversations.** All bundled fixtures in `examples/` are 100% synthetic.

## Release checks

Run from a fresh checkout in an isolated environment. See the [workflow](.github/workflows/ci.yml) for the full platform matrix.

```bash
python -m pip install ".[dev]" build "ruff==0.17.8" "transformers==4.57.6" "tokenizers==0.22.2"
ruff check .
ruff format --check .
python -m unittest discover -s tests -v
python -m build
python tools/check_release.py dist
```

## License

Released under the [Zero-Clause BSD (`0BSD`)](LICENSE) license.
