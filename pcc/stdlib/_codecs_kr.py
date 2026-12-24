"""CPython's ``_codecs_kr``: EUC-KR, code page 949 and Johab."""
import _cjk_kr as _tables
from _cjk import HOLE, Set, TwoBytes, Window, getter
from _multibytecodec import TOO_FEW, Rules

_LEADS = range(0x81, 0xFF)
_TRAILS = range(0x41, 0xFF)

CP949 = Set(126 * 190, (_tables.CP949,), _tables.CP949_ENCODE)
KSX1001 = Window(CP949, _LEADS, _TRAILS)

_FILLER = 0xD4
_CHO = bytes((0xA1, 0xA2, 0xA4, 0xA7, 0xA8, 0xA9, 0xB1, 0xB2, 0xB3, 0xB5, 0xB6, 0xB7, 0xB8, 0xB9, 0xBA, 0xBB, 0xBC,
              0xBD, 0xBE))
_JONG = bytes((_FILLER, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0xA6, 0xA7, 0xA9, 0xAA, 0xAB, 0xAC, 0xAD, 0xAE, 0xAF, 0xB0,
               0xB1, 0xB2, 0xB4, 0xB5, 0xB6, 0xB7, 0xB8, 0xBA, 0xBB, 0xBC, 0xBD, 0xBE))


class _EUCKR(Rules):
    """KS X 1001, with the syllables it lacks spelled in eight bytes."""

    name = "euc_kr"

    def encode_step(self, state, text, at, end, out, flush):
        codes = CP949.codes()
        while at < end:
            character = text[at]
            if character < "\x80":
                out.append(ord(character))
                at += 1
                continue
            code = codes.get(character, -1)
            if code < 0:
                return 1, at
            lead, trail = divmod(code, 190)
            lead += 0x81
            trail += 0x41
            if lead >= 0xA1 and trail >= 0xA1:
                out.append(lead)
                out.append(trail)
            else:
                syllable = ord(character) - 0xAC00
                out += bytes((0xA4, _FILLER, 0xA4, _CHO[syllable // 588], 0xA4, 0xBF + syllable // 28 % 21,
                              0xA4, _JONG[syllable % 28]))
            at += 1
        return 0, at

    def decode_step(self, state, data, at, end, out):
        found = KSX1001.cells()
        while at < end:
            lead = data[at]
            if lead < 0x80:
                out.append(chr(lead))
                at += 1
                continue
            if end - at < 2:
                return TOO_FEW, at
            trail = data[at + 1]
            if lead == 0xA4 and trail == _FILLER:
                if end - at < 8:
                    return TOO_FEW, at
                cho = _CHO.find(data[at + 3 : at + 4])
                jung = data[at + 5] - 0xBF
                jong = _JONG.find(data[at + 7 : at + 8])
                if data[at + 2] != 0xA4 or data[at + 4] != 0xA4 or data[at + 6] != 0xA4:
                    return 1, at
                if cho < 0 or jung < 0 or jung > 20 or jong < 0:
                    return 1, at
                out.append(chr(0xAC00 + cho * 588 + jung * 28 + jong))
                at += 8
                continue
            if lead < 0xA1 or lead == 0xFF or trail < 0xA1 or trail == 0xFF:
                return 1, at
            character = found[(lead - 0xA1) * 94 + trail - 0xA1]
            if character == HOLE:
                return 1, at
            out.append(character)
            at += 2
        return 0, at


# Five bits for each part of a syllable; 1, 2 and 1 say that there is none.
_JOHAB_CHO = bytes(range(2, 21))
_JOHAB_JUNG = bytes((3, 4, 5, 6, 7, 10, 11, 12, 13, 14, 15, 18, 19, 20, 21, 22, 23, 26, 27, 28, 29))
_JOHAB_JONG = bytes((1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28,
                     29))
_JAMO_CHO = bytes((0x31, 0x32, 0x34, 0x37, 0x38, 0x39, 0x41, 0x42, 0x43, 0x45, 0x46, 0x47, 0x48, 0x49, 0x4A, 0x4B, 0x4C,
                   0x4D, 0x4E))
_JAMO_JONG = bytes((0, 0x31, 0x32, 0x33, 0x34, 0x35, 0x36, 0x37, 0x39, 0x3A, 0x3B, 0x3C, 0x3D, 0x3E, 0x3F, 0x40, 0x41,
                    0x42, 0x44, 0x45, 0x46, 0x47, 0x48, 0x4A, 0x4B, 0x4C, 0x4D, 0x4E))


def _johab_jamo(low):
    """The code of a letter that stands alone."""
    if low >= 0x4F:
        return 0x8401 | _JOHAB_JUNG[low - 0x4F] << 5
    place = _JAMO_CHO.find(low)
    if place >= 0:
        return 0x8041 | _JOHAB_CHO[place] << 10
    return 0x8440 | _JOHAB_JONG[_JAMO_JONG.find(low)]


class _Johab(Rules):
    """Syllables by their parts, and KS X 1001 folded behind them."""

    name = "johab"

    def encode_step(self, state, text, at, end, out, flush):
        codes = KSX1001.codes()
        while at < end:
            character = text[at]
            point = ord(character)
            if point < 0x80:
                out.append(point)
                at += 1
                continue
            if 0xAC00 <= point <= 0xD7A3:
                syllable = point - 0xAC00
                code = (0x8000 | _JOHAB_CHO[syllable // 588] << 10 | _JOHAB_JUNG[syllable // 28 % 21] << 5
                        | _JOHAB_JONG[syllable % 28])
            elif 0x3131 <= point <= 0x3163:
                code = _johab_jamo(point - 0x3100)
            else:
                number = codes.get(character, -1)
                if number < 0:
                    return 1, at
                row, column = divmod(number, 94)
                if not (row <= 11 or 41 <= row <= 92):
                    return 1, at
                row += 0x1B2 if row <= 11 else 0x197
                if row & 1:
                    column += 94
                code = (row >> 1) << 8 | column + (0x31 if column < 0x4E else 0x43)
            out.append(code >> 8)
            out.append(code & 0xFF)
            at += 1
        return 0, at

    def decode_step(self, state, data, at, end, out):
        found = KSX1001.cells()
        while at < end:
            lead = data[at]
            if lead < 0x80:
                out.append(chr(lead))
                at += 1
                continue
            if end - at < 2:
                return TOO_FEW, at
            trail = data[at + 1]
            if lead < 0xD8:
                parts = lead << 8 | trail
                first = parts >> 10 & 31
                middle = parts >> 5 & 31
                last = parts & 31
                cho = _JOHAB_CHO.find(first)
                jung = _JOHAB_JUNG.find(middle)
                jong = _JOHAB_JONG.find(last)
                if (cho < 0 and first != 1) or (jung < 0 and middle != 2) or jong < 0:
                    return 1, at
                if cho < 0 and jung < 0:
                    point = 0x3000 if jong == 0 else 0x3100 | _JAMO_JONG[jong]
                elif cho < 0:
                    if jong:
                        return 1, at
                    point = 0x314F + jung
                elif jung < 0:
                    if jong:
                        return 1, at
                    point = 0x3100 | _JAMO_CHO[cho]
                else:
                    point = 0xAC00 + cho * 588 + jung * 28 + jong
                out.append(chr(point))
                at += 2
                continue
            if (lead == 0xDF or lead > 0xF9 or trail < 0x31 or 0x80 <= trail < 0x91 or trail & 0x7F == 0x7F
                    or (lead == 0xDA and 0xA1 <= trail <= 0xD3)):
                return 1, at
            row = 2 * (lead - 0xD9) if lead < 0xE0 else 2 * lead - 0x197
            column = trail - 0x31 if trail < 0x91 else trail - 0x43
            number = row * 94 + column
            if number < 0 or number >= 8836 or found[number] == HOLE:
                return 1, at
            out.append(found[number])
            at += 2
        return 0, at


getcodec = getter((_EUCKR(), TwoBytes("cp949", CP949, 0x81, _TRAILS), _Johab()))
