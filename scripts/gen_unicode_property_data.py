#!/usr/bin/env python3
"""Write pcc/stdlib/_unicodedata_properties.py from CPython's unicodedata.

It holds the character properties that ``unicodedata`` reads and does not keep
itself, and what Unicode 3.2.0 said (``unicodedata.ucd_3_2_0``). Run it with
the CPython version pcc targets; ``--check`` compares.
"""
from __future__ import annotations

import argparse
import sys
import unicodedata
from pathlib import Path

_STDLIB = Path(__file__).resolve().parents[1] / "pcc" / "stdlib"
_TARGET = _STDLIB / "_unicodedata_properties.py"
_POINTS = range(0x110000)
_OLD = unicodedata.ucd_3_2_0


def _bytes(name, data):
    rows = [f"{name} = ("]
    for start in range(0, len(data), 40):
        rows.append(f"    {bytes(data[start : start + 40])!r}")
    return "\n".join([*rows, ")", ""])


def _runs(name, read, names):
    """Four bytes for each run: where it starts and the number of its value."""
    names = list(names)
    data, last = bytearray(), None
    for point in _POINTS:
        value = read(chr(point))
        if value != last:
            if value not in names:
                names.append(value)
            data += point.to_bytes(3, "little")
            data.append(names.index(value))
            last = value
    return f"{name}_NAMES = {tuple(names)!r}\n" + _bytes(name, data)


def _ranges(name, holds):
    """Six bytes for each range: its first and last character."""
    data, first = bytearray(), None
    for point in range(0x110001):
        inside = point < 0x110000 and holds(chr(point))
        if inside and first is None:
            first = point
        elif not inside and first is not None:
            data += first.to_bytes(3, "little") + (point - 1).to_bytes(3, "little")
            first = None
    return _bytes(name, data)


def _numbers():
    """(first, last, kind, value of the first, step) for the numeric characters."""
    rows = []
    for point in _POINTS:
        character = chr(point)
        value = unicodedata.numeric(character, None)
        if value is None:
            continue
        kind = 1
        if unicodedata.digit(character, None) is not None:
            kind = 2 if unicodedata.decimal(character, None) is None else 3
        number = int(value) if value == int(value) else value
        if rows:
            first, last, was, start, step = rows[-1]
            if last + 1 == point and was == kind and type(start) is int and type(number) is int:
                if first == last and number - start in (0, 1):
                    rows[-1] = (first, point, kind, start, number - start)
                    continue
                if first < last and number == start + (point - first) * step:
                    rows[-1] = (first, point, kind, start, step)
                    continue
        rows.append((point, point, kind, number, 0))
    body = "\n".join(f"    ({first:#x}, {last:#x}, {kind}, {start!r}, {step})," for first, last, kind, start, step in rows)
    return f"NUMBERS = (\n{body}\n)\n"


def _old_numbers():
    rows = []
    for point in _POINTS:
        character = chr(point)
        if _OLD.category(character) == "Cn":
            continue
        old = _OLD.decimal(character, None), _OLD.numeric(character, None)
        if old != (unicodedata.decimal(character, None), unicodedata.numeric(character, None)):
            rows.append(f"    {point:#x}: {old!r},")
        assert _OLD.digit(character, None) == unicodedata.digit(character, None)
    return "NUMBERS_3_2 = {\n" + "\n".join(rows) + "\n}\n"


def _blocks():
    rows, last = [], None
    for point in _POINTS:
        name = unicodedata.block(chr(point))
        if name != last:
            rows.append((point, name))
            last = name
    body = "\n".join(f"    ({point:#x}, {name!r})," for point, name in rows)
    return f"BLOCKS = (\n{body}\n)\n"


def _other_names():
    """The names that ``lookup`` knows and ``name`` does not give."""
    source = (_STDLIB / "unicodedata.py").read_text(encoding="utf-8")
    values = {}
    for wanted in ("_NAME_BLOCK", "_NAME_DATA"):
        at = source.index(f"\n{wanted} = ") + 1
        end = source.index("\n)", at) + 2 if source[at:].startswith(f"{wanted} = (") else source.index("\n", at)
        exec(source[at:end], values)
    names, previous, at, index, data = [], b"", 0, 0, values["_NAME_DATA"]
    while at < len(data):
        if index % values["_NAME_BLOCK"] == 0:
            previous = b""
        stop = data.index(b":", at + 1)
        name = previous[: data[at] - 32] + data[at + 1 : stop]
        end = data.index(b";", stop + 1)
        codes = [int(code, 16) for code in data[stop + 1 : end].split(b" ")]
        if len(codes) == 1 and unicodedata.name(chr(codes[0]), "").encode() != name:
            names.append(name)
        previous = name
        at = end + 1
        index += 1
    return "# Names of single characters that are aliases.\n" + _bytes("ALIASES", b";" + b";".join(names) + b";")


def _corrections():
    rows = []
    for point in _POINTS:
        character = chr(point)
        if _OLD.category(character) != "Cn":
            old = _OLD.normalize("NFKD", character)
            if old != unicodedata.normalize("NFKD", character):
                assert len(old) == 1
                rows.append(f"    {point:#x}: {ord(old):#x},")
        else:
            assert _OLD.normalize("NFKD", character) == character
    return "# Decompositions that later versions corrected.\nCORRECTED = {\n" + "\n".join(rows) + "\n}\n"


def render():
    head = [
        '"""Character properties for ``unicodedata``.',
        "",
        f"Written by scripts/{Path(__file__).name} from Unicode {unicodedata.unidata_version} and 3.2.0.",
        "Unicode data; https://www.unicode.org/license.txt",
        '"""',
        "",
    ]
    categories = sorted({unicodedata.category(chr(point)) for point in _POINTS})
    parts = [
        _runs("BIDIRECTIONAL", unicodedata.bidirectional, [""]),
        _runs("WIDTH", unicodedata.east_asian_width, ["N"]),
        _ranges("MIRRORED", lambda character: unicodedata.mirrored(character) == 1),
        _numbers(),
        _runs("GRAPHEME", unicodedata.grapheme_cluster_break, ["Other"]),
        _runs("CONJUNCT", unicodedata.indic_conjunct_break, ["None"]),
        _ranges("PICTOGRAPHIC", unicodedata.extended_pictographic),
        _blocks(),
        _other_names(),
        "# Unicode 3.2.0; its characters without a category are not assigned.\n"
        + _runs("CATEGORY_3_2", _OLD.category, categories),
        _runs("BIDIRECTIONAL_3_2", _OLD.bidirectional, [""]),
        _runs("WIDTH_3_2", _OLD.east_asian_width, ["N"]),
        _ranges("MIRRORED_3_2", lambda character: _OLD.mirrored(character) == 1),
        _old_numbers(),
        _corrections(),
    ]
    return "\n".join(head + parts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    text = render()
    if not parser.parse_args().check:
        _TARGET.write_text(text, encoding="utf-8")
    elif not _TARGET.exists() or _TARGET.read_text(encoding="utf-8") != text:
        sys.exit(f"{_TARGET.name} is out of date; run scripts/{Path(__file__).name}")


if __name__ == "__main__":
    main()
