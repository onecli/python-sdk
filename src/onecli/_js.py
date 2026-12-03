r"""JavaScript's string rules, where Node's SDK leans on them and Python's differ.

Python's ``str.strip()`` and the ``\s`` of ``re`` take a few characters
JavaScript does not (``\x1c`` to ``\x1f``, ``\x85``) and miss one it takes
(``\ufeff``). ``float()`` reads ``1_0`` and full-width digits, which
JavaScript's ``Number()`` refuses, and refuses ``0x10``, which it reads.
``len()`` and slices count code points, JavaScript counts UTF-16 units.
A Python string can hold a surrogate pair as two code points, where
JavaScript reads the one character they stand for.
"""

from __future__ import annotations

import re
from typing import Final

__all__ = [
    "JS_SPACE_CLASS",
    "js_integer",
    "js_length",
    "js_number",
    "js_pairs",
    "js_prefix",
    "js_trim",
    "js_usv",
]

# WhiteSpace and LineTerminator of ECMA-262: what `trim()`, `\s` and `Number()` skip.
_JS_SPACE: Final = (
    "\t\n\v\f\r \xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009"
    "\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
)
JS_SPACE_CLASS: Final = "".join(f"\\u{ord(c):04x}" for c in _JS_SPACE)
r"""The characters of JavaScript's ``\s``, written for a ``re`` character class."""

# StringNumericLiteral, the text Number() reads once the spaces around it are gone.
_DECIMAL: Final = re.compile(r"[+-]?(?:Infinity|(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)")
_RADIX: Final = {"x": 16, "o": 8, "b": 2}
_RADIX_RE: Final = re.compile(r"0(?:[xX][0-9A-Fa-f]+|[oO][0-7]+|[bB][01]+)")
_MAX_UTF16: Final = 0xFFFF
_SURROGATE: Final = re.compile("[\ud800-\udfff]")


def js_trim(text: str) -> str:
    """``text.trim()`` as JavaScript does it."""
    return text.strip(_JS_SPACE)


def js_number(text: str) -> float:
    """``Number(text)`` as JavaScript reads a string: NaN when it is not a number."""
    body = js_trim(text)
    if body == "":
        return 0.0
    if _RADIX_RE.fullmatch(body):
        whole = int(body[2:], _RADIX[body[1].lower()])
        try:
            return float(whole)
        except OverflowError:  # Past the largest double: JavaScript says Infinity.
            return float("inf")
    if _DECIMAL.fullmatch(body):
        return float(body.replace("Infinity", "inf"))
    return float("nan")


def js_prefix(text: str, units: int) -> str:
    """``text.slice(0, units)``: the first ``units`` UTF-16 code units.

    A pair cut in half leaves U+FFFD, which is what ``URLSearchParams`` sends
    for the lone half JavaScript would keep.
    """
    kept: list[str] = []
    used = 0
    for char in text:
        width = 2 if ord(char) > _MAX_UTF16 else 1
        if used + width > units:
            if used < units:
                kept.append("\ufffd")
            break
        kept.append(char)
        used += width
    return "".join(kept)


def js_length(text: str) -> int:
    """``text.length``: the number of UTF-16 code units."""
    return len(text) + sum(1 for char in text if ord(char) > _MAX_UTF16)


def js_pairs(text: str) -> str:
    """``text`` with each surrogate pair joined into its character, as JavaScript reads it.

    A lone surrogate is kept, for the caller to refuse.
    """
    if not _SURROGATE.search(text):
        return text
    return text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "surrogatepass")


def js_usv(text: str) -> str:
    """``text`` as JavaScript's USVString conversion gives it (``URLSearchParams``).

    Each surrogate pair is joined into its character, and a lone surrogate
    becomes U+FFFD.
    """
    if not _SURROGATE.search(text):
        return text
    return text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")


def js_integer(value: object) -> int | None:
    """``value`` as an int when ``Number.isInteger(value)`` would be true, else None.

    A whole float such as ``2.0`` counts. A bool does not: JavaScript's
    ``true`` is not a number.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None
