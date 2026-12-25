"""``struct`` provider for pcc-owned code and compiled programs.

Standard layouts (``<``, ``>``, ``!``, ``=``) cover every integer, bytes,
bool and IEEE float (``e``/``f``/``d``) code.  ``@`` and a format with no
prefix use the LP64 native layout of pcc's little-endian targets: ``l``/``L``,
``n``/``N`` and ``P`` are 8 bytes and every field is aligned to its size.
Unsupported shapes fail before producing partial bytes.
"""
from __future__ import annotations

# CPython has these functions in C.
__pcc_builtin_functions__ = ("_clearcache", "calcsize", "iter_unpack", "pack", "pack_into", "unpack", "unpack_from")

try:
    from pcc.stdlib._pcc_float_bits import _bits_to_float16, _bits_to_float32, _bits_to_float64, _float16_to_bits, _float32_to_bits, _float64_to_bits
except ImportError:
    # pcc publishes this provider as the top-level stdlib module ``struct``.
    from _pcc_float_bits import (
        _bits_to_float16,
        _bits_to_float32,
        _bits_to_float64,
        _float16_to_bits,
        _float32_to_bits,
        _float64_to_bits,
    )
import operator as _operator
import sys as _sys

from pcc.extern import c_int64, c_obj, c_rawptr, extern
from pcc.unsafe import (
    abi_constant, load_i8, load_i32, load_i64, null, ptr_is_null,
    store_i8, store_i32, store_i64,
)


class error(Exception):
    pass


# Field plan kinds.  A ``Struct`` resolves its format once into
# ``(kind, width, signed, count)`` integer rows so the hot unpack loop never
# re-dispatches on format characters.
_KIND_INT = 0
_KIND_PAD = 1
_KIND_BYTES = 2
_KIND_CHAR = 3
_KIND_BOOL = 4
_KIND_FLOAT = 5
_KIND_COMPLEX = 6


def _native_payload_reads_available() -> bool:
    """True only when pcc lowered ``pcc.unsafe`` for this module.

    CPython is the source-level oracle for this provider: its ``pcc.unsafe``
    stubs raise, so the host keeps the generic byte-slice decode while the
    compiled module reads immutable ``bytes`` payloads in place.
    """
    try:
        return ptr_is_null(null()) != 0
    except NotImplementedError:
        return False


_NATIVE_PAYLOAD_READS = _native_payload_reads_available()

# A fresh, unshared bytes object; the data operand may be null.
_py_bytes_new: "extern" = extern("py_bytes_new", (c_rawptr, c_int64), c_obj)


_SIZES = {
    "x": 1,
    "c": 1,
    "b": 1,
    "B": 1,
    "?": 1,
    "h": 2,
    "H": 2,
    "i": 4,
    "I": 4,
    "l": 4,
    "L": 4,
    "q": 8,
    "Q": 8,
    "e": 2,
    "f": 4,
    "d": 8,
    "F": 8,
    "D": 16,
    "s": 1,
}


def _format_text(fmt) -> str:
    """The text of a format given as ``str`` or ``bytes``."""
    if isinstance(fmt, bytes):
        text = fmt.decode("latin-1")
    elif isinstance(fmt, str):
        text = fmt
    else:
        raise TypeError(
            "Struct() argument 1 must be a str or bytes object, not "
            + type(fmt).__name__
        )
    if not text.isascii():
        raise ValueError("non-ASCII character in struct format")
    return text


def _buffer_argument(value):
    """Return the contents of a buffer argument as bytes or bytearray.

    ``bytes(value)`` alone accepts too much: an integer would become that many
    zero bytes and a list of integers would become their byte values.
    """
    if isinstance(value, (bytes, bytearray)):
        return value
    try:
        view = memoryview(value)
    except TypeError:
        raise TypeError(
            "a bytes-like object is required, not '" + type(value).__name__ + "'"
        ) from None
    return _byte_view(view)


def _writable_bytes(buffer):
    """``buffer`` as a bytearray or a writable view of bytes, else None."""
    if isinstance(buffer, bytearray):
        return buffer
    try:
        view = memoryview(buffer)
        return None if view.readonly else _byte_view(view)
    except (TypeError, ValueError, BufferError):
        return None


def _byte_view(view):
    """The same memory as a plain sequence of bytes, without a copy."""
    if not view.c_contiguous:
        raise BufferError("memoryview: underlying buffer is not C-contiguous")
    if view.ndim == 1 and view.format == "B":
        return view
    if view.nbytes == 0:
        return b""
    return view.cast("B")


def _parse_format(fmt: str):
    if fmt == "":
        return "little", []
    prefix = fmt[0]
    native = False
    if prefix == "<" or prefix == "=" :
        byteorder = "little"
        index = 1
    elif prefix == ">" or prefix == "!":
        byteorder = "big"
        index = 1
    elif prefix == "@":
        byteorder = "little"
        native = True
        index = 1
    else:
        # No prefix is ``@``: native sizes and alignment.
        byteorder = "little"
        native = True
        index = 0

    fields = []
    repeat = -1
    while index < len(fmt):
        ch = fmt[index]
        index += 1
        if ch == " ":
            continue
        if ch >= "0" and ch <= "9":
            if repeat < 0:
                repeat = 0
            repeat = repeat * 10 + (ord(ch) - ord("0"))
            continue
        if ch == "Z":  # Zf and Zd are other names of F and D.
            ch = {"f": "F", "d": "D"}.get(fmt[index:index + 1], ch)
            index += 1
        if ch not in _SIZES and not (native and ch in "nNP"):
            raise error("bad char in struct format")
        count = repeat if repeat >= 0 else 1
        fields.append((ch, count))
        repeat = -1
    if repeat >= 0:
        raise error("repeat count given without format specifier")
    if native:
        fields = _native_layout(fields)
    return byteorder, fields


# Native spellings of the 8-byte integer codes. A C long has 4 bytes on Windows.
_NATIVE_WIDE = {"n": "q", "N": "Q", "P": "Q"}
if _sys.platform != "win32":
    _NATIVE_WIDE["l"] = "q"
    _NATIVE_WIDE["L"] = "Q"


def _native_layout(fields):
    """``@`` fields: native ``l``/``L``/``n``/``N``/``P`` and size alignment.

    Each field starts at a multiple of its item size (bytes, chars and pads
    are unaligned); the struct is not padded at its end, as in CPython.
    """
    out = []
    offset = 0
    for ch, count in fields:
        ch = _NATIVE_WIDE.get(ch, ch)
        size = _SIZES[ch]
        if ch != "x" and ch != "s" and ch != "c" and size > 1 and count > 0:
            padding = (-offset) % (size // 2 if ch == "F" or ch == "D" else size)
            if padding:
                out.append(("x", padding))
                offset += padding
        out.append((ch, count))
        offset += size * count
    return out


def _float_width_bits(ch: str, value: float):
    """IEEE bits of ``value`` for float code ``ch``; finite overflow raises.

    Unannotated result, like ``_float64_to_bits``: a negative double's pattern
    is >= 2**63, which an ``-> int`` i64 lane cannot carry in pcc's own build.
    """
    if ch == "d":
        return _float64_to_bits(value)
    bits = _float32_to_bits(value) if ch == "f" else _float16_to_bits(value)
    exponent_mask = 0x7F800000 if ch == "f" else 0x7C00
    if (bits & exponent_mask) == exponent_mask and value == value:
        if value - value == 0.0:
            raise OverflowError("float too large to pack with " + ch + " format")
    return bits


def _float_from_bits(width: int, bits) -> float:
    if width == 8:
        return _bits_to_float64(bits)
    if width == 4:
        return _bits_to_float32(bits)
    return _bits_to_float16(bits)


def _format_size(fields) -> int:
    total = 0
    for ch, count in fields:
        total += _SIZES[ch] * count
    return total


def _integer_shape(ch: str):
    if ch == "b":
        return 1, True
    if ch == "B" or ch == "?":
        return 1, False
    if ch == "h":
        return 2, True
    if ch == "H":
        return 2, False
    if ch == "i" or ch == "l":
        return 4, True
    if ch == "I" or ch == "L":
        return 4, False
    if ch == "q":
        return 8, True
    if ch == "Q":
        return 8, False
    raise error("not an integer format code: " + repr(ch))


def _pack_int(numeric, width: int, signed: int, byteorder: str) -> bytes:
    """Range-check and encode one integer without bigint constants.

    A 64-bit bound such as ``2**64`` is a bigint in pcc's own build, so the
    check uses shifts and the value is written as two 32-bit halves: an i64
    field never leaves the machine-integer lane.
    """
    if width == 8:
        top = numeric >> 63
        if signed:
            if top != 0 and top != -1:
                raise error("argument out of range")
        elif numeric < 0 or top > 1:
            raise error("argument out of range")
        low = (numeric & 0xFFFFFFFF).to_bytes(4, byteorder)
        high = ((numeric >> 32) & 0xFFFFFFFF).to_bytes(4, byteorder)
        if byteorder == "little":
            return low + high
        return high + low
    bits = width * 8
    if signed:
        limit = 1 << (bits - 1)
        if numeric < -limit or numeric >= limit:
            raise error("argument out of range")
        if numeric < 0:
            numeric += 1 << bits
    elif numeric < 0 or numeric >= (1 << bits):
        raise error("argument out of range")
    return numeric.to_bytes(width, byteorder)


def _plan_value_count(plan) -> int:
    total = 0
    for kind, _width, _signed, count in plan:
        if kind == _KIND_BYTES:
            total += 1
        elif kind != _KIND_PAD:
            total += count
    return total


def _pack_plan(byteorder: str, plan, value_count: int, values) -> bytes:
    if len(values) != value_count:
        raise error(
            "pack expected "
            + str(value_count)
            + " items for packing (got "
            + str(len(values))
            + ")"
        )
    parts = []
    value_index = 0
    for kind, width, signed, count in plan:
        if kind == _KIND_PAD:
            parts.append(b"\x00" * count)
            continue
        if kind == _KIND_BYTES:
            raw = values[value_index]
            value_index += 1
            if not isinstance(raw, (bytes, bytearray)):
                raise error("argument for 's' must be a bytes object")
            raw = bytes(raw)
            parts.append(raw[:count])
            if len(raw) < count:
                parts.append(b"\x00" * (count - len(raw)))
            continue
        item_index = 0
        while item_index < count:
            value = values[value_index]
            value_index += 1
            item_index += 1
            if kind == _KIND_CHAR:
                if not isinstance(value, (bytes, bytearray)) or len(value) != 1:
                    raise error("char format requires a bytes object of length 1")
                parts.append(bytes(value))
            elif kind == _KIND_FLOAT:
                try:
                    number = float(value)
                except (TypeError, ValueError) as exc:
                    raise error("required argument is not a float") from exc
                code = "d" if width == 8 else ("f" if width == 4 else "e")
                parts.append(_float_width_bits(code, number).to_bytes(width, byteorder))
            elif kind == _KIND_COMPLEX:
                try:
                    pair = complex(value) if not isinstance(value, str) else None
                except Exception:
                    pair = None
                if pair is None:
                    raise error("required argument is not a complex")
                for part in (pair.real, pair.imag):
                    if width == 8:
                        bits = _float64_to_bits(part)
                    elif byteorder == "big":
                        bits = _float_width_bits("f", part)
                    else:  # CPython's C conversion: a large part becomes infinite.
                        bits = _float32_to_bits(part)
                    parts.append(bits.to_bytes(width, byteorder))
            elif kind == _KIND_BOOL:
                parts.append(b"\x01" if bool(value) else b"\x00")
            else:
                # CPython takes integers through __index__ only: a float or a
                # str is an error, not a value to truncate or parse.
                # An error that __index__ itself raises passes through.
                if type(value) is int:
                    numeric = value
                elif hasattr(type(value), "__index__"):
                    numeric = _operator.index(value)
                else:
                    raise error("required argument is not an integer")
                parts.append(_pack_int(numeric, width, signed, byteorder))
    return b"".join(parts)


def _normalize_offset(buffer_len: int, offset: int) -> int:
    offset = int(offset)
    if offset < 0:
        if offset + buffer_len < 0:
            raise error(
                "offset " + str(offset) + " out of range for "
                + str(buffer_len) + "-byte buffer"
            )
        offset += buffer_len
    return offset


def _short_buffer(function: str, verb: str, offset: int, size: int, total: int):
    return error(
        function + " requires a buffer of at least " + str(offset + size)
        + " bytes for " + verb + " " + str(size) + " bytes at offset "
        + str(offset) + " (actual buffer size is " + str(total) + ")"
    )


def _build_plan(fields) -> list[tuple[int, int, int, int]]:
    """Resolve parsed fields into ``(kind, width, signed, count)`` rows."""
    plan = []
    for ch, count in fields:
        if ch == "x":
            plan.append((_KIND_PAD, 1, 0, count))
        elif ch == "s":
            plan.append((_KIND_BYTES, 1, 0, count))
        elif ch == "c":
            plan.append((_KIND_CHAR, 1, 0, count))
        elif ch == "?":
            plan.append((_KIND_BOOL, 1, 0, count))
        elif ch == "e" or ch == "f" or ch == "d":
            plan.append((_KIND_FLOAT, _SIZES[ch], 0, count))
        elif ch == "F" or ch == "D":
            plan.append((_KIND_COMPLEX, _SIZES[ch] // 2, 0, count))
        else:
            width, signed = _integer_shape(ch)
            plan.append((_KIND_INT, width, 1 if signed else 0, count))
    return plan


def _unpack_generic(
    byteorder: str, plan: list[tuple[int, int, int, int]], raw, offset: int
) -> tuple:
    """Byte-slice decode shared by CPython and by big-endian layouts."""
    values = []
    cursor = offset
    for kind, width, signed, count in plan:
        if kind == _KIND_PAD:
            cursor += count
            continue
        if kind == _KIND_BYTES:
            values.append(bytes(raw[cursor : cursor + count]))
            cursor += count
            continue
        item_index = 0
        while item_index < count:
            item_index += 1
            if kind == _KIND_CHAR:
                values.append(bytes(raw[cursor : cursor + 1]))
                cursor += 1
                continue
            numeric = int.from_bytes(raw[cursor : cursor + width], byteorder)
            if kind == _KIND_FLOAT:
                cursor += width
                values.append(_float_from_bits(width, numeric))
                continue
            if kind == _KIND_COMPLEX:
                second = int.from_bytes(raw[cursor + width : cursor + width * 2], byteorder)
                cursor += width * 2
                values.append(complex(_float_from_bits(width, numeric), _float_from_bits(width, second)))
                continue
            if signed != 0:
                # Derive both bounds from ``width`` with one shift each.
                #
                # The replaced form chose ``modulus`` through an if/elif/else
                # over 0x100 / 0x10000 / 0x100000000 / 0x10000000000000000 and
                # tested ``numeric >= modulus // 2``.  Compiled, that returned
                # every 8-byte signed big-endian field exactly one modulus low
                # -- ">q" and ">qq" decoded 806238318454171918 as
                # -17640505755255379698 -- while widths 1/2/4 and every
                # little-endian form were correct.  The same shape in an
                # isolated probe answers correctly, so the trigger is
                # something about this function, not the branch chain itself;
                # it is not diagnosed.  This form is differentially checked
                # against CPython across the signed/unsigned and
                # little/big-endian matrix in
                # tests/python/test_native_isinstance_and_struct_boundaries.py.
                sign_bit = 1 << (width * 8 - 1)
                if numeric >= sign_bit:
                    numeric -= sign_bit * 2
            cursor += width
            values.append(bool(numeric) if kind == _KIND_BOOL else numeric)
    return tuple(values)


def _unpack_native_little(
    plan: list[tuple[int, int, int, int]], raw, offset: int
) -> tuple:
    """Decode little-endian integer fields straight from a ``bytes`` payload.

    Only reached when pcc lowered ``pcc.unsafe`` for this module and the caller
    already normalized and bounds-checked ``offset`` against ``len(raw)``, so
    every load stays inside the immutable payload.  ``raw`` is re-read from
    its rooted local on every access rather than cached as a derived address,
    which keeps the loop correct under the moving collectors.  The result is
    value-identical to ``_unpack_generic``: signed widths come back
    sign-extended, unsigned widths are lifted to their non-negative Python
    ``int`` and ``?`` fields become ``bool``.
    """
    # The payload offset is a compiler-provided freestanding ABI constant so
    # the cursor stays an exact machine integer; importing the same value from
    # the runtime port module makes it a dynamic global whose i64 conversion
    # would pull a CPython bridge into this strict no-libpython module.
    data_offset = abi_constant("object.bytes.data_offset")
    values = []
    cursor = data_offset + offset
    for kind, width, signed, count in plan:
        if kind == _KIND_PAD:
            cursor += count
            continue
        if kind == _KIND_BYTES:
            start = cursor - data_offset
            values.append(bytes(raw[start : start + count]))
            cursor += count
            continue
        item_index = 0
        while item_index < count:
            item_index += 1
            if kind == _KIND_CHAR:
                start = cursor - data_offset
                values.append(bytes(raw[start : start + 1]))
                cursor += 1
                continue
            if width == 8:
                numeric = load_i64(raw, cursor)
                if signed == 0 and numeric < 0:
                    numeric = numeric + 0x10000000000000000
            elif width == 4:
                numeric = load_i32(raw, cursor)
                if signed == 0 and numeric < 0:
                    numeric = numeric + 0x100000000
            elif width == 2:
                low = load_i8(raw, cursor) & 0xFF
                numeric = (load_i8(raw, cursor + 1) << 8) | low
                if signed == 0 and numeric < 0:
                    numeric = numeric + 0x10000
            else:
                numeric = load_i8(raw, cursor)
                if signed == 0 and numeric < 0:
                    numeric = numeric + 0x100
            cursor += width
            values.append(bool(numeric) if kind == _KIND_BOOL else numeric)
    return tuple(values)


def _unpack_native_int_record(shape, raw, offset: int) -> tuple:
    """Decode one ``_int_record_shape`` record from a ``bytes`` payload.

    The caller bounds-checked the whole record. ``raw`` is re-read from its
    rooted local on every load, as in ``_unpack_native_little``.
    """
    values = []
    cursor: int = abi_constant("object.bytes.data_offset") + offset
    for code in shape:
        field: int = code
        if field < 0:
            cursor -= field
            continue
        width: int = field >> 1
        if width == 4:
            word: int = load_i32(raw, cursor)
            if not field & 1:
                word &= 0xFFFFFFFF
            values.append(word)
        elif width == 8:
            numeric = load_i64(raw, cursor)
            if not field & 1 and numeric < 0:
                numeric = numeric + 0x10000000000000000
            values.append(numeric)
        elif width == 2:
            half: int = (load_i8(raw, cursor + 1) << 8) | (load_i8(raw, cursor) & 0xFF)
            if not field & 1:
                half &= 0xFFFF
            values.append(half)
        else:
            byte: int = load_i8(raw, cursor)
            if not field & 1:
                byte &= 0xFF
            values.append(byte)
        cursor += width
    return tuple(values)


def _unpack_plan(byteorder: str, plan, size: int, buffer, offset: int) -> tuple:
    # Bytes and bytearray buffers are read in place. Copying either made every
    # unpack_from O(len(buffer)) -- the self-backend stack-map validator calls
    # unpack_from tens of thousands of times on one multi-hundred-KB payload,
    # and under pcc1 that copy loop was 32% of a codegen worker's samples.
    # Only exact bytes have immutable data at object.bytes.data_offset.
    # Bytearrays have a different inline offset and can move to a growth
    # block. Use bounded field slices through their normal buffer operations.
    raw = _buffer_argument(buffer)
    offset = _normalize_offset(len(raw), offset)
    if offset + size > len(raw):
        raise _short_buffer("unpack_from", "unpacking", offset, size, len(raw))
    if type(raw) is memoryview:
        # Copy one record, never the whole buffer.
        raw = bytes(raw[offset:offset + size])
        offset = 0
    if (_NATIVE_PAYLOAD_READS and type(raw) is bytes
            and byteorder == "little" and not _plan_has_float(plan)):
        return _unpack_native_little(plan, raw, offset)
    return _unpack_generic(byteorder, plan, raw, offset)


def _plan_has_float(plan) -> bool:
    for kind, _width, _signed, _count in plan:
        if kind == _KIND_FLOAT or kind == _KIND_COMPLEX:
            return True
    return False


def _unpack_fields(byteorder: str, fields, buffer, offset: int):
    return _unpack_plan(
        byteorder, _build_plan(fields), _format_size(fields), buffer, offset
    )


def _single_int_shape(plan, byteorder: str):
    """``(width, byteorder, sign_bit, modulus)`` for a one-integer format.

    ``"<Q"``/``"<I"``/``"<i"`` and friends are nearly every call the compiled
    linker makes: the Mach-O relocation reader and the stack-map validator do
    nothing else, tens of thousands of times per link.  Reading the bytes is
    not what costs -- 200k compiled ``<Q`` reads take 0.197s through
    ``int.from_bytes`` and 1.724s through the generic plan -- so the plan walk,
    its values list and its result tuple are the 8.8x.

    ``sign_bit``/``modulus`` are precomputed because ``int.from_bytes`` cannot
    take ``signed=`` here: that keyword leaves a ``py_cpy_*`` call in the IR and
    the native pipeline then replaces the whole function with a
    fail-closed stub.  A literal or dynamic ``byteorder`` argument stays native.
    """
    if len(plan) != 1:
        return None
    kind, width, signed, count = plan[0]
    if kind != _KIND_INT or count != 1:
        return None
    if signed != 0:
        return (width, byteorder, 1 << (width * 8 - 1), 1 << (width * 8))
    return (width, byteorder, 0, 1 << (width * 8))


def _int_record_shape(plan, byteorder: str, size: int):
    """Field codes of a little-endian plan of only integers and pad bytes.

    ``width * 2 + signed`` per integer value and ``-count`` per pad run.
    Bytes, chars, bools, floats and big-endian layouts keep the plan walk.
    The codes must cover all ``size`` bytes: the record is written into an
    uninitialised payload.
    """
    if byteorder != "little":
        return None
    shape = []
    covered = 0
    for kind, width, signed, count in plan:
        if kind == _KIND_PAD:
            if count > 0:
                shape.append(-count)
                covered += count
        elif kind == _KIND_INT:
            code = width * 2 + signed
            item = 0
            while item < count:
                shape.append(code)
                item += 1
            covered += width * count
        else:
            return None
    if covered != size:
        return None
    return shape


def _pack_native_int_record(shape, size: int, values):
    """Write each integer into one fresh bytes payload, or return None.

    The plan walk builds a bytes object per field and joins them; this
    allocates only the result. Only exact ints take this route, so the
    conversion and its errors stay with ``_pack_plan``. Range checks and
    messages are ``_pack_int``'s, in value order; 8-byte unsigned values
    are written as two 32-bit halves so no bigint reaches a 64-bit store.
    """
    for value in values:
        if type(value) is not int:
            return None
    result = _py_bytes_new(null(), size)
    cursor = abi_constant("object.bytes.data_offset")
    value_index = 0
    for code in shape:
        if code < 0:
            pad = 0
            while pad < -code:
                store_i8(result, cursor + pad, 0)
                pad += 1
            cursor = cursor - code
            continue
        width = code >> 1
        numeric = values[value_index]
        value_index += 1
        if width == 8:
            top = numeric >> 63
            if code & 1:
                if top != 0 and top != -1:
                    raise error("argument out of range")
                store_i64(result, cursor, numeric)
            else:
                if numeric < 0 or top > 1:
                    raise error("argument out of range")
                store_i32(result, cursor, numeric & 0xFFFFFFFF)
                store_i32(result, cursor + 4, (numeric >> 32) & 0xFFFFFFFF)
        else:
            bits = width * 8
            if code & 1:
                limit = 1 << (bits - 1)
                if numeric < -limit or numeric >= limit:
                    raise error("argument out of range")
            elif numeric < 0 or numeric >= (1 << bits):
                raise error("argument out of range")
            if width == 4:
                store_i32(result, cursor, numeric)
            elif width == 2:
                store_i8(result, cursor, numeric & 0xFF)
                store_i8(result, cursor + 1, (numeric >> 8) & 0xFF)
            else:
                store_i8(result, cursor, numeric)
        cursor += width
    return result


def _qword_record_shape(plan, byteorder: str):
    """A fixed record of two to four consecutive little-endian 64-bit integers.

    Compute the arity and signed fields once, for any equivalent format
    spelling. Padding, other widths, floats and larger records keep their
    original plan, rather than guessing at a buffer layout.
    """
    if byteorder != "little":
        return None
    count = 0
    signed_mask = 0
    for kind, width, signed, repeat in plan:
        if kind != _KIND_INT or width != 8 or repeat < 1 or count + repeat > 4:
            return None
        if signed:
            signed_mask = signed_mask | (((1 << repeat) - 1) << count)
        count += repeat
    if count < 2:
        return None
    return (count, signed_mask)


def _unpack_native_qword_record(raw: bytes, start: int, count: int, signed_mask: int) -> tuple:
    """Read a bounds-checked immutable payload without a plan loop or list.

    Each intrinsic receives the rooted bytes object, never a retained interior
    pointer. Unsigned conversion matches the ordinary native field decoder.
    """
    # The private plan is not a trusted memory capability: check the actual
    # immutable object and the exact arity before any payload read.
    if (type(raw) is not bytes or type(start) is not int or type(count) is not int
            or count < 2 or count > 4 or type(signed_mask) is not int
            or start < 0 or start > len(raw) - count * 8):
        raise error("fixed integer record is outside its buffer")
    cursor = abi_constant("object.bytes.data_offset") + start
    first = load_i64(raw, cursor)
    if signed_mask & 1 == 0 and first < 0:
        first = first + 0x10000000000000000
    second = load_i64(raw, cursor + 8)
    if signed_mask & 2 == 0 and second < 0:
        second = second + 0x10000000000000000
    if count == 2:
        return (first, second)
    third = load_i64(raw, cursor + 16)
    if signed_mask & 4 == 0 and third < 0:
        third = third + 0x10000000000000000
    if count == 3:
        return (first, second, third)
    fourth = load_i64(raw, cursor + 24)
    if signed_mask & 8 == 0 and fourth < 0:
        fourth = fourth + 0x10000000000000000
    return (first, second, third, fourth)


class Struct:
    def __init__(self, fmt):
        fmt = _format_text(fmt)
        self.format = fmt
        self._byteorder, self._fields = _parse_format(fmt)
        self.size = _format_size(self._fields)
        self._plan = _build_plan(self._fields)
        self._value_count = _plan_value_count(self._plan)
        self._single_int = _single_int_shape(self._plan, self._byteorder)
        self._qword_record = _qword_record_shape(self._plan, self._byteorder)
        # The host oracle has no native stores; it keeps the plan walk.
        self._int_record = (
            _int_record_shape(self._plan, self._byteorder, self.size)
            if _NATIVE_PAYLOAD_READS else None
        )

    def pack(self, *values) -> bytes:
        shape = self._int_record
        if shape is not None and len(values) == self._value_count:
            packed = _pack_native_int_record(shape, self.size, values)
            if packed is not None:
                return packed
        return _pack_plan(self._byteorder, self._plan, self._value_count, values)

    def unpack(self, buffer) -> tuple:
        raw = _buffer_argument(buffer)
        if type(raw) is not bytes:
            raw = bytes(raw)
        if len(raw) != self.size:
            raise error(
                "unpack requires a buffer of " + str(self.size) + " bytes"
            )
        fixed = self._qword_record
        if fixed is not None and _NATIVE_PAYLOAD_READS and type(raw) is bytes:
            count, signed_mask = fixed
            return _unpack_native_qword_record(raw, 0, count, signed_mask)
        return _unpack_plan(self._byteorder, self._plan, self.size, raw, 0)

    def unpack_from(self, buffer, offset: int = 0) -> tuple:
        shape = self._single_int
        if shape is not None:
            width, byteorder, sign_bit, modulus = shape
            raw = _buffer_argument(buffer)
            start = _normalize_offset(len(raw), offset)
            if start + width > len(raw):
                raise _short_buffer("unpack_from", "unpacking", start, width, len(raw))
            if (_NATIVE_PAYLOAD_READS and byteorder == "little" and type(raw) is bytes
                    and type(width) is int
                    and (width == 1 or width == 2 or width == 4 or width == 8)):
                cursor = abi_constant("object.bytes.data_offset") + start
                if width == 8:
                    value = load_i64(raw, cursor)
                elif width == 4:
                    value = load_i32(raw, cursor)
                elif width == 2:
                    value = (load_i8(raw, cursor + 1) << 8) | (load_i8(raw, cursor) & 0xFF)
                else:
                    value = load_i8(raw, cursor)
                # The native reads are sign-extended. Unsigned fields keep
                # their exact Python integer, including the 64-bit high bit.
                if not sign_bit and value < 0:
                    value = value + modulus
                return (value,)
            value = int.from_bytes(raw[start : start + width], byteorder)
            if sign_bit and value >= sign_bit:
                value = value - modulus
            return (value,)
        fixed = self._qword_record
        if fixed is not None and _NATIVE_PAYLOAD_READS and type(buffer) is bytes:
            count, signed_mask = fixed
            start = _normalize_offset(len(buffer), offset)
            if start + self.size > len(buffer):
                raise _short_buffer(
                    "unpack_from", "unpacking", start, self.size, len(buffer))
            return _unpack_native_qword_record(buffer, start, count, signed_mask)
        record = self._int_record
        if record is not None and type(buffer) is bytes:
            start = _normalize_offset(len(buffer), offset)
            if start + self.size > len(buffer):
                raise _short_buffer(
                    "unpack_from", "unpacking", start, self.size, len(buffer))
            return _unpack_native_int_record(record, buffer, start)
        return _unpack_plan(
            self._byteorder, self._plan, self.size, buffer, offset
        )

    def iter_unpack(self, buffer):
        """Yield one tuple per fixed-size chunk of ``buffer``.

        CPython validates the buffer length when ``iter_unpack`` is *called*
        and only then returns a lazy iterator, so the size check lives here
        and the walk lives in the generator below.  Without this method a
        `Struct.iter_unpack` call fell back to CPython, which fail-closed
        stubbed `precise_stackmap.validate_stack_map_payload` -- the final
        stack-map check on every self-hosted link.
        """
        if self.size <= 0:
            raise error("cannot iteratively unpack with a struct of length 0")
        raw = _buffer_argument(buffer)
        total = len(raw)
        if total % self.size != 0:
            raise error(
                "iterative unpacking requires a buffer of a multiple of "
                + str(self.size)
                + " bytes"
            )
        # A memoryview stays a view, so later writes to its exporter are seen.
        return self._iter_unpack_chunks(raw, total)

    def _iter_unpack_chunks(self, buffer, total: int):
        offset = 0
        fixed = self._qword_record
        if fixed is not None and _NATIVE_PAYLOAD_READS and type(buffer) is bytes:
            # iter_unpack already checked that this immutable input consists
            # of complete records. Use the same owned decoder without a new
            # field plan, conversion, or bounds check at every iteration.
            count, signed_mask = fixed
            if type(count) is not int or count < 2 or count > 4 or self.size != count * 8:
                raise error("invalid fixed integer record size")
            stride = count * 8
            while offset < total:
                yield _unpack_native_qword_record(buffer, offset, count, signed_mask)
                offset += stride
            return
        while offset < total:
            yield _unpack_plan(
                self._byteorder, self._plan, self.size, buffer, offset
            )
            offset = offset + self.size

    def pack_into(self, buffer, offset: int, *values) -> None:
        self._pack_into(1, buffer, offset, values)

    def _pack_into(self, position: int, buffer, offset, values) -> None:
        target = _writable_bytes(buffer)
        if target is None:
            raise TypeError(
                "pack_into() argument " + str(position)
                + " must be read-write bytes-like object, not "
                + ("None" if buffer is None else type(buffer).__name__)
            )
        payload = self.pack(*values)
        offset = _normalize_offset(len(target), offset)
        if offset + len(payload) > len(target):
            raise _short_buffer(
                "pack_into", "packing", offset, len(payload), len(target))
        target[offset:offset + len(payload)] = payload


_FORMAT_CACHE = {}


def _cached_struct(fmt) -> Struct:
    # Module-level operations share a bounded immutable format plan, just as
    # an explicit Struct does. Rebuilding it for every record dominated native
    # object decoding even though the format strings were identical.
    if not isinstance(fmt, str):
        return Struct(fmt)
    layout = _FORMAT_CACHE.get(fmt)
    if layout is not None:
        return layout
    layout = Struct(fmt)
    if len(_FORMAT_CACHE) >= 100:
        _FORMAT_CACHE.clear()
    _FORMAT_CACHE[fmt] = layout
    return layout


def _clearcache() -> None:
    _FORMAT_CACHE.clear()


def calcsize(fmt) -> int:
    return _cached_struct(fmt).size


def pack(fmt, *values) -> bytes:
    return _cached_struct(fmt).pack(*values)


def unpack(fmt, buffer) -> tuple:
    return _cached_struct(fmt).unpack(buffer)


def pack_into(fmt, buffer, offset: int, *values) -> None:
    _cached_struct(fmt)._pack_into(2, buffer, offset, values)


def unpack_from(fmt, buffer, offset: int = 0) -> tuple:
    return _cached_struct(fmt).unpack_from(buffer, offset)


def iter_unpack(fmt, buffer):
    return _cached_struct(fmt).iter_unpack(buffer)
