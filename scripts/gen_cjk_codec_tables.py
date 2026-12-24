#!/usr/bin/env python3
"""Write the CJK character set tables of pcc/stdlib from CPython's codecs.

``_cjk_cn``, ``_cjk_tw``, ``_cjk_hk``, ``_cjk_kr`` and ``_cjk_jp`` hold each
character set as runs ``(index, characters)`` over a rectangle of lead and
trail bytes, and for encoding only what the reversed table does not say.
Run it with the CPython version pcc targets; ``--check`` compares.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

_STDLIB = Path(__file__).resolve().parents[1] / "pcc" / "stdlib"
_HOLE = "�"
_WIDTH = 100


def _decoded(codec, data):
    try:
        return data.decode(codec)
    except UnicodeDecodeError:
        return None


def _encoded(codec, text):
    try:
        return text.encode(codec)
    except UnicodeEncodeError:
        return None


def _cells(codec, leads, trails, prefix=b""):
    return [_decoded(codec, prefix + bytes((lead, trail))) for lead in leads for trail in trails]


def _runs(cells, base=None):
    """The cells that differ from ``base`` as runs; a short gap stays inside."""
    runs = []
    for index, cell in enumerate(cells):
        if cell == (None if base is None else base[index]):
            continue
        text = _HOLE if cell is None else cell
        assert len(text) == 1 and (cell is None or cell != _HOLE), (index, cell)
        if runs and index - runs[-1][0] - len(runs[-1][1]) <= 3:
            start, before = runs[-1]
            gap = range(start + len(before), index)
            between = "".join(cells[k] or _HOLE for k in gap)
            runs[-1] = (start, before + between + text)
        else:
            runs.append((index, text))
    return runs


def _reverse(cells):
    codes = {}
    for index, cell in enumerate(cells):
        if cell is not None:
            codes.setdefault(cell, index)
    return codes


def _literal(text, indent):
    lines, line = [], ""
    for character in text:
        shown = repr(character)[1:-1] if character != "'" else "\\'"
        if character == '"':
            shown = '\\"'
        if len(line) + len(shown) > _WIDTH:
            lines.append(line)
            line = ""
        line += shown
    lines.append(line)
    return ("\n" + indent).join(f'"{one}"' for one in lines)


def _table(name, runs):
    rows = [f"{name} = ("]
    for index, text in runs:
        rows.append(f"    ({index}, {_literal(text, '     ')}),")
    return "\n".join(rows + [")", ""])


def _codes(name, codes):
    rows, line = [f"{name} = {{"], ""
    for character, code in sorted(codes.items()):
        item = f"{ascii(character)}: {code}, "
        if len(line) + len(item) > _WIDTH:
            rows.append("    " + line.rstrip())
            line = ""
        line += item
    if line:
        rows.append("    " + line.rstrip())
    return "\n".join(rows + ["}", ""])


def _every_character():
    for point in range(0x80, 0x30000):
        if not 0xD800 <= point < 0xE000:
            yield chr(point)


def _exceptions(codec, cells, index_of):
    """What encoding says that the first cell holding a character does not."""
    codes, out = _reverse(cells), {}
    for character in _every_character():
        data = _encoded(codec, character)
        want = None if data is None else index_of(data)
        if want is Ellipsis:
            continue
        if codes.get(character) != want:
            out[character] = -1 if want is None else want
    return out


_HIGH = range(0xA1, 0xFF)
_LOW = range(0x21, 0x7F)


def _pair_index(leads, trails):
    trails = list(trails)

    def index_of(data):
        if len(data) != 2 or data[0] not in leads or data[1] not in trails:
            return ...
        return (data[0] - leads[0]) * len(trails) + trails.index(data[1])

    return index_of


def _cn():
    leads, trails = range(0x81, 0xFF), range(0x40, 0xFF)
    gbk = _cells("gbk", leads, trails)
    gb2312 = _cells("gb2312", _HIGH, _HIGH)
    window = _cells("gbk", _HIGH, _HIGH)
    gb18030 = _cells("gb18030", leads, trails)
    ranges = []
    for linear in range(39420):
        rest, last = divmod(linear, 10)
        rest, third = divmod(rest, 126)
        first, second = divmod(rest, 10)
        text = _decoded("gb18030", bytes((first + 0x81, second + 0x30, third + 0x81, last + 0x30)))
        # The four byte form reaches surrogates through no code of its own.
        point = -1 if text is None else ord(text)
        if ranges and point - linear == ranges[-1][2]:
            ranges[-1][1] = linear
        else:
            ranges.append([linear, linear, point - linear])
    for character in _every_character():
        data = _encoded("gb18030", character)
        if ord(character) < 0x10000 and data is not None and len(data) == 4:
            assert _decoded("gb18030", data) == character
    rows = [f"    ({first}, {first + shift}, {last + shift})," for first, last, shift in ranges]
    index_of = _pair_index(leads, trails)
    return [
        "# Leads 81-FE, trails 40-FE.",
        _table("GBK", _runs(gbk)),
        "# What GB 18030 adds and changes in the same rectangle.",
        _table("GB18030", _runs(gb18030, gbk)),
        "# GB 2312 against the rectangle A1-FE, A1-FE of GBK.",
        _table("GB2312", _runs(gb2312, window)),
        "# Four byte codes: the linear code and the characters from first to last.",
        "GB18030_RANGES = (\n" + "\n".join(rows) + "\n)\n",
        _codes("GBK_ENCODE", _exceptions("gbk", gbk, index_of)),
        _codes("GB18030_ENCODE", _exceptions("gb18030", gb18030, index_of)),
        _codes("GB2312_ENCODE", _exceptions("gb2312", gb2312, _pair_index(_HIGH, _HIGH))),
    ]


_BIG5_TRAILS = [*range(0x40, 0x7F), *range(0xA1, 0xFF)]


def _tw():
    leads = range(0xA1, 0xFF)
    big5 = _cells("big5", leads, _BIG5_TRAILS)
    cp950 = _cells("cp950", range(0x81, 0xFF), _BIG5_TRAILS)
    window = [None] * (0x20 * len(_BIG5_TRAILS)) + big5
    return [
        "# Leads A1-FE, trails 40-7E and A1-FE.",
        _table("BIG5", _runs(big5)),
        "# Code page 950 against BIG5, with leads from 81.",
        _table("CP950", _runs(cp950, window)),
        _codes("BIG5_ENCODE", _exceptions("big5", big5, _pair_index(leads, _BIG5_TRAILS))),
        _codes("CP950_ENCODE", _exceptions("cp950", cp950, _pair_index(range(0x81, 0xFF), _BIG5_TRAILS))),
    ]


def _hk():
    leads = range(0x87, 0xFF)
    cells = _cells("big5hkscs", leads, _BIG5_TRAILS)
    pairs = {cell: index for index, cell in enumerate(cells) if cell is not None and len(cell) > 1}
    singles = [None if cell is not None and len(cell) > 1 else cell for cell in cells]
    return [
        "# Leads 87-FE, trails 40-7E and A1-FE.",
        _table("HKSCS", _runs(singles)),
        "# Two characters under one code.",
        _codes("HKSCS_PAIRS", pairs),
        _codes("HKSCS_ENCODE", _exceptions("big5hkscs", singles, _pair_index(leads, _BIG5_TRAILS))),
    ]


def _kr():
    leads, trails = range(0x81, 0xFF), range(0x41, 0xFF)
    cp949 = _cells("cp949", leads, trails)
    euc = _cells("euc_kr", _HIGH, _HIGH)
    window = _cells("cp949", _HIGH, _HIGH)
    # EUC-KR begins its eight byte syllables with the filler's code.
    filler = (0xA4 - 0xA1) * 94 + 0xD4 - 0xA1
    assert euc[:filler] + euc[filler + 1 :] == window[:filler] + window[filler + 1 :]
    return [
        "# Leads 81-FE, trails 41-FE.",
        _table("CP949", _runs(cp949)),
        _codes("CP949_ENCODE", _exceptions("cp949", cp949, _pair_index(leads, trails))),
    ]


def _jis_index(data, prefix):
    if len(data) != 2 + len(prefix) or data[: len(prefix)] != prefix or min(data[-2:]) < 0xA1:
        return ...
    return (data[-2] - 0xA1) * 94 + data[-1] - 0xA1


def _jp():
    sjis_leads = [*range(0x81, 0xA0), *range(0xE0, 0xFD)]
    sjis_trails = [*range(0x40, 0x7F), *range(0x80, 0xFD)]
    jisx0208 = _cells("euc_jp", _HIGH, _HIGH)
    jisx0212 = _cells("euc_jp", _HIGH, _HIGH, b"\x8f")
    common = {}
    for character in _every_character():
        data = _encoded("euc_jp", character)
        if data is None or len(data) == 1 or data[0] == 0x8E:
            continue
        common[character] = _jis_index(data[-2:], b"") + (94 * 94 if len(data) == 3 else 0)
    reverse = _reverse(jisx0208 + jisx0212)
    common_exceptions = {c: common.get(c, -1) for c in {*common, *reverse} if common.get(c) != reverse.get(c)}

    # The two planes of JIS X 0213 as the Shift JIS form holds them.
    cells = _cells("shift_jis_2004", sjis_leads, sjis_trails)
    planes = [cells[row * 94 : row * 94 + 94] for row in range(len(cells) // 94)]
    first = [cell for row in planes[:94] for cell in row]
    rows = {}
    for row in range(94, 120):
        number = row
        if number >= 0x67:
            number += 0x07
        elif number >= 0x63 or number == 0x5F:
            number -= 0x37
        else:
            number -= 0x3D
        rows[number - 0x21] = planes[row]
    second = [cell for row in range(94) for cell in rows.get(row, [None] * 94)]
    pairs = {cell: index for index, cell in enumerate(first) if cell is not None and len(cell) > 1}
    first = [None if cell is not None and len(cell) > 1 else cell for cell in first]
    cp932_leads, cp932 = range(0x81, 0xFD), []
    base = []
    for lead in cp932_leads:
        for trail in sjis_trails:
            code = bytes((lead, trail))
            cp932.append(_decoded("cp932", code))
            if 0xA0 <= lead < 0xE0:
                base.append(None)
            elif 0xF0 <= lead <= 0xF9:
                base.append(chr(0xE000 + 188 * (lead - 0xF0) + sjis_trails.index(trail)))
            else:
                number = (lead - 0x81 if lead < 0xE0 else lead - 0xC1) * 188 + sjis_trails.index(trail)
                base.append(jisx0208[number] if number < 94 * 94 else None)
    for index, lead in ((index, 0x81 + index // 188) for index in range(len(cp932))):
        if 0xA0 <= lead < 0xE0:
            cp932[index] = None
    changes = [None if cell == base[index] else cell for index, cell in enumerate(cp932)]
    assert not [1 for index, cell in enumerate(cp932) if cell is None and base[index] is not None]
    known = _reverse(changes)
    cp932_exceptions = {}
    jis_reverse = {c: code for c, code in common.items() if code < 94 * 94}
    for character in _every_character():
        data = _encoded("cp932", character)
        point = ord(character)
        if point <= 0x80 or 0xFF61 <= point <= 0xFF9F or 0xF8F0 <= point <= 0xF8F3 or 0xE000 <= point < 0xE758:
            continue
        want = None if data is None else (data[0] - 0x81) * 188 + sjis_trails.index(data[1])
        have = known.get(character)
        if have is None and character in jis_reverse:
            number = jis_reverse[character]
            lead, trail = divmod(number, 188)
            have = (lead if lead < 0x1F else lead + 0x40) * 188 + trail
        if have != want:
            cp932_exceptions[character] = -1 if want is None else want
    return [
        "# Rows and cells 1-94.",
        _table("JISX0208", _runs(jisx0208)),
        _table("JISX0212", _runs(jisx0212)),
        "# Encoding into the two sets, 94 * 94 above for JIS X 0212.",
        _codes("COMMON_ENCODE", common_exceptions),
        "# The first plane of JIS X 0213:2004 against JIS X 0208, and the second.",
        _table("JISX0213_1", _runs(first, jisx0208)),
        _table("JISX0213_2", _runs(second)),
        "# Two characters under one code of the first plane.",
        _codes("JISX0213_PAIRS", pairs),
        "# Code page 932 against JIS X 0208: leads 81-FC, trails 40-7E and 80-FC.",
        _table("CP932", _runs(changes)),
        _codes("CP932_ENCODE", cp932_exceptions),
    ]


_FILES = {"_cjk_cn": _cn, "_cjk_tw": _tw, "_cjk_hk": _hk, "_cjk_kr": _kr, "_cjk_jp": _jp}


def render(name):
    head = f'"""Character sets for the CJK codecs. Written by scripts/{Path(__file__).name}."""\n'
    return head + "\n".join(["", *_FILES[name]()]).rstrip() + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    options = parser.parse_args()
    stale = []
    for name in _FILES:
        target, text = _STDLIB / f"{name}.py", render(name)
        if options.check:
            if not target.exists() or target.read_text(encoding="utf-8") != text:
                stale.append(name)
        else:
            target.write_text(text, encoding="utf-8")
    if stale:
        sys.exit("out of date: " + ", ".join(stale) + f"; run scripts/{Path(__file__).name}")


if __name__ == "__main__":
    main()
