"""pcc-owned subset of :mod:`encodings.raw_unicode_escape`.

CPython's module subclasses codecs.Codec and builds a CodecInfo for the
codec registry.  pcc's codecs (pcc/stdlib/codecs.py) has no registry; it
implements the codec in its encode() and decode().  Programs import this
module mostly so that a frozen build keeps the codec (protobuf's
text_format does).  The Codec API is kept: encode and decode return the
output and the length consumed.  Without a registry there is no
getregentry().
"""

from __future__ import annotations

import codecs


class Codec:
    @staticmethod
    def encode(input, errors="strict"):
        return codecs.encode(input, "raw_unicode_escape", errors), len(input)

    @staticmethod
    def decode(input, errors="strict"):
        return codecs.decode(bytes(input), "raw_unicode_escape", errors), len(input)
