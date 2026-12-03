"""Make the sync client from the async one.

``src/onecli/_async`` is written by hand. This script turns every module in
it into its twin in ``src/onecli/_sync`` with a few word rules (the approach
httpcore takes), so the two can never drift. The test suite is made the same
way, from ``tests/_async`` into ``tests/_sync``.

Not made: ``__init__.py`` and ``_io.py`` on each side. ``_io.py`` is the one
seam (sleep, locks, the connection pool, deadlines) and each side writes its
own.

``--check`` writes nothing and fails when a made file differs from the one
in the tree, or when a file in a sync folder has no async source.
"""

from __future__ import annotations

import argparse
import difflib
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAIRS = (
    (ROOT / "src/onecli/_async", ROOT / "src/onecli/_sync"),
    (ROOT / "tests/_async", ROOT / "tests/_sync"),
)
HAND_WRITTEN = frozenset({"__init__.py", "_io.py", "conftest.py"})
HEADER = "# Made from {source} by scripts/gen_sync.py. Do not edit.\n"

# Word rules, applied in order. Each is a regex and its replacement.
RULES: tuple[tuple[str, str], ...] = (
    (r"\basync def\b", "def"),
    (r"\basync with\b", "with"),
    (r"\basync for\b", "for"),
    (r"\bawait ", ""),
    (r"\b__aenter__\b", "__enter__"),
    (r"\b__aexit__\b", "__exit__"),
    (r"\baclose\b", "close"),
    (r"\baiter_bytes\b", "iter_bytes"),
    (r"\bonecli\._async\b", "onecli._sync"),
    (r"\btests\._async\b", "tests._sync"),
    (r"\b_async/", "_sync/"),
    # AsyncOneCLI -> OneCLI, httpx2.AsyncClient -> httpx2.Client, AsyncIterator -> Iterator.
    (r"\bAsync([A-Z]\w*)", r"\1"),
    # async_paginate -> paginate, test_async_x -> test_x.
    (r"\basync_(\w+)", r"\1"),
    (r"\b_async_(\w+)", r"_\1"),
    # Tests: the anyio marker runs an async test on every backend. A sync test needs none.
    (r"^pytestmark = pytest\.mark\.anyio\n", ""),
    (r"^\s*@pytest\.mark\.anyio\n", ""),
)

# Words that must not be left in a made file.
LEFTOVER = re.compile(r"\b(?:async|await|Async\w*|anyio|aclose|aiter\w*|asyncio|trio|Awaitable)\b")


@dataclass(frozen=True, slots=True)
class Made:
    """One made file: where it goes and what it holds."""

    target: Path
    text: str


def _drop_awaitable(text: str) -> str:
    """``Awaitable[X]`` becomes ``X``, brackets matched."""
    out: list[str] = []
    rest = text
    while (at := rest.find("Awaitable[")) != -1:
        out.append(rest[:at])
        depth = 0
        start = at + len("Awaitable[")
        for index in range(start, len(rest)):
            char = rest[index]
            if char == "[":
                depth += 1
            elif char == "]":
                if depth == 0:
                    out.append(rest[start:index])
                    rest = rest[index + 1 :]
                    break
                depth -= 1
        else:
            msg = "Awaitable[ with no closing bracket"
            raise SystemExit(msg)
    out.append(rest)
    return "".join(out)


def unasync(text: str) -> str:
    """The sync twin of one async module."""
    text = _drop_awaitable(text)
    for pattern, replacement in RULES:
        text = re.sub(pattern, replacement, text, flags=re.MULTILINE)
    return text


def _tidy(text: str, target: Path) -> str:
    """Tidy a made file as the tree's ruff settings tidy ``target``: unused imports out, format."""
    name = str(target.relative_to(ROOT))
    for command in (
        ["check", "--fix", "--exit-zero", "--quiet", "--stdin-filename", name, "-"],
        ["format", "--quiet", "--stdin-filename", name, "-"],
    ):
        text = subprocess.run(  # noqa: S603 - fixed arguments, our own source
            [sys.executable, "-m", "ruff", *command],
            input=text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
            cwd=ROOT,
        ).stdout
    return text


def make_all() -> tuple[list[Made], list[str]]:
    """Every made file, tidied; and the problems found."""
    made: list[Made] = []
    problems: list[str] = []
    for source_dir, target_dir in PAIRS:
        if not source_dir.is_dir():
            continue
        for source in sorted(source_dir.rglob("*.py")):
            if source.name in HAND_WRITTEN:
                continue
            target = target_dir / source.relative_to(source_dir)
            header = HEADER.format(source=source.relative_to(ROOT).as_posix())
            text = _tidy(header + unasync(source.read_text(encoding="utf-8")), target)
            # After tidying, so an unused import (Awaitable) is gone. Line 1 names the source.
            for number, line in enumerate(text.splitlines()[1:], start=2):
                if LEFTOVER.search(line):
                    where = f"{target.relative_to(ROOT)}:{number}"
                    problems.append(f"{where}: left over: {line.strip()}")
            made.append(Made(target, text))
    return made, problems


def _strays(made: list[Made]) -> list[Path]:
    """Files in a sync folder that no async file makes."""
    wanted = {m.target for m in made}
    strays: list[Path] = []
    for _, target_dir in PAIRS:
        if target_dir.is_dir():
            strays.extend(
                path
                for path in sorted(target_dir.rglob("*.py"))
                if path.name not in HAND_WRITTEN and path not in wanted
            )
    return strays


def _check(made: list[Made], strays: list[Path]) -> int:
    """Compare the made files with the tree. 0 when they match."""
    stale = False
    for m in made:
        current = m.target.read_text(encoding="utf-8") if m.target.exists() else ""
        if current != m.text:
            stale = True
            name = str(m.target.relative_to(ROOT))
            sys.stderr.writelines(
                difflib.unified_diff(
                    current.splitlines(keepends=True),
                    m.text.splitlines(keepends=True),
                    name,
                    "made",
                )
            )
    for stray in strays:
        stale = True
        print(f"{stray.relative_to(ROOT)}: no async file makes it", file=sys.stderr)
    if stale:
        print("The sync code is stale: run uv run python scripts/gen_sync.py", file=sys.stderr)
        return 1
    print("The sync code matches the async code.")
    return 0


def _write(made: list[Made], strays: list[Path]) -> None:
    """Write the made files that changed, and remove the strays."""
    for m in made:
        m.target.parent.mkdir(parents=True, exist_ok=True)
        if not m.target.exists() or m.target.read_text(encoding="utf-8") != m.text:
            m.target.write_text(m.text, encoding="utf-8")
            print(f"wrote {m.target.relative_to(ROOT)}")
    for stray in strays:
        stray.unlink()
        print(f"removed {stray.relative_to(ROOT)}")


def main() -> int:
    """Write the sync files, or with ``--check`` compare them."""
    parser = argparse.ArgumentParser(description="Make the sync client from the async one.")
    parser.add_argument("--check", action="store_true", help="compare, write nothing")
    args = parser.parse_args()

    made, problems = make_all()
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        return 1
    strays = _strays(made)
    if args.check:
        return _check(made, strays)
    _write(made, strays)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
