"""CPython's ``_codecs_hk``: Big5 with the Hong Kong supplement."""
import _cjk_hk as _tables
from _cjk import HOLE, Set, TwoBytes, getter
from _multibytecodec import TOO_FEW

_TRAILS = [*range(0x40, 0x7F), *range(0xA1, 0xFF)]
_HKSCS = Set(120 * 157, (_tables.HKSCS,), _tables.HKSCS_ENCODE)


class _BIG5HKSCS(TwoBytes):
    def __init__(self):
        TwoBytes.__init__(self, "big5hkscs", _HKSCS, 0x87, _TRAILS)
        self._texts = {code: text for text, code in _tables.HKSCS_PAIRS.items()}

    def encode_step(self, state, text, at, end, out, flush):
        codes = _HKSCS.codes()
        while at < end:
            character = text[at]
            if character < "\x80":
                out.append(ord(character))
                at += 1
                continue
            width = 1
            code = codes.get(character, -1)
            if character == "\xca" or character == "\xea":
                if at + 1 < end:
                    pair = _tables.HKSCS_PAIRS.get(text[at : at + 2], -1)
                    if pair >= 0:
                        code = pair
                        width = 2
                elif not flush:
                    return TOO_FEW, at
            if code < 0:
                return 1, at
            lead, trail = divmod(code, 157)
            out.append(0x87 + lead)
            out.append(_TRAILS[trail])
            at += width
        return 0, at

    def decode_step(self, state, data, at, end, out):
        found = _HKSCS.cells()
        while at < end:
            lead = data[at]
            if lead < 0x80:
                out.append(chr(lead))
                at += 1
                continue
            if end - at < 2:
                return TOO_FEW, at
            trail = self._places[data[at + 1]]
            if lead < 0x87 or lead == 0xFF or trail < 0:
                return 1, at
            code = (lead - 0x87) * 157 + trail
            text = found[code]
            if text == HOLE:
                text = self._texts.get(code)
                if text is None:
                    return 1, at
            out.append(text)
            at += 2
        return 0, at


getcodec = getter((_BIG5HKSCS(),))
