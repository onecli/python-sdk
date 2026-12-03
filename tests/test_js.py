"""JavaScript's string and number rules, where Node's SDK leans on them.

Every expected value was read from Node 24.
"""

from __future__ import annotations

import math
import re

import pytest

from onecli._js import (
    JS_SPACE_CLASS,
    js_integer,
    js_length,
    js_number,
    js_pairs,
    js_prefix,
    js_trim,
    js_usv,
)

NAN = float("nan")
INF = float("inf")


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("", 0),
        (" ", 0),
        ("0", 0),
        ("7", 7),
        (" 7 ", 7),
        ("\xa07\ufeff", 7),
        ("1.5", 1.5),
        (".5", 0.5),
        ("5.", 5),
        ("1e3", 1000),
        ("1E-3", 0.001),
        ("+1", 1),
        ("-1", -1),
        ("0x10", 16),
        ("0X1f", 31),
        ("0o17", 15),
        ("0b101", 5),
        ("-0x10", NAN),
        ("0x", NAN),
        ("1_0", NAN),
        ("\u0661\u0662", NAN),
        ("\uff17", NAN),
        ("Infinity", INF),
        ("-Infinity", -INF),
        ("+Infinity", INF),
        ("infinity", NAN),
        ("inf", NAN),
        ("NaN", NAN),
        ("1e400", INF),
        ("0x" + "f" * 300, INF),
        ("12abc", NAN),
        ("1 2", NAN),
        ("\u2028 3 \u3000", 3),
        ("\x1c3", NAN),
        ("\x853", NAN),
        ("00", 0),
        ("08", 8),
        ("0.0.1", NAN),
        ("e5", NAN),
        ("1e", NAN),
        ("--1", NAN),
        (". 5", NAN),
    ],
)
def test_js_number_reads_text_as_number_does(text: str, number: float) -> None:
    got = js_number(text)
    if math.isnan(number):
        assert math.isnan(got)
    else:
        assert got == number


@pytest.mark.parametrize(
    ("text", "trimmed"),
    [
        ("  a  ", "a"),
        ("\ufeff\u2028a\u3000\xa0", "a"),
        ("\t\n\v\f\r a", "a"),
        # Python's strip() takes these; JavaScript's trim() does not.
        ("\x1ca\x1f", "\x1ca\x1f"),
        ("\x85a", "\x85a"),
        ("\u200ba", "\u200ba"),
        ("", ""),
    ],
)
def test_js_trim(text: str, trimmed: str) -> None:
    assert js_trim(text) == trimmed


def test_the_space_class_is_javascripts_backslash_s() -> None:
    pattern = re.compile(f"[{JS_SPACE_CLASS}]")
    assert pattern.fullmatch("\ufeff")
    assert pattern.fullmatch("\u2029")
    assert not pattern.fullmatch("\x85")
    assert not pattern.fullmatch("\x1c")
    assert not pattern.fullmatch("\u200b")


@pytest.mark.parametrize(
    ("text", "units", "prefix"),
    [
        ("abc", 2, "ab"),
        ("abc", 5, "abc"),
        ("abc", 0, ""),
        ("a\U0001f600b", 3, "a\U0001f600"),
        # A pair cut in half: what URLSearchParams sends for the lone half.
        ("a\U0001f600b", 2, "a\ufffd"),
        ("\U0001f600", 1, "\ufffd"),
        ("\u00e9t\u00e9", 2, "\u00e9t"),
    ],
)
def test_js_prefix_counts_utf16_units(text: str, units: int, prefix: str) -> None:
    assert js_prefix(text, units) == prefix


@pytest.mark.parametrize(
    ("text", "length"), [("", 0), ("abc", 3), ("\U0001f600", 2), ("a\U0001f600\u00e9", 4)]
)
def test_js_length_counts_utf16_units(text: str, length: int) -> None:
    assert js_length(text) == length


@pytest.mark.parametrize(
    ("text", "usv", "pairs"),
    [
        ("plain é", "plain é", "plain é"),
        ("\U0001f600", "\U0001f600", "\U0001f600"),
        # A pair written as two code points is the one character, as in JavaScript.
        ("\ud83d\ude00", "\U0001f600", "\U0001f600"),
        ("\ud800", "\ufffd", "\ud800"),
        ("a\udc00b", "a\ufffdb", "a\udc00b"),
        ("\ude00\ud83d", "\ufffd\ufffd", "\ude00\ud83d"),
        ("x\ud800\ud800y", "x\ufffd\ufffdy", "x\ud800\ud800y"),
    ],
)
def test_js_usv_and_js_pairs_read_surrogates_as_javascript_does(
    text: str, usv: str, pairs: str
) -> None:
    assert js_usv(text) == usv
    assert js_pairs(text) == pairs


@pytest.mark.parametrize(
    ("value", "whole"),
    [
        (0, 0),
        (7, 7),
        (-3, -3),
        (2.0, 2),
        (1e3, 1000),
        (1.5, None),
        (NAN, None),
        (INF, None),
        (True, None),
        (False, None),
        ("7", None),
        (None, None),
    ],
)
def test_js_integer_is_number_is_integer(value: object, whole: int | None) -> None:
    got = js_integer(value)
    assert got == whole
    assert got is None or type(got) is int
