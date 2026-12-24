"""CPython's ``_codecs_cn``: GB 2312, GBK, GB 18030 and HZ."""
import _cjk_cn as _tables
from _cjk import HOLE, Set, TwoBytes, Window, getter
from _multibytecodec import TOO_FEW, Rules

_LEADS = range(0x81, 0xFF)
_TRAILS = range(0x40, 0xFF)
_SIZE = 126 * 191

GBK = Set(_SIZE, (_tables.GBK,), _tables.GBK_ENCODE)
GB18030 = Set(_SIZE, (_tables.GBK, _tables.GB18030), _tables.GB18030_ENCODE)
GB2312 = Window(GBK, _LEADS, _TRAILS, _tables.GB2312)


class _GB18030(Rules):
    """GBK's shape, and the rest of Unicode in four bytes."""

    name = "gb18030"

    def encode_step(self, state, text, at, end, out, flush):
        codes = GB18030.codes()
        while at < end:
            character = text[at]
            point = ord(character)
            if point < 0x80:
                out.append(point)
                at += 1
                continue
            code = codes.get(character, -1)
            if code >= 0:
                lead, trail = divmod(code, 191)
                out.append(0x81 + lead)
                out.append(0x40 + trail)
                at += 1
                continue
            if point >= 0x10000:
                linear = point - 0x10000 + 15 * 12600
            else:
                linear = -1
                for start, first, last in _tables.GB18030_RANGES:
                    if first <= point <= last:
                        linear = start + point - first
                        break
                if linear < 0:
                    return 1, at
            linear, fourth = divmod(linear, 10)
            linear, third = divmod(linear, 126)
            first, second = divmod(linear, 10)
            out.append(0x81 + first)
            out.append(0x30 + second)
            out.append(0x81 + third)
            out.append(0x30 + fourth)
            at += 1
        return 0, at

    def decode_step(self, state, data, at, end, out):
        found = GB18030.cells()
        while at < end:
            lead = data[at]
            if lead < 0x80:
                out.append(chr(lead))
                at += 1
                continue
            if end - at < 2:
                return TOO_FEW, at
            trail = data[at + 1]
            if 0x30 <= trail <= 0x39:
                if end - at < 4:
                    return TOO_FEW, at
                third = data[at + 2]
                fourth = data[at + 3]
                if not (0x81 <= lead <= 0xFE and 0x81 <= third <= 0xFE and 0x30 <= fourth <= 0x39):
                    return 1, at
                linear = ((lead - 0x81) * 10 + trail - 0x30) * 1260 + (third - 0x81) * 10 + fourth - 0x30
                point = -1
                if lead - 0x81 < 4:
                    if linear < 39420:
                        for start, first, last in _tables.GB18030_RANGES:
                            if start <= linear <= start + last - first:
                                point = first + linear - start
                                break
                elif lead - 0x81 >= 15:
                    point = linear - 15 * 12600 + 0x10000
                    if point > 0x10FFFF:
                        point = -1
                if point < 0:
                    return 1, at
                out.append(chr(point))
                at += 4
                continue
            code = (lead - 0x81) * 191 + trail - 0x40
            if lead == 0x80 or lead == 0xFF or trail < 0x40 or trail == 0xFF or found[code] == HOLE:
                return 1, at
            out.append(found[code])
            at += 2
        return 0, at


class _HZ(Rules):
    """GB 2312 in seven bits between ``~{`` and ``~}``."""

    name = "hz"

    def start_encode(self, state):
        state[0] = 0

    def finish_encode(self, state, out):
        if state[0]:
            out += b"~}"
            state[0] = 0

    def start_decode(self, state):
        state[0] = 0

    def encode_step(self, state, text, at, end, out, flush):
        codes = GB2312.codes()
        while at < end:
            character = text[at]
            if character < "\x80":
                if state[0]:
                    out += b"~}"
                    state[0] = 0
                if character == "~":
                    out.append(126)
                out.append(ord(character))
                at += 1
                continue
            code = codes.get(character, -1)
            if code < 0:
                return 1, at
            if not state[0]:
                out += b"~{"
                state[0] = 1
            lead, trail = divmod(code, 94)
            out.append(0x21 + lead)
            out.append(0x21 + trail)
            at += 1
        return 0, at

    def decode_step(self, state, data, at, end, out):
        found = GB2312.cells()
        while at < end:
            lead = data[at]
            if lead == 126:
                if end - at < 2:
                    return TOO_FEW, at
                trail = data[at + 1]
                if trail == 126 and not state[0]:
                    out.append("~")
                elif trail == 0x7B and not state[0]:
                    state[0] = 1
                elif trail == 10 and not state[0]:
                    pass
                elif trail == 0x7D and state[0] == 1:
                    state[0] = 0
                else:
                    return 1, at
                at += 2
                continue
            if lead & 0x80:
                return 1, at
            if not state[0]:
                out.append(chr(lead))
                at += 1
                continue
            if end - at < 2:
                return TOO_FEW, at
            trail = data[at + 1]
            if lead < 0x21 or lead == 0x7F or trail < 0x21 or trail > 0x7E:
                return 1, at
            character = found[(lead - 0x21) * 94 + trail - 0x21]
            if character == HOLE:
                return 1, at
            out.append(character)
            at += 2
        return 0, at


getcodec = getter((
    TwoBytes("gb2312", GB2312, 0xA1, range(0xA1, 0xFF)),
    TwoBytes("gbk", GBK, 0x81, _TRAILS),
    _GB18030(),
    _HZ(),
))
