"""Golden snapshots and token-exact regression checks for rendered model chat inputs."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from hashlib import sha256
from pathlib import Path
from typing import Any

__version__ = "0.1.2"
__all__ = [
    "__version__",
    "capture",
    "case_id",
    "check_budget",
    "compare",
    "first_difference",
    "format_report",
    "format_snapshot",
    "load_json",
    "main",
    "validate_cases",
    "validate_snapshot",
]

_HEX_CHARS = frozenset("0123456789abcdef")
_ALLOWED_CASE_KEYS = frozenset({"name", "messages", "tools", "add_generation_prompt"})


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Reject ambiguous input instead of silently accepting the last value."""
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key!r}")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise ValueError(f"invalid JSON constant: {value}")


def load_json(path: str | Path) -> Any:
    """Load and parse a UTF-8 JSON file."""
    return json.loads(
        Path(path).read_text(encoding="utf-8"),
        object_pairs_hook=_unique_object,
        parse_constant=_reject_constant,
    )


def case_id(case: dict[str, Any]) -> str:
    """Compute a canonical SHA-256 hex digest locking the exact input case payload."""
    canonical = json.dumps(
        case,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )
    return sha256(canonical.encode("utf-8")).hexdigest()


def validate_cases(raw: Any) -> list[dict[str, Any]]:
    """Validate an input test suite array of chat template cases."""
    if not isinstance(raw, list) or not raw:
        raise ValueError("cases must be a nonempty JSON array")
    used: set[str] = set()
    for c in raw:
        if not isinstance(c, dict) or set(c) - _ALLOWED_CASE_KEYS:
            raise ValueError("case permits name, messages, tools, add_generation_prompt")
        name, messages = c.get("name"), c.get("messages")
        if not isinstance(name, str) or not name or name in used:
            raise ValueError("case names must be unique nonempty strings")
        used.add(name)
        if not isinstance(messages, list) or not messages:
            raise ValueError(f"{name}: messages must be a nonempty array")
        for m in messages:
            if not isinstance(m, dict) or not isinstance(m.get("role"), str):
                raise ValueError(f"{name}: each message needs a role")
        if not isinstance(c.get("add_generation_prompt", False), bool):
            raise ValueError(f"{name}: add_generation_prompt must be boolean")
        if "tools" in c and (
            not isinstance(c["tools"], list) or not all(isinstance(t, dict) for t in c["tools"])
        ):
            raise ValueError(f"{name}: tools must be an array of JSON objects")
    return raw


def capture(tokenizer: Any, cases: list[dict[str, Any]], label: str) -> dict[str, Any]:
    """Render chat templates and token IDs for all cases into a validated v1 snapshot."""
    rows: list[dict[str, Any]] = []
    for c in validate_cases(cases):
        kwargs: dict[str, Any] = {"add_generation_prompt": c.get("add_generation_prompt", False)}
        if "tools" in c:
            kwargs["tools"] = c["tools"]
        try:
            text = tokenizer.apply_chat_template(c["messages"], tokenize=False, **kwargs)
            ids = tokenizer.apply_chat_template(c["messages"], tokenize=True, **kwargs)
        except Exception as exc:
            raise ValueError(f"case {c['name']!r} rendering failed: {exc}") from exc
        rows.append(
            {
                "name": c["name"],
                "case_id": case_id(c),
                "text": text,
                "token_ids": ids,
            }
        )
    return validate_snapshot({"schema_version": 1, "label": label, "cases": rows})


def validate_snapshot(raw: Any) -> dict[str, Any]:
    """Validate a schema_version=1 snapshot dictionary."""
    if (
        not isinstance(raw, dict)
        or type(raw.get("schema_version")) is not int
        or raw["schema_version"] != 1
    ):
        raise ValueError("snapshot schema_version must be 1")
    if (
        not isinstance(raw.get("label"), str)
        or not isinstance(raw.get("cases"), list)
        or not raw["cases"]
    ):
        raise ValueError("snapshot needs label and nonempty cases")
    seen: set[str] = set()
    for r in raw["cases"]:
        if not isinstance(r, dict):
            raise ValueError("snapshot case must be object")
        name = r.get("name")
        if not isinstance(name, str) or not name or name in seen:
            raise ValueError("snapshot case names must be unique nonempty strings")
        seen.add(name)
        cid = r.get("case_id")
        if not isinstance(cid, str) or len(cid) != 64 or any(x not in _HEX_CHARS for x in cid):
            raise ValueError("invalid case_id")
        if not isinstance(r.get("text"), str):
            raise ValueError("snapshot text must be string")
        ids = r.get("token_ids")
        if not isinstance(ids, list) or not all(type(i) is int and i >= 0 for i in ids):
            raise ValueError("token_ids must be a flat list of nonnegative integers")
    return raw


def first_difference(
    a: str | Sequence[int], b: str | Sequence[int], k: int
) -> dict[str, Any] | None:
    """Locate the zero-based index and local context window of the first mismatch."""
    limit = min(len(a), len(b))
    for i in range(limit):
        if a[i] != b[i]:
            break
    else:
        i = limit
        if len(a) == len(b):
            return None
    start = max(0, i - k)
    return {
        "index": i,
        "left_length": len(a),
        "right_length": len(b),
        "left_nearby": a[start : i + k + 1],
        "right_nearby": b[start : i + k + 1],
    }


def compare(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    """Compare two validated snapshots and return a structured regression report."""
    validate_snapshot(left)
    validate_snapshot(right)
    a = {r["name"]: r for r in left["cases"]}
    b = {r["name"]: r for r in right["cases"]}
    rows: list[dict[str, Any]] = []
    for name in sorted(a.keys() | b.keys()):
        if name not in a or name not in b:
            rows.append(
                {
                    "name": name,
                    "status": "missing_left" if name not in a else "missing_right",
                }
            )
            continue
        x, y = a[name], b[name]
        if x["case_id"] != y["case_id"]:
            rows.append({"name": name, "status": "different_input"})
            continue
        td = first_difference(x["text"], y["text"], 28)
        ids = first_difference(x["token_ids"], y["token_ids"], 5)
        rows.append(
            {
                "name": name,
                "status": "different" if td or ids else "match",
                "text_diff": td,
                "token_diff": ids,
            }
        )
    return {
        "schema_version": 1,
        "left": left["label"],
        "right": right["label"],
        "match": all(r["status"] == "match" for r in rows),
        "cases": rows,
    }


def check_budget(
    snapshot: dict[str, Any],
    *,
    context: int,
    reserve: int = 0,
    baseline: dict[str, Any] | None = None,
    max_growth: int | None = None,
) -> dict[str, Any]:
    """Audit per-case prompt length and optional growth without copying prompt content.

    Headroom is signed and excludes the reserved response. A baseline adds
    identity checks even when no growth limit is requested.
    """
    if type(context) is not int or context <= 0:
        raise ValueError("context must be a positive integer")
    if type(reserve) is not int or not 0 <= reserve <= context:
        raise ValueError("reserve must be an integer between 0 and context")
    if max_growth is not None:
        if type(max_growth) is not int or max_growth < 0:
            raise ValueError("max_growth must be a nonnegative integer")
        if baseline is None:
            raise ValueError("--max-growth requires --baseline")
    current = {row["name"]: row for row in validate_snapshot(snapshot)["cases"]}
    previous = (
        {row["name"]: row for row in validate_snapshot(baseline)["cases"]}
        if baseline is not None
        else {}
    )
    limit = context - reserve
    rows: list[dict[str, Any]] = []
    for name in sorted(current.keys() | previous.keys()):
        new, old = current.get(name), previous.get(name)
        tokens = len(new["token_ids"]) if new is not None else None
        remaining = limit - tokens if tokens is not None else None
        growth: int | None = None
        issues: list[str] = []
        if remaining is not None and remaining < 0:
            issues.append("context_overflow")
        if new is None:
            issues.append("missing_candidate")
        elif baseline is not None:
            if old is None:
                issues.append("missing_baseline")
            elif old["case_id"] != new["case_id"]:
                issues.append("different_input")
            else:
                growth = len(new["token_ids"]) - len(old["token_ids"])
                if max_growth is not None and growth > max_growth:
                    issues.append("growth_exceeded")
        rows.append(
            {
                "name": name,
                "tokens": tokens,
                "remaining": remaining,
                "growth": growth,
                "issues": issues,
            }
        )
    return {
        "schema_version": 1,
        "context": context,
        "reserve": reserve,
        "prompt_limit": limit,
        "max_growth": max_growth,
        "compared": baseline is not None,
        "passed": not any(row["issues"] for row in rows),
        "cases": rows,
    }


def _format_budget(report: dict[str, Any]) -> str:
    failed = [case for case in report["cases"] if case["issues"]]
    status = "FAILED" if failed else "PASS"
    lines = [
        f"Token budget {status}  cases={len(report['cases'])}  failed={len(failed)}  "
        f"prompt_limit={report['prompt_limit']}"
    ]
    for case in failed:
        tokens = case["tokens"]
        measured = f"tokens={tokens} remaining={case['remaining']}" if tokens is not None else ""
        if case["growth"] is not None:
            measured += f" growth={case['growth']:+d}"
        if measured:
            measured += " "
        lines.append(
            f"  {_escape_visible(case['name'])}: {measured}issues={','.join(case['issues'])}"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Terminal formatting helpers (zero external dependencies)
# ---------------------------------------------------------------------------


class _Palette:
    def __init__(self, enabled: bool) -> None:
        self.reset = "\033[0m" if enabled else ""
        self.bold = "\033[1m" if enabled else ""
        self.dim = "\033[2m" if enabled else ""
        self.red = "\033[31m" if enabled else ""
        self.green = "\033[32m" if enabled else ""
        self.yellow = "\033[33m" if enabled else ""
        self.cyan = "\033[36m" if enabled else ""
        self.bold_red = "\033[1;31m" if enabled else ""
        self.bold_green = "\033[1;32m" if enabled else ""
        self.bold_yellow = "\033[1;33m" if enabled else ""
        self.bold_cyan = "\033[1;36m" if enabled else ""


class _Glyphs:
    def __init__(self, unicode_ok: bool) -> None:
        self.ok = "✓" if unicode_ok else "[OK]"
        self.fail = "✗" if unicode_ok else "[DIFF]"
        self.warn = "!" if unicode_ok else "[!]"
        self.arrow = "→" if unicode_ok else "->"
        self.ellipsis = "…" if unicode_ok else "..."
        self.branch = "├─" if unicode_ok else "+-"
        self.last = "└─" if unicode_ok else "\\-"
        self.pipe = "│ " if unicode_ok else "| "
        self.dot = "·" if unicode_ok else "|"
        self.eof = "∅" if unicode_ok else "<END>"


def _supports_unicode(stream: Any) -> bool:
    encoding = getattr(stream, "encoding", None) or "utf-8"
    try:
        "✓✗→…├─└─│·∅".encode(encoding)
        return True
    except (LookupError, UnicodeEncodeError):
        return False


def _safe_print(text: str, *, stream: Any = None) -> None:
    stream = sys.stdout if stream is None else stream
    encoding = getattr(stream, "encoding", None) or "utf-8"
    print(text.encode(encoding, errors="backslashreplace").decode(encoding), file=stream)


def _enable_windows_ansi() -> bool:
    if os.name != "nt":
        return True
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_ulong()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        return bool(kernel32.SetConsoleMode(handle, mode.value | 0x0004))
    except Exception:
        return False


def _resolve_color(choice: str, stream: Any) -> bool:
    if choice == "always":
        _enable_windows_ansi()
        return True
    if choice == "never" or "NO_COLOR" in os.environ or os.environ.get("TERM") == "dumb":
        return False
    is_tty = bool(hasattr(stream, "isatty") and stream.isatty())
    if is_tty and _enable_windows_ansi():
        return True
    return False


def _escape_visible(text: str) -> str:
    out: list[str] = []
    for ch in text:
        if ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif ord(ch) < 32 or ord(ch) == 127:
            out.append(f"\\x{ord(ch):02x}")
        else:
            out.append(ch)
    return "".join(out)


def _split_offset(left_seq: Sequence[Any], right_seq: Sequence[Any]) -> int:
    limit = min(len(left_seq), len(right_seq))
    for idx in range(limit):
        if left_seq[idx] != right_seq[idx]:
            return idx
    return limit


def _format_text_diff_lines(
    td: dict[str, Any],
    left_label: str,
    right_label: str,
    prefix_branch: str,
    prefix_cont: str,
    pal: _Palette,
    gl: _Glyphs,
) -> list[str]:
    idx = td["index"]
    l_near: str = td["left_nearby"]
    r_near: str = td["right_nearby"]
    pos = _split_offset(l_near, r_near)
    lead = gl.ellipsis if idx > pos else ""

    common = _escape_visible(l_near[:pos])
    l_tail = _escape_visible(l_near[pos:])
    r_tail = _escape_visible(r_near[pos:])

    pad = max(len(left_label), len(right_label))
    l_tag = left_label.ljust(pad)
    r_tag = right_label.ljust(pad)

    l_str = (
        f'"{pal.dim}{lead}{pal.reset}{common}{pal.bold_red}{l_tail}{pal.reset}"'
        if l_tail
        else f'"{pal.dim}{lead}{pal.reset}{common}" {pal.bold_red}{gl.eof}{pal.reset}'
    )
    r_str = (
        f'"{pal.dim}{lead}{pal.reset}{common}{pal.bold_green}{r_tail}{pal.reset}"'
        if r_tail
        else f'"{pal.dim}{lead}{pal.reset}{common}" {pal.bold_green}{gl.eof}{pal.reset}'
    )

    header = (
        f"    {pal.dim}{prefix_branch}{pal.reset} {pal.bold}text{pal.reset}   "
        f"{pal.cyan}char[{idx}]{pal.reset} "
        f"{pal.dim}(len {td['left_length']} {gl.arrow} {td['right_length']}){pal.reset}"
    )
    line_l = f"    {pal.dim}{prefix_cont}{pal.reset}   {pal.red}- {l_tag}{pal.reset} : {l_str}"
    line_r = f"    {pal.dim}{prefix_cont}{pal.reset}   {pal.green}+ {r_tag}{pal.reset} : {r_str}"

    inner_offset = len(f'   + {r_tag} : "{lead}{common}')
    if not r_tail:
        inner_offset += 2
    line_caret = (
        f"    {pal.dim}{prefix_cont}{pal.reset}"
        + " " * inner_offset
        + f"{pal.bold_yellow}^{pal.reset}"
    )
    return [header, line_l, line_r, line_caret]


def _format_token_seq(
    seq: list[int],
    pos: int,
    has_more_left: bool,
    has_more_right: bool,
    hi_color: str,
    pal: _Palette,
    gl: _Glyphs,
) -> str:
    parts: list[str] = []
    if has_more_left:
        parts.append(f"{pal.dim}{gl.ellipsis}{pal.reset}")
    for i, tok in enumerate(seq):
        if i == pos:
            parts.append(f"{hi_color}{tok}{pal.reset}")
        elif i > pos:
            parts.append(f"{pal.dim}{tok}{pal.reset}")
        else:
            parts.append(str(tok))
    if pos >= len(seq):
        parts.append(f"{hi_color}{gl.eof}{pal.reset}")
    elif has_more_right:
        parts.append(f"{pal.dim}{gl.ellipsis}{pal.reset}")
    return "[" + ", ".join(parts) + "]"


def _format_token_diff_lines(
    ids: dict[str, Any],
    left_label: str,
    right_label: str,
    prefix_branch: str,
    prefix_cont: str,
    pal: _Palette,
    gl: _Glyphs,
) -> list[str]:
    idx = ids["index"]
    l_near: list[int] = ids["left_nearby"]
    r_near: list[int] = ids["right_nearby"]
    pos = _split_offset(l_near, r_near)
    start = idx - pos
    l_more_right = start + len(l_near) < ids["left_length"]
    r_more_right = start + len(r_near) < ids["right_length"]

    pad = max(len(left_label), len(right_label))
    l_tag = left_label.ljust(pad)
    r_tag = right_label.ljust(pad)

    l_seq = _format_token_seq(l_near, pos, start > 0, l_more_right, pal.bold_red, pal, gl)
    r_seq = _format_token_seq(r_near, pos, start > 0, r_more_right, pal.bold_green, pal, gl)

    header = (
        f"    {pal.dim}{prefix_branch}{pal.reset} {pal.bold}tokens{pal.reset} "
        f"{pal.cyan}token[{idx}]{pal.reset} "
        f"{pal.dim}(len {ids['left_length']} {gl.arrow} {ids['right_length']}){pal.reset}"
    )
    line_l = f"    {pal.dim}{prefix_cont}{pal.reset}   {pal.red}- {l_tag}{pal.reset} : {l_seq}"
    line_r = f"    {pal.dim}{prefix_cont}{pal.reset}   {pal.green}+ {r_tag}{pal.reset} : {r_seq}"
    return [header, line_l, line_r]


def format_report(
    report: dict[str, Any], *, color: bool = False, unicode_glyphs: bool = True
) -> str:
    """Render a human-readable diff summary from a `compare()` report dictionary."""
    pal = _Palette(color)
    gl = _Glyphs(unicode_glyphs)
    left_label = _escape_visible(str(report["left"]))
    right_label = _escape_visible(str(report["right"]))
    cases: list[dict[str, Any]] = report["cases"]

    lines: list[str] = [
        f"{pal.bold_cyan}TokLatch{pal.reset} {pal.dim}v{__version__}{pal.reset} "
        f"{pal.dim}{gl.dot}{pal.reset} Comparing "
        f"{pal.bold}{left_label}{pal.reset} {gl.arrow} {pal.bold}{right_label}{pal.reset}",
        "",
    ]

    name_width = max((len(_escape_visible(str(c["name"]))) for c in cases), default=4)
    counts = {"match": 0, "different": 0, "other": 0}

    for c in cases:
        name = _escape_visible(str(c["name"])).ljust(name_width)
        status = c["status"]
        if status == "match":
            counts["match"] += 1
            lines.append(f"  {pal.bold_green}{gl.ok}{pal.reset} {name}  {pal.green}PASS{pal.reset}")
        elif status == "different":
            counts["different"] += 1
            lines.append(
                f"  {pal.bold_red}{gl.fail}{pal.reset} {pal.bold}{name}{pal.reset}  "
                f"{pal.bold_red}DIFF{pal.reset}"
            )
            td = c.get("text_diff")
            ids = c.get("token_diff")
            if td is not None:
                branch = gl.branch if ids is not None else gl.last
                cont = gl.pipe if ids is not None else "  "
                lines.extend(
                    _format_text_diff_lines(td, left_label, right_label, branch, cont, pal, gl)
                )
            if ids is not None:
                lines.extend(
                    _format_token_diff_lines(ids, left_label, right_label, gl.last, "  ", pal, gl)
                )
        elif status == "different_input":
            counts["other"] += 1
            lines.append(
                f"  {pal.bold_yellow}{gl.warn}{pal.reset} {pal.bold}{name}{pal.reset}  "
                f"{pal.bold_yellow}INPUT MISMATCH{pal.reset} "
                f"{pal.dim}(case_id digest differs){pal.reset}"
            )
        elif status == "missing_left":
            counts["other"] += 1
            lines.append(
                f"  {pal.bold_yellow}{gl.warn}{pal.reset} {pal.bold}{name}{pal.reset}  "
                f"{pal.bold_yellow}MISSING IN LEFT{pal.reset} "
                f"{pal.dim}(absent from {left_label!r}){pal.reset}"
            )
        elif status == "missing_right":
            counts["other"] += 1
            lines.append(
                f"  {pal.bold_yellow}{gl.warn}{pal.reset} {pal.bold}{name}{pal.reset}  "
                f"{pal.bold_yellow}MISSING IN RIGHT{pal.reset} "
                f"{pal.dim}(absent from {right_label!r}){pal.reset}"
            )

    lines.append("")
    total = len(cases)
    summary_parts = [f"{counts['match']} passed"]
    if counts["different"]:
        summary_parts.append(f"{counts['different']} differed")
    if counts["other"]:
        summary_parts.append(f"{counts['other']} mismatched/missing")
    summary_str = ", ".join(summary_parts) + f" ({total} total)"

    if report["match"]:
        lines.append(
            f"{pal.bold_green}Result: PASSED{pal.reset} {pal.dim}{gl.dot}{pal.reset} {summary_str}"
        )
    else:
        lines.append(
            f"{pal.bold_red}Result: FAILED{pal.reset} {pal.dim}{gl.dot}{pal.reset} {summary_str}"
        )
    return "\n".join(lines)


def format_snapshot(
    snapshot: dict[str, Any],
    *,
    case_name: str | None = None,
    color: bool = False,
    unicode_glyphs: bool = True,
) -> str:
    """Render a summary or single-case inspection view for a validated snapshot."""
    validate_snapshot(snapshot)
    pal = _Palette(color)
    gl = _Glyphs(unicode_glyphs)
    cases = snapshot["cases"]
    label = _escape_visible(snapshot["label"])

    if case_name is not None:
        matched = [c for c in cases if c["name"] == case_name]
        if not matched:
            raise ValueError(f"case {case_name!r} not found in snapshot {snapshot['label']!r}")
        c = matched[0]
        return "\n".join(
            [
                f"{pal.bold_cyan}TokLatch Snapshot{pal.reset} {pal.dim}{gl.dot}{pal.reset} "
                f"label={pal.bold}{label}{pal.reset} {pal.dim}{gl.dot}{pal.reset} "
                f"case={pal.bold}{_escape_visible(c['name'])}{pal.reset}",
                f"  {pal.dim}case_id :{pal.reset} {c['case_id']}",
                f"  {pal.dim}chars   :{pal.reset} {len(c['text'])}",
                f"  {pal.dim}tokens  :{pal.reset} {len(c['token_ids'])}",
                f"  {pal.dim}ids     :{pal.reset} {c['token_ids']}",
                f"  {pal.dim}text    :{pal.reset} {_escape_visible(c['text'])}",
            ]
        )

    lines = [
        f"{pal.bold_cyan}TokLatch Snapshot{pal.reset} {pal.dim}{gl.dot}{pal.reset} "
        f"label={pal.bold}{label}{pal.reset} "
        f"{pal.dim}(schema v{snapshot['schema_version']}, {len(cases)} cases){pal.reset}",
        "",
    ]
    w_name = max(len(_escape_visible(c["name"])) for c in cases)
    for c in cases:
        preview = _escape_visible(c["text"])
        if len(preview) > 44:
            preview = preview[:41] + gl.ellipsis
        lines.append(
            f"  {pal.bold}{_escape_visible(c['name']).ljust(w_name)}{pal.reset}  "
            f"{pal.dim}{c['case_id'][:10]}{pal.reset}  "
            f"{pal.cyan}{len(c['text']):>4} chars{pal.reset}  "
            f"{pal.cyan}{len(c['token_ids']):>4} toks{pal.reset}  "
            f'{pal.dim}"{preview}"{pal.reset}'
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------

_EPILOG = """examples:
  toklatch capture --tokenizer ./tokenizer --cases examples/cases.json --label base --out a.json
  toklatch compare examples/reference.json examples/altered.json
  toklatch compare examples/reference.json examples/altered.json --json
  toklatch inspect examples/reference.json --case generate
  toklatch budget examples/reference.json --context 24 --reserve 4

exit codes:
  0  Snapshots match, budget fits or capture/inspect succeeded
  1  Regression detected, budget exceeded or baseline inputs differ
  2  Invalid input schema, missing file, or runtime error
"""


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="toklatch",
        description=__doc__,
        epilog=_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("-V", "--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser(
        "capture",
        help="render cases into a snapshot using a local Hugging Face tokenizer",
    )
    s.add_argument("--tokenizer", required=True, type=Path, help="local tokenizer directory")
    s.add_argument("--cases", required=True, type=Path, help="input cases JSON file")
    s.add_argument("--label", required=True, help="snapshot label (e.g. 'baseline', 'pr-42')")
    s.add_argument("--template", type=Path, help="optional explicit Jinja template override")
    s.add_argument(
        "--out", required=True, type=Path, help="destination snapshot JSON path (must not exist)"
    )
    s.add_argument(
        "--color",
        choices=("auto", "always", "never"),
        default="auto",
        help="terminal color mode (default: auto)",
    )

    c = sub.add_parser(
        "compare",
        help="compare two snapshots; exits 1 on any text, token, or input difference",
    )
    c.add_argument("left", type=Path, help="baseline (left) snapshot JSON")
    c.add_argument("right", type=Path, help="candidate (right) snapshot JSON")
    c.add_argument(
        "--format",
        choices=("pretty", "json"),
        default="pretty",
        help="output format (default: pretty)",
    )
    c.add_argument(
        "-j",
        "--json",
        action="store_true",
        help="shorthand for --format json (emit schema_version=1 diff JSON)",
    )
    c.add_argument(
        "--out",
        type=Path,
        help="optional file path to write the structured JSON diff report (must not exist)",
    )
    c.add_argument(
        "--color",
        choices=("auto", "always", "never"),
        default="auto",
        help="terminal color mode (default: auto)",
    )

    budget = sub.add_parser("budget", help="check prompt headroom and optional growth limits")
    budget.add_argument("snapshot", type=Path, help="candidate snapshot")
    budget.add_argument("--context", type=int, required=True, help="total context size in tokens")
    budget.add_argument("--reserve", type=int, default=0, help="tokens reserved for generation")
    budget.add_argument("--baseline", type=Path, help="compare lengths for matching input cases")
    budget.add_argument("--max-growth", type=int, help="maximum added tokens per baseline case")
    budget.add_argument("--json", action="store_true", help="show counts for every case")
    budget.add_argument("--out", type=Path, help="write a new JSON budget report")

    ins = sub.add_parser(
        "inspect",
        help="summarize a snapshot or inspect a single captured case",
    )
    ins.add_argument("snapshot", type=Path, help="snapshot JSON file to inspect")
    ins.add_argument("--case", help="optional case name to show full text and token IDs")
    ins.add_argument(
        "--color",
        choices=("auto", "always", "never"),
        default="auto",
        help="terminal color mode (default: auto)",
    )
    return p


def main(argv: Sequence[str] | None = None) -> int:
    """Run the TokLatch CLI and return a deterministic exit code (0, 1, or 2)."""
    p = _build_parser()
    args = p.parse_args(argv)
    use_color = _resolve_color(getattr(args, "color", "auto"), sys.stdout)
    unicode_ok = _supports_unicode(sys.stdout)
    pal = _Palette(use_color)
    gl = _Glyphs(unicode_ok)

    try:
        if args.command == "capture":
            if args.out.exists():
                raise ValueError("refusing to overwrite snapshot; choose a new --out")
            if not args.tokenizer.is_dir():
                raise ValueError("--tokenizer must be an existing local directory")
            from transformers import AutoTokenizer

            tok = AutoTokenizer.from_pretrained(
                str(args.tokenizer.resolve()),
                local_files_only=True,
                trust_remote_code=False,
            )
            if args.template:
                tok.chat_template = args.template.read_text(encoding="utf-8")
            report = capture(tok, load_json(args.cases), args.label)
            with args.out.open("x", encoding="utf-8") as f:
                json.dump(report, f, indent=2, ensure_ascii=False, allow_nan=False)
                f.write("\n")
            _safe_print(
                f"{pal.bold_green}{gl.ok}{pal.reset} Saved {len(report['cases'])} cases "
                f"({pal.bold}{_escape_visible(args.label)}{pal.reset}) {gl.arrow} "
                f"{_escape_visible(str(args.out))}"
            )
            return 0

        if args.command == "inspect":
            snap = load_json(args.snapshot)
            _safe_print(
                format_snapshot(
                    snap,
                    case_name=args.case,
                    color=use_color,
                    unicode_glyphs=unicode_ok,
                )
            )
            return 0

        if args.command == "budget":
            budget = check_budget(
                load_json(args.snapshot),
                context=args.context,
                reserve=args.reserve,
                baseline=load_json(args.baseline) if args.baseline else None,
                max_growth=args.max_growth,
            )
            payload = json.dumps(budget, indent=2, ensure_ascii=True)
            if args.out:
                with args.out.open("x", encoding="utf-8") as dest:
                    dest.write(payload + "\n")
            _safe_print(payload if args.json else _format_budget(budget))
            return int(not budget["passed"])

        # compare
        if args.out and args.out.exists():
            raise ValueError("refusing to overwrite diff report; choose a new --out")
        report = compare(load_json(args.left), load_json(args.right))
        if args.out:
            with args.out.open("x", encoding="utf-8") as f:
                json.dump(report, f, indent=2, ensure_ascii=True)
                f.write("\n")
        output_fmt = "json" if args.json else args.format
        if output_fmt == "json":
            print(json.dumps(report, indent=2, ensure_ascii=True))
        else:
            _safe_print(format_report(report, color=use_color, unicode_glyphs=unicode_ok))
        return int(not report["match"])
    except (ImportError, OSError, ValueError, TypeError, RecursionError) as exc:
        _safe_print(f"toklatch: {_escape_visible(str(exc))}", stream=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
