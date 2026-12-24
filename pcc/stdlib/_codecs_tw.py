"""CPython's ``_codecs_tw``: Big5 and code page 950."""
import _cjk_tw as _tables
from _cjk import Set, TwoBytes, getter

_TRAILS = [*range(0x40, 0x7F), *range(0xA1, 0xFF)]


def _shifted(table, rows):
    return tuple((start + rows * 157, text) for start, text in table)


getcodec = getter((
    TwoBytes("big5", Set(94 * 157, (_tables.BIG5,), _tables.BIG5_ENCODE), 0xA1, _TRAILS),
    TwoBytes("cp950", Set(126 * 157, (_shifted(_tables.BIG5, 32), _tables.CP950), _tables.CP950_ENCODE), 0x81, _TRAILS),
))
