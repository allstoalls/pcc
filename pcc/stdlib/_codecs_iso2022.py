"""CPython's ``_codecs_iso2022``: seven bit text that escape sequences switch
between character sets."""
import _codecs_jp as _jp
from _cjk import HOLE, getter
from _codecs_cn import GB2312
from _codecs_kr import KSX1001
from _multibytecodec import TOO_FEW, Rules

_ESC = 27
_ASCII = 0x42
_LATIN = 0x41
_GREEK = 0x46
_KATAKANA = 0x49
_ROMAN = 0x4A
_GB2312 = 0xC1
_JISX0208 = 0xC2
_KSX1001 = 0xC3
_JISX0212 = 0xC4
_JISX0213_2000 = 0xCF
_JISX0213_2 = 0xD0
_JISX0213_2004 = 0xD1
_JISX0208_OLD = 0xC0

_SHIFTED = 1
_THROUGH = 2
_PLANE = 94 * 94
_GREEK_SAME = 0x288F3BC9
_GREEK_MOVED = 0xBFFFFD77


class _Designation:
    """A set, the register that selects it, and what is special about it."""

    def __init__(self, mark, register=0, edition=0, pairs_only=False):
        self.mark = mark
        self.register = register
        self.width = 2 if mark & 0x80 else 1
        self.edition = edition
        self.pairs_only = pairs_only

    def code(self, text, at, end, flush):
        """(code, characters): code -1 when the set does not have it."""
        mark = self.mark
        character = text[at]
        if mark == _JISX0208 or mark == _JISX0208_OLD:
            code = _jp.COMMON.codes().get(character, -1)
            return (code if code < _PLANE else -1), 1
        if mark == _JISX0212:
            code = _jp.COMMON.codes().get(character, -1)
            return (code - _PLANE if code >= _PLANE else -1), 1
        if self.edition:
            code, width = _jp.jisx0213_code(text, at, end, flush, self.edition)
            if width == TOO_FEW:
                return -1, TOO_FEW
            if self.pairs_only:
                return (code if width == 2 else -1), width
            if code == -1 and character != "\uff3c":
                code = _jp.COMMON.codes().get(character, -1)
                if code >= _PLANE:
                    code = -1
            if mark == _JISX0213_2:
                return (code - _PLANE if code >= _PLANE else -1), width
            return (code if 0 <= code < _PLANE else -1), width
        if mark == _GB2312:
            return GB2312.codes().get(character, -1), 1
        if mark == _KSX1001:
            return KSX1001.codes().get(character, -1), 1
        if mark == _ROMAN:
            return (0x5C if character == "\xa5" else 0x7E if character == "\u203e" else -1), 1
        if mark == _KATAKANA and "\uff61" <= character <= "\uff9f":
            return ord(character) - 0xFF40, 1
        return -1, 1

    def text(self, data, at):
        mark = self.mark
        first = data[at]
        if mark == _ROMAN:
            if first > 0x7F:
                return HOLE
            return "\xa5" if first == 0x5C else "\u203e" if first == 0x7E else chr(first)
        if mark == _KATAKANA:
            return chr(0xFF40 + first) if 0x21 <= first <= 0x5F else HOLE
        if self.width == 1:
            return HOLE
        second = data[at + 1]
        if not (0x21 <= first <= 0x7E and 0x21 <= second <= 0x7E):
            return HOLE
        cell = (first - 0x21) * 94 + second - 0x21
        if mark == _JISX0208 or mark == _JISX0208_OLD:
            return _jp.JISX0208.cells()[cell]
        if mark == _JISX0212:
            return _jp.JISX0212.cells()[cell]
        if mark == _GB2312:
            return GB2312.cells()[cell]
        if mark == _KSX1001:
            return KSX1001.cells()[cell]
        if mark == _JISX0213_2:
            # CPython reads the moved character of the 2000 edition as 2004 has it.
            return _jp.jisx0213_text(first, second, 2, 2004)
        if cell == 31:
            return "\uff3c"
        return _jp.jisx0213_text(first, second, 1, self.edition) or HOLE


class _ISO2022(Rules):
    def __init__(self, name, designations, shifts=False, second=False, revision=True):
        self.name = name
        self._designations = designations
        self._shifts = shifts
        self._second = second
        self._revision = revision

    def start_encode(self, state):
        state[4] = 0
        state[0] = _ASCII
        state[1] = _ASCII

    def finish_encode(self, state, out):
        if state[4] & _SHIFTED:
            out.append(15)
        if state[0] != _ASCII:
            out += b"\x1b(B"
        self.start_encode(state)

    def start_decode(self, state):
        self.start_encode(state)
        state[2] = _ASCII

    def encode_step(self, state, text, at, end, out, flush):
        while at < end:
            character = text[at]
            if character < "\x80":
                if state[0] != _ASCII:
                    out += b"\x1b(B"
                    state[0] = _ASCII
                if state[4] & _SHIFTED:
                    out.append(15)
                    state[4] &= ~_SHIFTED & 255
                out.append(ord(character))
                at += 1
                continue
            code = -1
            width = 1
            for designation in self._designations:
                code, width = designation.code(text, at, end, flush)
                if width == TOO_FEW:
                    return TOO_FEW, at
                if code >= 0:
                    break
            if code < 0:
                return 1, at
            mark = designation.mark
            if designation.register == 0:
                if state[4] & _SHIFTED:
                    out.append(15)
                    state[4] &= ~_SHIFTED & 255
                if state[0] != mark:
                    out.append(_ESC)
                    if designation.width == 1:
                        out.append(0x28)
                    else:
                        out.append(0x24)
                        if mark != _JISX0208:
                            out.append(0x28)
                    out.append(mark & 0x7F)
                    state[0] = mark
            else:
                if state[1] != mark:
                    out += b"\x1b)" if designation.width == 1 else b"\x1b$)"
                    out.append(mark & 0x7F)
                    state[1] = mark
                if not state[4] & _SHIFTED:
                    out.append(14)
                    state[4] |= _SHIFTED
            if designation.width == 1:
                out.append(code)
            else:
                row, column = divmod(code, 94)
                out.append(0x21 + row)
                out.append(0x21 + column)
            at += width
        return 0, at

    def _escape(self, state, data, at, end):
        """Follow a designation: (problem, position)."""
        size = 0
        step = 1
        while step < 16:
            if at + step >= end:
                return TOO_FEW, at
            byte = data[at + step]
            if 0x40 <= byte <= 0x5A:
                size = step + 1
                break
            if self._revision and at + step + 1 < end and byte == 0x26 and data[at + step + 1] == 0x40:
                step += 2
            step += 1
        if size == 0:
            return 1, at
        second = data[at + 1]
        register = 0
        if size == 3:
            mark = data[at + 2]
            if second == 0x24:
                mark |= 0x80
            elif second == 0x29:
                register = 1
            elif second == 0x2E and self._second:
                register = 2
            elif second != 0x28:
                return 3, at
        elif size == 4:
            if second != 0x24:
                return 4, at
            mark = data[at + 3] | 0x80
            if data[at + 2] == 0x29:
                register = 1
            elif data[at + 2] != 0x28:
                return 4, at
        elif size == 6 and self._revision and data[at + 3 : at + 6] == b"\x1b$B":
            mark = _JISX0208
        else:
            return size, at
        if mark == _ASCII:
            if register != 0:
                return size, at
        else:
            for designation in self._designations:
                if designation.mark == mark and designation.register == register:
                    break
            else:
                return size, at
        state[register] = mark
        return 0, at + size

    def _single_shift(self, state, byte, out):
        """The character of the third set after ESC N."""
        mark = state[2]
        if mark == _LATIN:
            if byte >= 0x80:
                return False
            out.append(chr(byte + 0x80))
            return True
        if mark == _ASCII:
            if byte & 0x80:
                return False
            out.append(chr(byte))
            return True
        byte ^= 0x80
        if byte < 0xA0 or (byte < 0xC0 and _GREEK_SAME >> (byte - 0xA0) & 1):
            out.append(chr(byte))
        elif 0xB4 <= byte <= 0xFE and (byte >= 0xD4 or _GREEK_MOVED >> (byte - 0xB4) & 1):
            out.append(chr(0x02D0 + byte))
        elif byte == 0xA1:
            out.append("\u2018")
        elif byte == 0xA2:
            out.append("\u2019")
        elif byte == 0xAF:
            out.append("\u2015")
        else:
            return False
        return True

    def decode_step(self, state, data, at, end, out):
        while at < end:
            byte = data[at]
            if state[4] & _THROUGH:
                out.append(chr(byte))
                at += 1
                if 0x40 <= byte <= 0x5A:
                    state[4] &= ~_THROUGH & 255
                continue
            if byte == _ESC:
                if end - at < 2:
                    return TOO_FEW, at
                second = data[at + 1]
                if second in b"()$.&":
                    problem, at = self._escape(state, data, at, end)
                    if problem != 0:
                        return problem, at
                elif self._second and second == 0x4E:
                    if end - at < 3:
                        return TOO_FEW, at
                    if not self._single_shift(state, data[at + 2], out):
                        return 3, at
                    at += 3
                else:
                    out.append("\x1b")
                    state[4] |= _THROUGH
                    at += 1
                continue
            if self._shifts and (byte == 14 or byte == 15):
                if byte == 14:
                    state[4] |= _SHIFTED
                else:
                    state[4] &= ~_SHIFTED & 255
                at += 1
                continue
            if byte == 10:
                state[4] &= ~_SHIFTED & 255
            elif byte >= 0x80:
                return 1, at
            mark = state[1] if state[4] & _SHIFTED else state[0]
            if byte < 0x20 or mark == _ASCII:
                out.append(chr(byte))
                at += 1
                continue
            for designation in self._designations:
                if designation.mark == mark:
                    break
            else:
                return 1, at
            if end - at < designation.width:
                return TOO_FEW, at
            text = designation.text(data, at)
            if text == HOLE:
                return designation.width, at
            out.append(text)
            at += designation.width
        return 0, at


_KANJI = _Designation(_JISX0208)
_MORE_KANJI = _Designation(_JISX0212)
_ROMAN_SET = _Designation(_ROMAN)
_OLD_KANJI = _Designation(_JISX0208_OLD)

getcodec = getter((
    _ISO2022("iso2022_kr", (_Designation(_KSX1001, 1),), shifts=True, revision=False),
    _ISO2022("iso2022_jp", (_KANJI, _ROMAN_SET, _OLD_KANJI)),
    _ISO2022("iso2022_jp_1", (_KANJI, _MORE_KANJI, _ROMAN_SET, _OLD_KANJI)),
    _ISO2022("iso2022_jp_2", (_KANJI, _MORE_KANJI, _Designation(_KSX1001), _Designation(_GB2312), _ROMAN_SET,
                              _OLD_KANJI, _Designation(_LATIN, 2), _Designation(_GREEK, 2)), second=True),
    _ISO2022("iso2022_jp_2004", (_Designation(_JISX0213_2004, 0, 2004, True), _KANJI,
                                 _Designation(_JISX0213_2004, 0, 2004), _Designation(_JISX0213_2, 0, 2004))),
    _ISO2022("iso2022_jp_3", (_Designation(_JISX0213_2000, 0, 2000, True), _KANJI,
                              _Designation(_JISX0213_2000, 0, 2000), _Designation(_JISX0213_2, 0, 2000))),
    _ISO2022("iso2022_jp_ext", (_KANJI, _MORE_KANJI, _ROMAN_SET, _Designation(_KATAKANA), _OLD_KANJI)),
))
