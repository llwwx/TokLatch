"""Build a deterministic local WordLevel tokenizer fixture (offline, no weights)."""

from __future__ import annotations

import argparse
from pathlib import Path

from tokenizers import Tokenizer
from tokenizers.models import WordLevel
from tokenizers.pre_tokenizers import WhitespaceSplit
from transformers import PreTrainedTokenizerFast

TEMPLATE = (
    "{% if tools %}{{ '<tools> ' + tools|tojson + ' <end> ' }}{% endif %}"
    "{% for m in messages %}{{ '<' + m['role'] + '> ' + m['content'] + ' <end> ' }}{% endfor %}"
    "{% if add_generation_prompt %}{{ '<assistant> ' }}{% endif %}"
)

VOCAB_WORDS = [
    "[UNK]",
    "<system>",
    "<user>",
    "<assistant>",
    "<end>",
    "hello",
    "world",
    "be",
    "brief",
]


def build(path: str | Path) -> Path:
    """Create and save the synthetic Hugging Face tokenizer fixture at `path`."""
    out_dir = Path(path)
    out_dir.mkdir(parents=True, exist_ok=False)
    vocab = {word: idx for idx, word in enumerate(VOCAB_WORDS)}
    backend = Tokenizer(WordLevel(vocab, unk_token="[UNK]"))
    backend.pre_tokenizer = WhitespaceSplit()
    tokenizer = PreTrainedTokenizerFast(
        tokenizer_object=backend,
        unk_token="[UNK]",
        additional_special_tokens=VOCAB_WORDS[1:5],
    )
    tokenizer.chat_template = TEMPLATE
    tokenizer.save_pretrained(out_dir)
    return out_dir


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", help="target directory to write tokenizer files (must not exist)")
    args = parser.parse_args()
    out = build(args.path)
    print(f"Built local tokenizer fixture -> {out}")


if __name__ == "__main__":
    main()
