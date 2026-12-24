"""pcc.stdlib._codec_fallback - text codecs without their ``encodings`` module.

CPython finds a codec by importing ``encodings.<name>`` at run time. A pcc
program holds only the modules linked into it, so ``_codecs.lookup`` asks this
module after every registered search function: the UTF family, ASCII, Latin-1,
the escapes and every single-byte codec come from ``_codecs`` and the tables
of ``_codec_tables``, the CJK codecs from ``_codecs_*``, and any other codec
from its ``encodings`` module when the program contains it.
"""
from __future__ import annotations

import codecs

from pcc.extern import c_obj, extern

from _codec_tables import ALIASES, PACKAGE_CODECS, SINGLE_BYTE

_linked_module = extern("pcc_linked_module", (c_obj,), c_obj)

_aliases: dict = {}


def canonical_name(name):
    """The ``encodings`` module that a normalized codec name stands for."""
    if not _aliases:
        for item in ALIASES.split():
            alias, _, target = item.partition("=")
            _aliases[alias] = target
    found = _aliases.get(name)
    if found is None:
        found = _aliases.get(name.replace(".", "_"))
    return name if found is None else found


class _Maker:
    """Stands for the class a CodecInfo field names: calling it makes one."""

    def __init__(self, kind, codec):
        self.kind = kind
        self.codec = codec

    def __call__(self, *args, **kwds):
        made = self.kind(*args, **kwds)
        made.codec = self.codec
        return made


class _Codec:
    """The two functions of a codec: ``encode(input, errors)`` and
    ``decode(input, errors, final)``, each giving a result and a length."""

    def __init__(self, name, encode, decode, whole=True):
        self.name = name
        self.encode = encode
        self.partial = decode
        self.whole = whole

    def decode(self, input, errors="strict"):
        return self.partial(input, errors, True)


class IncrementalEncoder(codecs.IncrementalEncoder):
    def encode(self, input, final=False):
        return self.codec.encode(input, self.errors)[0]


class IncrementalDecoder(codecs.BufferedIncrementalDecoder):
    def _buffer_decode(self, input, errors, final):
        return self.codec.partial(input, errors, final)


class StreamWriter(codecs.StreamWriter):
    def encode(self, input, errors="strict"):
        return self.codec.encode(input, errors)


class StreamReader(codecs.StreamReader):
    def decode(self, input, errors="strict"):
        return self.codec.partial(input, errors, False)


def _info(name, encode, decode):
    codec = _Codec(name, encode, decode)
    return codecs.CodecInfo(
        name=name, encode=codec.encode, decode=codec.decode,
        incrementalencoder=_Maker(IncrementalEncoder, codec),
        incrementaldecoder=_Maker(IncrementalDecoder, codec),
        streamreader=_Maker(StreamReader, codec),
        streamwriter=_Maker(StreamWriter, codec),
    )


class _Table:
    """One single-byte codec: a character for each byte, U+FFFE for none."""

    def __init__(self, table):
        self.table = table
        self.map = codecs.charmap_build(table)

    def encode(self, input, errors="strict"):
        return codecs.charmap_encode(input, errors, self.map)

    def decode(self, input, errors="strict", final=True):
        return codecs.charmap_decode(input, errors, self.table)


class _MarkedEncoder(codecs.IncrementalEncoder):
    """UTF-8-SIG, UTF-16 and UTF-32: a signature before the first text."""

    started = 0

    def encode(self, input, final=False):
        family = self.codec
        if self.started:
            return family.later(input, self.errors)[0]
        if family.name == "utf-8-sig":
            self.started = 1
        result = family.encode(input, self.errors)[0]
        self.started = 1
        return result

    def reset(self):
        codecs.IncrementalEncoder.reset(self)
        self.started = 0

    def getstate(self):
        if self.codec.name == "utf-8-sig":
            return 1 - self.started
        return 0 if self.started else 2

    def setstate(self, state):
        self.started = 0 if state else 1


class _MarkedDecoder(codecs.BufferedIncrementalDecoder):
    """UTF-16 and UTF-32, whose byte order the signature gives."""

    decoder = None

    def _buffer_decode(self, input, errors, final):
        if self.decoder is not None:
            return self.decoder(input, self.errors, final)
        family = self.codec
        output, consumed, order = family.open(input, errors, 0, final)
        if order == -1:
            self.decoder = family.little
        elif order == 1:
            self.decoder = family.big
        elif consumed >= family.width:
            raise UnicodeDecodeError(family.name, input, 0, family.width, "Stream does not start with BOM")
        return output, consumed

    def reset(self):
        codecs.BufferedIncrementalDecoder.reset(self)
        self.decoder = None

    def getstate(self):
        state = codecs.BufferedIncrementalDecoder.getstate(self)[0]
        if self.decoder is None:
            return state, 2
        return state, int(self.decoder is self.codec.big)

    def setstate(self, state):
        codecs.BufferedIncrementalDecoder.setstate(self, state)
        if state[1] == 0:
            self.decoder = self.codec.little
        elif state[1] == 1:
            self.decoder = self.codec.big
        else:
            self.decoder = None


class _SignatureDecoder(codecs.BufferedIncrementalDecoder):
    """UTF-8 whose first three bytes may be the signature."""

    first = 1

    def _buffer_decode(self, input, errors, final):
        if self.first:
            if len(input) < 3:
                if codecs.BOM_UTF8.startswith(input):
                    return "", 0
                self.first = 0
            else:
                self.first = 0
                if input[:3] == codecs.BOM_UTF8:
                    output, consumed = codecs.utf_8_decode(input[3:], errors, final)
                    return output, consumed + 3
        return codecs.utf_8_decode(input, errors, final)

    def reset(self):
        codecs.BufferedIncrementalDecoder.reset(self)
        self.first = 1

    def getstate(self):
        return codecs.BufferedIncrementalDecoder.getstate(self)[0], self.first

    def setstate(self, state):
        codecs.BufferedIncrementalDecoder.setstate(self, state)
        self.first = state[1]


class _MarkedWriter(codecs.StreamWriter):
    started = False

    def reset(self):
        codecs.StreamWriter.reset(self)
        self.started = False

    def encode(self, input, errors="strict"):
        if self.started:
            return self.codec.later(input, errors)
        if self.codec.name == "utf-8-sig":
            self.started = True
        result = self.codec.encode(input, errors)
        self.started = True
        return result


class _MarkedReader(codecs.StreamReader):
    decoder = None

    def reset(self):
        codecs.StreamReader.reset(self)
        self.decoder = None

    def decode(self, input, errors="strict"):
        family = self.codec
        if self.decoder is not None:
            return self.decoder(input, errors)
        if family.name == "utf-8-sig":
            if len(input) < 3 and codecs.BOM_UTF8.startswith(input):
                return "", 0
            self.decoder = codecs.utf_8_decode
            if len(input) >= 3 and input[:3] == codecs.BOM_UTF8:
                output, consumed = codecs.utf_8_decode(input[3:], errors)
                return output, consumed + 3
            return codecs.utf_8_decode(input, errors)
        output, consumed, order = family.open(input, errors, 0, False)
        if order == -1:
            self.decoder = family.little
        elif order == 1:
            self.decoder = family.big
        elif consumed >= family.width:
            raise UnicodeDecodeError(family.name, input, 0, family.width, "Stream does not start with BOM")
        return output, consumed


class _Marked:
    """A codec whose first output differs from the rest."""

    def __init__(self, name, encode, decode, later, open=None, little=None, big=None, width=0):
        self.name = name
        self.encode = encode
        self.whole = decode
        self.later = later
        self.open = open
        self.little = little
        self.big = big
        self.width = width

    def decode(self, input, errors="strict"):
        return self.whole(input, errors, True)


def _signature_encode(input, errors="strict"):
    return codecs.BOM_UTF8 + codecs.utf_8_encode(input, errors)[0], len(input)


def _signature_decode(input, errors="strict", final=True):
    prefix = 0
    if input[:3] == codecs.BOM_UTF8:
        input = input[3:]
        prefix = 3
    output, consumed = codecs.utf_8_decode(input, errors, True)
    return output, consumed + prefix


def _marked_info(codec, decoder):
    return codecs.CodecInfo(
        name=codec.name, encode=codec.encode, decode=codec.decode,
        incrementalencoder=_Maker(_MarkedEncoder, codec),
        incrementaldecoder=_Maker(decoder, codec),
        streamreader=_Maker(_MarkedReader, codec),
        streamwriter=_Maker(_MarkedWriter, codec),
    )


def _ascii_decode(input, errors="strict", final=True):
    return codecs.ascii_decode(input, errors)


def _latin_1_decode(input, errors="strict", final=True):
    return codecs.latin_1_decode(input, errors)


def _charmap_decode(input, errors="strict", final=True):
    return codecs.charmap_decode(input, errors)


def _charmap_encode(input, errors="strict"):
    return codecs.charmap_encode(input, errors)


def _undefined(input, errors="strict", final=True):
    raise UnicodeError("undefined encoding")


def _unicode_info(module):
    if module == "utf_8":
        return _info("utf-8", codecs.utf_8_encode, codecs.utf_8_decode)
    if module == "ascii":
        return _info("ascii", codecs.ascii_encode, _ascii_decode)
    if module == "latin_1":
        return _info("iso8859-1", codecs.latin_1_encode, _latin_1_decode)
    if module == "utf_16_le":
        return _info("utf-16-le", codecs.utf_16_le_encode, codecs.utf_16_le_decode)
    if module == "utf_16_be":
        return _info("utf-16-be", codecs.utf_16_be_encode, codecs.utf_16_be_decode)
    if module == "utf_32_le":
        return _info("utf-32-le", codecs.utf_32_le_encode, codecs.utf_32_le_decode)
    if module == "utf_32_be":
        return _info("utf-32-be", codecs.utf_32_be_encode, codecs.utf_32_be_decode)
    if module == "utf_7":
        return _info("utf-7", codecs.utf_7_encode, codecs.utf_7_decode)
    if module == "unicode_escape":
        return _info("unicode-escape", codecs.unicode_escape_encode, codecs.unicode_escape_decode)
    if module == "raw_unicode_escape":
        return _info("raw-unicode-escape", codecs.raw_unicode_escape_encode, codecs.raw_unicode_escape_decode)
    if module == "charmap":
        return _info("charmap", _charmap_encode, _charmap_decode)
    if module == "undefined":
        return _info("undefined", _undefined, _undefined)
    if module == "utf_8_sig":
        return _marked_info(_Marked("utf-8-sig", _signature_encode, _signature_decode, codecs.utf_8_encode),
                            _SignatureDecoder)
    if module == "utf_16":
        return _marked_info(_Marked("utf-16", codecs.utf_16_encode, codecs.utf_16_decode, codecs.utf_16_le_encode,
                                    codecs.utf_16_ex_decode, codecs.utf_16_le_decode, codecs.utf_16_be_decode, 2),
                            _MarkedDecoder)
    if module == "utf_32":
        return _marked_info(_Marked("utf-32", codecs.utf_32_encode, codecs.utf_32_decode, codecs.utf_32_le_encode,
                                    codecs.utf_32_ex_decode, codecs.utf_32_le_decode, codecs.utf_32_be_decode, 4),
                            _MarkedDecoder)
    return None


_ASCII = "".join(map(chr, range(128)))

# One CodecInfo for each module: every alias has the same functions.
_found: dict = {}


def search(name):
    """The CodecInfo for a normalized ``name``, or None for no codec."""
    module = canonical_name(name)
    if "." in module or not module:
        return None
    info = _found.get(module)
    if info is None:
        info = _search_module(module)
        if info is not None:
            _found[module] = info
    return info


def _search_module(module):
    single = SINGLE_BYTE.get(module)
    if single is not None:
        table = _Table(single[1] if len(single[1]) == 256 else _ASCII + single[1])
        return _info(single[0], table.encode, table.decode)
    found = _unicode_info(module)
    if found is not None:
        return found
    linked = _linked_module("encodings." + module)
    entry = getattr(linked, "getregentry", None)
    return None if entry is None else entry()


def missing_codec(encoding, name, suggestion=""):
    """The LookupError for a name no search function knows. CPython would find
    the codecs of its encodings package; the note tells how this program can
    hold them."""
    module = canonical_name(name)
    if module in _BYTES_CODECS and suggestion:
        return LookupError(f"'{encoding}' is not a text encoding; use {suggestion} to handle arbitrary codecs")
    error = LookupError("unknown encoding: " + encoding)
    if module in _BYTES_CODECS or f" {module} " in PACKAGE_CODECS:
        error.add_note(f"The program holds no encodings.{module}: import it, or write the codec's name as a string.")
    return error


_BYTES_CODECS = ("base64_codec", "bz2_codec", "hex_codec", "quopri_codec", "rot_13", "uu_codec", "zlib_codec")
