"""Writes the sync version of sapysol from the async one::

    uv run scripts/generateSync.py           # write the sync version and its tests
    uv run scripts/generateSync.py --check   # only tell if it is out of date

Edit ``src/sapysol/_async`` and ``tests/asyncTests``, never their sync twins. Only ``_platform.py``
(and ``_loop.py`` behind it) is written by hand, because it is what makes them
different."""

from __future__ import annotations

import io
import re
import sys
import tokenize
from dataclasses import dataclass
from pathlib import Path

ROOT: Path = Path(__file__).parent.parent
FOLDERS: dict[Path, Path] = {
    ROOT / "src/sapysol/_async": ROOT / "src/sapysol/_sync",
    ROOT / "tests/asyncTests": ROOT / "tests/syncTests",
}
"""The folders that are written by hand, and what is made of them."""

HAND_WRITTEN: tuple[str, ...] = ("_platform.py", "_loop.py")

HEADER: str = "# Generated from {source} by scripts/generateSync.py. Do not edit.\n"

_OPENING: str = "([{"
_CLOSING: str = ")]}"
_KEYWORDS: tuple[str, ...] = ("return", "in", "not", "and", "or", "if", "else", "is", "yield", "for", "await")
_RENAMED: dict[str, str] = {"__aenter__": "__enter__", "__aexit__": "__exit__", "_async": "_sync"}

# Our own classes are called Async...; AsyncClient belongs to solana-py.
_ASYNC_NAME: re.Pattern[str] = re.compile(r"\bAsync(?!Client\b)([A-Z]\w*)")
_AWAIT_IN_PARENTHESES: re.Pattern[str] = re.compile(r"\(await ([\w.]+\([^()]*\))\)")
_ASYNC_WORD: re.Pattern[str] = re.compile(r"\b(?:await|async(?= (?:def|with|for)\b)) ")


@dataclass(frozen=True)
class Edit:
    """A replacement within one line."""

    start: int
    end: int
    text: str


Position = tuple[int, int]
"""A line, counted from 1, and a column, counted from 0."""


def Main() -> int:
    """Write or check all files."""
    isCheck: bool = "--check" in sys.argv[1:]
    expected: dict[Path, str] = {}

    existing: set[Path] = set()

    for source, target in FOLDERS.items():
        for file in sorted(source.rglob("*.py")):
            if file.name not in HAND_WRITTEN:
                header: str = HEADER.format(source=file.relative_to(ROOT).as_posix())
                expected[target / file.relative_to(source)] = header + ToSync(file.read_text())

        existing |= {file for file in target.rglob("*.py") if file.name not in HAND_WRITTEN}

    outdated: list[Path] = [file for file, text in expected.items()
                            if file not in existing or file.read_text() != text]
    unexpected: list[Path] = sorted(existing - set(expected))

    if isCheck:
        for file in [*outdated, *unexpected]:
            print(f"out of date: {file.relative_to(ROOT)}")

        return 1 if outdated or unexpected else 0

    for file in outdated:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(expected[file])

    for file in unexpected:
        file.unlink()

    print(f"{len(outdated)} files written, {len(unexpected)} removed")
    return 0


def ToSync(source: str) -> str:
    """Async code as sync code."""
    tokens: list[tokenize.TokenInfo] = list(tokenize.generate_tokens(io.StringIO(source).readline))
    edits: dict[int, list[Edit]] = {}
    texts: list[tokenize.TokenInfo] = []  # strings and comments of several lines

    for index, token in enumerate(tokens):
        line, column = token.start

        if token.type == tokenize.NAME and token.string in ("await", "async"):
            _Add(edits, line, Edit(start=column, end=tokens[index + 1].start[1], text=""))
        elif token.string == "Awaitable" and tokens[index + 1].string == ",":  # in an import
            _Add(edits, line, Edit(start=column, end=tokens[index + 2].start[1], text=""))
        elif token.string == "Awaitable" and tokens[index + 1].string == "[":
            # Awaitable[Result] is just Result.
            closing: Position = _Closing(tokens=tokens, opening=index + 1)
            _Add(edits, line, Edit(start=column, end=tokens[index + 1].end[1], text=""))
            _Add(edits, closing[0], Edit(start=closing[1], end=closing[1] + 1, text=""))
        elif token.type == tokenize.NAME:
            name: str = _RENAMED.get(token.string, _ASYNC_NAME.sub(r"\1", token.string))
            _Add(edits, line, Edit(start=column, end=token.end[1], text=name))
        elif token.type in (tokenize.STRING, tokenize.COMMENT):
            if token.start[0] == token.end[0]:
                _Add(edits, line, Edit(start=column, end=token.end[1], text=_TextToSync(token.string)))
            else:
                texts.append(token)
        elif token.string == "(" and tokens[index + 1].string == "await":
            if _IsRedundantParenthesis(tokens=tokens, opening=index):
                closing = _Closing(tokens=tokens, opening=index)
                _Add(edits, line, Edit(start=column, end=column + 1, text=""))
                _Add(edits, closing[0], Edit(start=closing[1], end=closing[1] + 1, text=""))

    lines: list[str] = ApplyEdits(source=source, tokens=tokens, edits=edits)

    for token in texts:
        for number in range(token.start[0], token.end[0] + 1):
            lines[number - 1] = _TextToSync(lines[number - 1])

    return "".join(lines)


def ApplyEdits(source: str, tokens: list[tokenize.TokenInfo], edits: dict[int, list[Edit]]) -> list[str]:
    """The edited lines. Lines that were aligned with an opening bracket still are."""
    brackets: list[Position] = []
    firstColumns: dict[int, int] = {}
    alignedWith: dict[int, Position] = {}

    for token in tokens:
        line, column = token.start

        if token.type in (tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.ENDMARKER):
            continue

        if line not in firstColumns:
            firstColumns[line] = column

            if brackets and brackets[-1][0] != line and brackets[-1][1] + 1 == column:
                alignedWith[line] = brackets[-1]

        if token.type == tokenize.OP and token.string in _OPENING:
            brackets.append((line, column))
        elif token.type == tokenize.OP and token.string in _CLOSING:
            brackets.pop()

    shifts: dict[int, int] = {}

    for line, (bracketLine, bracketColumn) in sorted(alignedWith.items()):
        # A bracket that is removed was one column wide, and so was its replacement in the count here.
        before: int = sum(len(edit.text) - (edit.end - edit.start) for edit in edits.get(bracketLine, [])
                          if edit.start <= bracketColumn)
        shifts[line] = before + shifts.get(bracketLine, 0)

    lines: list[str] = source.splitlines(keepends=True)

    for number in range(1, len(lines) + 1):
        text: str = lines[number - 1]

        for edit in sorted(edits.get(number, []), key=lambda edit: (edit.start, edit.end), reverse=True):
            text = text[:edit.start] + edit.text + text[edit.end:]

        shift: int = shifts.get(number, 0)
        lines[number - 1] = " " * shift + text if shift >= 0 else text[-shift:]

    return lines


def _IsRedundantParenthesis(tokens: list[tokenize.TokenInfo], opening: int) -> bool:
    """True for ``(await call())``, if ``call()`` needs no parentheses without the await."""
    before: tokenize.TokenInfo = tokens[opening - 1]
    isCall: bool = before.string in _CLOSING or (before.type == tokenize.NAME and before.string not in _KEYWORDS)

    if isCall:
        return False

    end: Position = _Closing(tokens=tokens, opening=opening)
    depth: int = 1

    for token in tokens[opening + 2:]:
        if token.start == end:
            return True

        if token.type == tokenize.OP and token.string in _OPENING:
            depth += 1
        elif token.type == tokenize.OP and token.string in _CLOSING:
            depth -= 1
        elif depth == 1 and (token.string in _KEYWORDS or token.type not in (tokenize.NAME, tokenize.NL)):
            if token.string != ".":
                return False

    return False


def _Closing(tokens: list[tokenize.TokenInfo], opening: int) -> Position:
    """Where the bracket that opens at this index is closed."""
    depth: int = 0

    for token in tokens[opening:]:
        if token.type == tokenize.OP and token.string in _OPENING:
            depth += 1
        elif token.type == tokenize.OP and token.string in _CLOSING:
            depth -= 1

            if depth == 0:
                return token.start

    raise ValueError(f"a bracket in line {tokens[opening].start[0]} is not closed")


def _TextToSync(text: str) -> str:
    """The code in a string or comment."""
    text = _AWAIT_IN_PARENTHESES.sub(r"\1", text).replace("sapysol._async.", "sapysol._sync.")
    return _ASYNC_NAME.sub(r"\1", _ASYNC_WORD.sub("", text))


def _Add(edits: dict[int, list[Edit]], line: int, edit: Edit) -> None:
    """Remember an edit of a line."""
    edits.setdefault(line, []).append(edit)


if __name__ == "__main__":
    sys.exit(Main())
