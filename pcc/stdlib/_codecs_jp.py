"""CPython's ``_codecs_jp``: Shift JIS, code page 932 and EUC-JP, with the
2000 and 2004 editions of JIS X 0213."""
import _cjk_jp as _tables
from _cjk import HOLE, Set, getter
from _multibytecodec import TOO_FEW, Rules

_PLANE = 94 * 94

JISX0208 = Set(_PLANE, (_tables.JISX0208,), {})
JISX0212 = Set(_PLANE, (_tables.JISX0212,), {})
JISX0213_1 = Set(_PLANE, (_tables.JISX0208, _tables.JISX0213_1), {})
JISX0213_2 = Set(_PLANE, (_tables.JISX0213_2,), {})


def _second(table):
    return tuple((start + _PLANE, text) for start, text in table)


# Codes from 94 * 94 on are the second set or plane.
COMMON = Set(2 * _PLANE, (_tables.JISX0208, _second(_tables.JISX0212)), _tables.COMMON_ENCODE)
JISX0213 = Set(2 * _PLANE, (_tables.JISX0208, _tables.JISX0213_1, _second(_tables.JISX0213_2)), {})

PAIRS = _tables.JISX0213_PAIRS
PAIR_STARTS = {text[0] for text in PAIRS}
PAIR_TEXTS = {code: text for text, code in PAIRS.items()}

# What the 2000 edition of JIS X 0213 does not have.
LATER_CHARACTERS = "\u9b1c\u4ff1\u525d\u541e\u5653\u59f8\u5c5b\u5e77\u7626\u7e6b\U00020b9f"
LATER_CODES = frozenset((0x2E21, 0x2F7E, 0x4F54, 0x4F7E, 0x7427, 0x7E7A, 0x7E7B, 0x7E7C, 0x7E7D, 0x7E7E))
MOVED = (0x7D - 0x21) * 94 + 0x3B - 0x21


def jisx0213_code(text, at, end, flush, edition):
    """The code of the character or pair at ``at``: (code, characters).

    The code is -1 for a character JIS X 0213 leaves to the older sets, -2
    for one with no code, and the length ``TOO_FEW`` asks for more text."""
    character = text[at]
    if edition == 2000:
        if character in LATER_CHARACTERS:
            return -2, 1
        if character == "\u9b1d":
            return _PLANE + MOVED, 1
    if character in PAIR_STARTS:
        if at + 1 < end:
            code = PAIRS.get(text[at : at + 2], -1)
            if code >= 0:
                return code, 2
        elif not flush:
            return -2, TOO_FEW
        return JISX0213.codes().get(character, -2), 1
    return JISX0213.codes().get(character, -1), 1


def _halfwidth(character):
    return "\uff61" <= character <= "\uff9f"


def _shift(out, code):
    lead, trail = divmod(code, 188)
    out.append(lead + (0x81 if lead < 0x1F else 0xC1))
    out.append(trail + (0x40 if trail < 0x3F else 0x41))


def _unshift(lead, trail):
    """The cell of a two byte code, or -1."""
    if trail < 0x40 or trail == 0x7F or trail > 0xFC:
        return -1
    return (lead - (0x81 if lead < 0xE0 else 0xC1)) * 188 + trail - (0x40 if trail < 0x80 else 0x41)


class _ShiftJIS(Rules):
    name = "shift_jis"

    def encode_step(self, state, text, at, end, out, flush):
        codes = COMMON.codes()
        while at < end:
            character = text[at]
            if character < "\x80":
                out.append(ord(character))
            elif character == "\xa5":
                out.append(0x5C)
            elif character == "\u203e":
                out.append(0x7E)
            elif _halfwidth(character):
                out.append(ord(character) - 0xFEC0)
            else:
                code = codes.get(character, -1)
                if code < 0 or code >= _PLANE:
                    return 1, at
                _shift(out, code)
            at += 1
        return 0, at

    def decode_step(self, state, data, at, end, out):
        found = JISX0208.cells()
        while at < end:
            lead = data[at]
            if lead < 0x80:
                out.append(chr(lead))
                at += 1
            elif 0xA1 <= lead <= 0xDF:
                out.append(chr(0xFEC0 + lead))
                at += 1
            elif 0x81 <= lead <= 0x9F or 0xE0 <= lead <= 0xEA:
                if end - at < 2:
                    return TOO_FEW, at
                code = _unshift(lead, data[at + 1])
                if code < 0 or found[code] == HOLE:
                    return 1, at
                out.append(found[code])
                at += 2
            else:
                return 1, at
        return 0, at


_CP932 = Set(124 * 188, (_tables.CP932,), _tables.CP932_ENCODE)


class _CodePage932(Rules):
    name = "cp932"

    def encode_step(self, state, text, at, end, out, flush):
        codes = _CP932.codes()
        common = COMMON.codes()
        while at < end:
            character = text[at]
            point = ord(character)
            if point <= 0x80:
                out.append(point)
            elif 0xFF61 <= point <= 0xFF9F:
                out.append(point - 0xFEC0)
            elif 0xF8F0 <= point <= 0xF8F3:
                out.append(0xA0 if point == 0xF8F0 else point - 0xF8F1 + 0xFD)
            else:
                code = codes.get(character, -1)
                if code >= 0:
                    lead, trail = divmod(code, 188)
                    out.append(0x81 + lead)
                    out.append(trail + (0x40 if trail < 0x3F else 0x41))
                else:
                    code = common.get(character, -1)
                    if 0 <= code < _PLANE:
                        _shift(out, code)
                    elif 0xE000 <= point < 0xE758:
                        lead, trail = divmod(point - 0xE000, 188)
                        out.append(0xF0 + lead)
                        out.append(trail + (0x40 if trail < 0x3F else 0x41))
                    else:
                        return 1, at
            at += 1
        return 0, at

    def decode_step(self, state, data, at, end, out):
        found = _CP932.cells()
        common = JISX0208.cells()
        while at < end:
            lead = data[at]
            if lead <= 0x80:
                out.append(chr(lead))
                at += 1
                continue
            if 0xA0 <= lead <= 0xDF:
                out.append("\uf8f0" if lead == 0xA0 else chr(0xFEC0 + lead))
                at += 1
                continue
            if lead >= 0xFD:
                out.append(chr(0xF8F1 - 0xFD + lead))
                at += 1
                continue
            if end - at < 2:
                return TOO_FEW, at
            trail = data[at + 1]
            if trail < 0x40 or trail == 0x7F or trail > 0xFC:
                return 1, at
            column = trail - (0x40 if trail < 0x80 else 0x41)
            character = found[(lead - 0x81) * 188 + column]
            if character == HOLE:
                if lead <= 0x9F or 0xE0 <= lead <= 0xEA:
                    character = common[_unshift(lead, trail)]
                elif 0xF0 <= lead <= 0xF9:
                    character = chr(0xE000 + 188 * (lead - 0xF0) + column)
                if character == HOLE:
                    return 1, at
            out.append(character)
            at += 2
        return 0, at


class _EUCJP(Rules):
    name = "euc_jp"

    def encode_step(self, state, text, at, end, out, flush):
        codes = COMMON.codes()
        while at < end:
            character = text[at]
            if character < "\x80":
                out.append(ord(character))
            elif character == "\xa5":
                out.append(0x5C)
            elif character == "\u203e":
                out.append(0x7E)
            elif _halfwidth(character):
                out.append(0x8E)
                out.append(ord(character) - 0xFEC0)
            else:
                code = codes.get(character, -1)
                if code < 0:
                    return 1, at
                if code >= _PLANE:
                    out.append(0x8F)
                    code -= _PLANE
                row, column = divmod(code, 94)
                out.append(0xA1 + row)
                out.append(0xA1 + column)
            at += 1
        return 0, at

    def decode_step(self, state, data, at, end, out):
        while at < end:
            lead = data[at]
            if lead < 0x80:
                out.append(chr(lead))
                at += 1
                continue
            size = 3 if lead == 0x8F else 2
            if end - at < size:
                return TOO_FEW, at
            trail = data[at + 1]
            if lead == 0x8E:
                if trail < 0xA1 or trail > 0xDF:
                    return 1, at
                out.append(chr(0xFEC0 + trail))
            else:
                character = _euc_cell(JISX0212 if size == 3 else JISX0208, data, at + size - 2)
                if character == HOLE:
                    return 1, at
                out.append(character)
            at += size
        return 0, at


def _euc_cell(characters, data, at):
    row = data[at] - 0xA1
    column = data[at + 1] - 0xA1
    if row < 0 or row > 93 or column < 0 or column > 93:
        return HOLE
    return characters.cells()[row * 94 + column]


class _ShiftJISX0213(Rules):
    def __init__(self, name, edition):
        self.name = name
        self._edition = edition

    def encode_step(self, state, text, at, end, out, flush):
        common = COMMON.codes()
        while at < end:
            character = text[at]
            if character < "\x80" and character != "\\" and character != "~":
                out.append(ord(character))
                at += 1
                continue
            if character == "\xa5" or character == "\u203e":
                out.append(0x5C if character == "\xa5" else 0x7E)
                at += 1
                continue
            if _halfwidth(character):
                out.append(ord(character) - 0xFEC0)
                at += 1
                continue
            code, width = jisx0213_code(text, at, end, flush, self._edition)
            if width == TOO_FEW:
                return TOO_FEW, at
            if code == -1:
                code = common.get(character, -1)
                if character == "\uff3c" or code >= _PLANE:
                    code = -1
            if code < 0:
                return 1, at
            if code >= _PLANE:
                row, column = divmod(code - _PLANE, 94)
                row += 0x21
                if row >= 0x6E:
                    row -= 0x07
                elif row >= 0x2C or row == 0x28:
                    row += 0x37
                else:
                    row += 0x3D
                code = row * 94 + column
            _shift(out, code)
            at += width
        return 0, at

    def decode_step(self, state, data, at, end, out):
        while at < end:
            lead = data[at]
            if lead < 0x80:
                out.append("\xa5" if lead == 0x5C else "\u203e" if lead == 0x7E else chr(lead))
                at += 1
                continue
            if 0xA1 <= lead <= 0xDF:
                out.append(chr(0xFEC0 + lead))
                at += 1
                continue
            if lead == 0x80 or lead == 0xA0 or lead > 0xFC:
                return 1, at
            if end - at < 2:
                return TOO_FEW, at
            code = _unshift(lead, data[at + 1])
            if code < 0:
                return 1, at
            row, column = divmod(code, 94)
            if row < 94:
                answer = jisx0213_text(row + 0x21, column + 0x21, 1, self._edition)
            else:
                if row >= 0x67:
                    row += 0x07
                elif row >= 0x63 or row == 0x5F:
                    row -= 0x37
                else:
                    row -= 0x3D
                answer = jisx0213_text(row, column + 0x21, 2, self._edition)
            if answer == HOLE:
                return 1, at
            if answer == "":
                return 2, at
            out.append(answer)
            at += 2
        return 0, at


def jisx0213_text(row, column, plane, edition):
    """What a cell holds, or "" when the 2000 edition does not have it."""
    code = (row - 0x21) * 94 + column - 0x21
    if plane == 2:
        if edition == 2000 and code == MOVED:
            return "\u9b1d"
        return JISX0213_2.cells()[code]
    if edition == 2000 and row << 8 | column in LATER_CODES:
        return ""
    text = JISX0213_1.cells()[code]
    if text == HOLE:
        text = PAIR_TEXTS.get(code, HOLE)
    return text


class _EUCJISX0213(Rules):
    def __init__(self, name, edition):
        self.name = name
        self._edition = edition

    def encode_step(self, state, text, at, end, out, flush):
        common = COMMON.codes()
        while at < end:
            character = text[at]
            if character < "\x80":
                out.append(ord(character))
                at += 1
                continue
            code, width = jisx0213_code(text, at, end, flush, self._edition)
            if width == TOO_FEW:
                return TOO_FEW, at
            if code == -1:
                code = common.get(character, -1)
                if code < 0 and _halfwidth(character):
                    out.append(0x8E)
                    out.append(ord(character) - 0xFEC0)
                    at += 1
                    continue
                if character == "\uff3c":
                    code = 31
                elif character == "\uff5e":
                    code = 111
            if code < 0:
                return 1, at
            if code >= _PLANE:
                out.append(0x8F)
                code -= _PLANE
            row, column = divmod(code, 94)
            out.append(0xA1 + row)
            out.append(0xA1 + column)
            at += width
        return 0, at

    def decode_step(self, state, data, at, end, out):
        while at < end:
            lead = data[at]
            if lead < 0x80:
                out.append(chr(lead))
                at += 1
                continue
            size = 3 if lead == 0x8F else 2
            if end - at < size:
                return TOO_FEW, at
            trail = data[at + 1]
            if lead == 0x8E:
                if trail < 0xA1 or trail > 0xDF:
                    return 1, at
                out.append(chr(0xFEC0 + trail))
                at += 2
                continue
            row = data[at + size - 2] ^ 0x80
            column = data[at + size - 1] ^ 0x80
            if not (0x21 <= row <= 0x7E and 0x21 <= column <= 0x7E):
                return 1, at
            if size == 3:
                answer = jisx0213_text(row, column, 2, self._edition)
                if answer == HOLE:
                    answer = JISX0212.cells()[(row - 0x21) * 94 + column - 0x21]
            elif row == 0x21 and column == 0x40:
                answer = "\uff3c"
            elif row == 0x22 and column == 0x32:
                answer = "\uff5e"
            else:
                answer = jisx0213_text(row, column, 1, self._edition)
            if answer == HOLE:
                return 1, at
            if answer == "":
                return 2, at
            out.append(answer)
            at += size
        return 0, at


getcodec = getter((
    _ShiftJIS(),
    _CodePage932(),
    _EUCJP(),
    _ShiftJISX0213("shift_jis_2004", 2004),
    _EUCJISX0213("euc_jis_2004", 2004),
    _EUCJISX0213("euc_jisx0213", 2000),
    _ShiftJISX0213("shift_jisx0213", 2000),
))
