"""Create and manipulate C compatible data types in Python."""
# Modules/_ctypes over raw memory and the system's libffi. A C type's class
# has one _Info with what CPython keeps in the type object.
from __future__ import annotations

import os as _os
import sys as _sys

# CPython has these functions in C.
__pcc_builtin_functions__ = True

if _sys.platform == "win32":
    raise ImportError("ctypes is not ported to Windows yet", name="_ctypes")

import _weakref
from _pcc_warn import error_pending as _error_pending, warn as _warn
from _thread import _local
from sys import _report_unraisable as _unraisable
from _clibrary import (
    call as _call, callback as _callback, c_octets as _c_octets, direct as _direct,
    library_function as _library_function, octets as _octets, octets_address as _octets_address,
    open_library as _open_library, signed as _signed,
)
from pcc.extern import c_int64, c_obj, c_rawptr, c_void, extern
from pcc.unsafe import (
    calloc, free, int_to_ptr, load_f64, load_i8, load_i32, load_i64, memcpy, memmove, memset,
    ptr_to_int, store_f64, store_i8, store_i32, store_i64,
)

_new_bytes = extern("py_bytes_new", (c_rawptr, c_int64), c_obj)
_object_address = extern("py_obj_id", (c_obj,), c_int64)
_object_at = extern("PyObject_SelfIter", (c_rawptr,), c_obj)
_take_reference = extern("py_incref", (c_obj,), c_void)
_drop_reference = extern("py_decref", (c_obj,), c_void)
_pin = extern("pcc_gc_pin", (c_obj,), c_void)
_unpin = extern("pcc_gc_unpin", (c_obj,), c_void)
_view_of_memory = extern("py_memoryview_over_memory", (c_obj, c_rawptr, c_int64, c_int64), c_obj)
_view_of_items = extern(
    "py_memoryview_over_items", (c_obj, c_rawptr, c_rawptr, c_int64, c_int64, c_int64, c_rawptr), c_obj)
_foreign_code_may_run = extern("pcc_process_foreign", (), c_void)

RTLD_LOCAL = 4 if _sys.platform == "darwin" else 0
RTLD_GLOBAL = 8 if _sys.platform == "darwin" else 256
_RTLD_NOW = 2
FUNCFLAG_CDECL = 1
FUNCFLAG_PYTHONAPI = 4
FUNCFLAG_USE_ERRNO = 8
FUNCFLAG_USE_LASTERROR = 16
_IS_POINTER = 0x100
_HAS_POINTER = 0x200
CTYPES_MAX_ARGCOUNT = 1024
SIZEOF_TIME_T = 8

_ARM = _os.uname().machine in ("arm64", "aarch64")
_DARWIN = _sys.platform == "darwin"
_MAX_REGISTER_STRUCT = 32 if _ARM else 16
_FFI_ABI = 1 if _ARM else 2
_WORD = 0xFFFFFFFFFFFFFFFF
_UNSET = object()

if _DARWIN:
    # A program can call any function of any library from here on.
    _foreign_code_may_run()

_libc = _open_library((b"/usr/lib/libSystem.B.dylib\0",), (b"libc.so.6\0", b"libc.so\0"))
_errno_function = _library_function(_libc, b"__error\0" if _DARWIN else b"__errno_location\0")


def _libc_function(name):
    address = _library_function(_libc, name)
    if not address and not _DARWIN:
        address = _library_function(_open_library((), (b"libdl.so.2\0",)), name)
    return address


# Looked up here: a lookup takes the text of the last error away.
_dlopen, _dlclose = _libc_function(b"dlopen\0"), _libc_function(b"dlclose\0")
_dlsym, _dlerror = _libc_function(b"dlsym\0"), _libc_function(b"dlerror\0")


_owned_memmove = extern("pcc_memmove_address", (), c_rawptr)
_owned_memset = extern("pcc_memset_address", (), c_rawptr)
_memmove_addr = ptr_to_int(_owned_memmove())
_memset_addr = ptr_to_int(_owned_memset())


# ---- memory ----------------------------------------------------------------

class _Memory:
    """A zeroed block outside of the collector's heap."""
    __slots__ = ("address",)

    def __init__(self, size):
        block = calloc(1, size if size > 0 else 1)
        self.address = ptr_to_int(block)
        if not self.address:
            raise MemoryError

    def __del__(self):
        free(int_to_ptr(self.address))


class _Held:
    """An object whose address C code has: it must not move."""
    __slots__ = ("value",)

    def __init__(self, value):
        self.value = value
        _pin(value)

    def __del__(self):
        _unpin(self.value)


class CThunkObject:
    """CThunkObject"""
    __slots__ = ("__weakref__", "callable", "converters", "restype", "setfunc", "ffi_restype", "flags",
                 "_block", "_closure", "_number", "entry", "_types")

    def __del__(self):
        if self._closure:
            _direct(_ffi("ffi_closure_free"), self._closure)
        _thunks.pop(self._number, None)


class _Capsule:
    """The owner of a wide string that a pointer refers to."""
    __slots__ = ("memory",)

    def __init__(self, memory):
        self.memory = memory


def _read(address, size):
    """The unsigned integer of 1, 2, 4 or 8 bytes at an address."""
    data = int_to_ptr(address)
    if size == 4:
        return load_i32(data, 0) & 0xFFFFFFFF
    if size == 8:
        return load_i64(data, 0) & _WORD
    if size == 1:
        return load_i8(data, 0) & 0xFF
    return load_i8(data, 0) & 0xFF | (load_i8(data, 1) & 0xFF) << 8


def _write(address, size, value):
    """Store the low bytes of an integer."""
    data = int_to_ptr(address)
    if size == 4:
        value &= 0xFFFFFFFF
        store_i32(data, 0, value - 0x100000000 if value >= 0x80000000 else value)
    elif size == 8:
        value &= _WORD
        store_i64(data, 0, value - 0x10000000000000000 if value >= 0x8000000000000000 else value)
    elif size == 1:
        store_i8(data, 0, value & 0xFF)
    else:
        store_i8(data, 0, value & 0xFF)
        store_i8(data, 1, value >> 8 & 0xFF)


def _bytes_at(address, size):
    return _new_bytes(int_to_ptr(address), size)


def _copy_in(address, data):
    memcpy(int_to_ptr(address), int_to_ptr(_octets_address(data)), len(data))


def _wide_text(address, count):
    return _bytes_at(address, count * 4).decode("utf-32-le", "surrogatepass")


def _wide_bytes(text):
    return text.encode("utf-32-le", "surrogatepass")


def _wide_length(address):
    data = int_to_ptr(address)
    count = 0
    while load_i32(data, count * 4):
        count += 1
    return count


def _address_of_integer(value):
    """PyLong_AsVoidPtr: the unsigned address."""
    if value > _WORD or value < -0x8000000000000000:
        raise OverflowError("int too large to convert to C void *" if False else "int too big to convert")
    return value & _WORD


# ---- the values of the simple types ----------------------------------------

def _swap(value, size):
    return int.from_bytes(value.to_bytes(size, "little"), "big")


def _integer(value):
    if type(value) is int:
        return value
    return _index(value)


def _index(value):
    from operator import index
    return index(value)


def _make_integer(size, is_signed):
    bits = size * 8
    top = 1 << bits - 1
    span = 1 << bits

    def get(address, packed):
        value = _read(address, size)
        width = packed >> 16
        if width:
            value = value >> (packed & 0xFFFF) & (1 << width) - 1
            if is_signed and value >> width - 1:
                value -= 1 << width
        elif is_signed and value >= top:
            value -= span
        return value

    def set(address, value, packed):
        value = _integer(value)
        width = packed >> 16
        if width:
            mask = (1 << width) - 1
            low = packed & 0xFFFF
            value = _read(address, size) & ~(mask << low) | (value & mask) << low
        _write(address, size, value)

    if size == 1:
        return set, get, set, get

    def get_swapped(address, packed):
        value = _swap(_read(address, size), size)
        width = packed >> 16
        if width:
            value = value >> (packed & 0xFFFF) & (1 << width) - 1
            if is_signed and value >> width - 1:
                value -= 1 << width
        elif is_signed and value >= top:
            value -= span
        return value

    def set_swapped(address, value, packed):
        value = _integer(value) & span - 1
        width = packed >> 16
        if width:
            mask = (1 << width) - 1
            low = packed & 0xFFFF
            value = _swap(_read(address, size), size) & ~(mask << low) | (value & mask) << low
        _write(address, size, _swap(value, size))

    return set, get, set_swapped, get_swapped


def _v_set(address, value, size):
    _write(address, 2, 0xFFFF if value else 0)


def _v_get(address, size):
    return _read(address, 2) != 0


def _bool_set(address, value, size):
    _write(address, 1, 1 if value else 0)


def _bool_get(address, size):
    return _read(address, 1) != 0


def _real(value):
    """PyFloat_AsDouble."""
    if type(value) is float:
        return value
    if isinstance(value, float):
        return float.__float__(value)
    kind = type(value)
    if hasattr(kind, "__float__") or hasattr(kind, "__index__"):
        return float(value)
    raise TypeError("must be real number, not " + kind.__name__)


def _complex(value):
    if type(value) is complex:
        return value
    if isinstance(value, complex) or hasattr(type(value), "__complex__"):
        return complex(value)
    return complex(_real(value), 0.0)


def _d_set(address, value, size):
    store_f64(int_to_ptr(address), 0, _real(value))


def _d_get(address, size):
    return load_f64(int_to_ptr(address), 0)


def _d_set_swapped(address, value, size):
    _d_set(address, value, size)
    _write(address, 8, _swap(_read(address, 8), 8))


def _double_of_bits(bits):
    from struct import pack, unpack
    return unpack("<d", pack("<Q", bits))[0]


def _bits_of_double(value):
    from struct import pack, unpack
    return unpack("<Q", pack("<d", value))[0]


def _d_get_swapped(address, size):
    return _double_of_bits(_swap(_read(address, 8), 8))


def _float_bits(value):
    from struct import pack
    if value - value != 0 or -3.4028234663852886e38 <= value <= 3.4028234663852886e38:
        try:
            return int.from_bytes(pack("<f", value), "little")
        except OverflowError:
            pass
    return 0xFF800000 if value < 0 else 0x7F800000


def _float_of_bits(bits):
    from struct import unpack
    return unpack("<f", bits.to_bytes(4, "little"))[0]


def _f_set(address, value, size):
    _write(address, 4, _float_bits(_real(value)))


def _f_get(address, size):
    return _float_of_bits(_read(address, 4))


def _f_set_swapped(address, value, size):
    _write(address, 4, _swap(_float_bits(_real(value)), 4))


def _f_get_swapped(address, size):
    return _float_of_bits(_swap(_read(address, 4), 4))


# A long double is a double on macOS, 80 bits on x86-64 and 128 on arm64 Linux.

def _long_double_set(address, value, size):
    if _DARWIN:
        return _d_set(address, value, size)
    bits = _bits_of_double(_real(value))
    sign, power, fraction = bits >> 63, bits >> 52 & 0x7FF, bits & (1 << 52) - 1
    if power == 0x7FF:
        power = 0x7FFF
    elif power:
        power += 16383 - 1023
    elif fraction:
        shift = 53 - fraction.bit_length()
        fraction = fraction << shift & (1 << 52) - 1
        power = 16383 - 1022 - shift
    if _ARM:
        number = sign << 127 | power << 112 | fraction << 60
    else:
        number = sign << 79 | power << 64 | (1 << 63 if power else 0) | fraction << 11
    _write(address, 8, number)
    _write(address + 8, 8, number >> 64)


def _long_double_get(address, size):
    if _DARWIN:
        return _d_get(address, size)
    if _ARM:
        number = _read(address, 8) | _read(address + 8, 8) << 64
        sign, power, fraction, width = number >> 127, number >> 112 & 0x7FFF, number & (1 << 112) - 1, 112
    else:
        head = _read(address + 8, 2)
        sign, power, fraction, width = head >> 15, head & 0x7FFF, _read(address, 8) & (1 << 63) - 1, 63
    if power == 0x7FFF:
        bits = 0x7FF << 52 | fraction >> width - 52 | (1 << 51 if fraction else 0)
        return _double_of_bits(sign << 63 | bits)
    if not power and not fraction:
        return -0.0 if sign else 0.0
    from math import ldexp
    try:
        value = ldexp(float(fraction | (1 << width if power else 0)), max(power, 1) - 16383 - width)
    except OverflowError:
        value = float("inf")
    return -value if sign else value


def _pair(set_part, get_part, size):
    def set(address, value, packed):
        value = _complex(value)
        set_part(address, value.real, size)
        set_part(address + size, value.imag, size)

    def get(address, packed):
        return complex(get_part(address, size), get_part(address + size, size))

    return set, get


def _object_set(address, value, size):
    held = _Held(value)
    _write(address, 8, _object_address(value))
    return held


def _object_get(address, size):
    pointer = _read(address, 8)
    if not pointer:
        raise ValueError("PyObject is NULL")
    return _object_at(int_to_ptr(pointer))


def _char_set(address, value, size):
    if isinstance(value, (bytes, bytearray)):
        if len(value) != 1:
            kind = "bytes" if isinstance(value, bytes) else "bytearray"
            raise TypeError("one character bytes, bytearray, or an integer in range(256) expected, "
                            f"not {kind} of length {len(value)}")
        value = value[0]
    elif isinstance(value, int):
        if not 0 <= value < 256:
            raise TypeError("integer not in range(256)")
    else:
        raise TypeError("one character bytes, bytearray, or an integer in range(256) expected, not "
                        + _full_name(type(value)))
    _write(address, 1, value)


def _char_get(address, size):
    return _bytes_at(address, 1)


def _wchar_set(address, value, size):
    if not isinstance(value, str):
        raise TypeError("a unicode character expected, not instance of " + _full_name(type(value)))
    if len(value) != 1:
        raise TypeError(f"a unicode character expected, not a string of length {len(value)}")
    _write(address, 4, ord(value))


def _wchar_get(address, size):
    return _wide_text(address, 1)


def _wide_array_set(address, value, size):
    if not isinstance(value, str):
        raise TypeError(f"unicode string expected instead of {type(value).__name__} instance")
    room = size // 4
    if len(value) > room:
        raise ValueError(f"string too long ({len(value)}, maximum length {room})")
    data = _wide_bytes(value)
    _copy_in(address, data if len(value) == room else data + b"\0\0\0\0")
    return value


def _wide_array_get(address, size):
    data = int_to_ptr(address)
    count = 0
    while count < size // 4 and load_i32(data, count * 4):
        count += 1
    return _wide_text(address, count)


def _array_set(address, value, size):
    if not isinstance(value, bytes):
        raise TypeError(f"expected bytes, {type(value).__name__} found")
    end = value.find(0)
    count = len(value) if end < 0 else end
    if count > size:
        raise ValueError(f"bytes too long ({count}, maximum length {size})")
    data = value if count == len(value) else value[:count]
    _copy_in(address, data if count == size else data + b"\0")


def _array_get(address, size):
    data = _bytes_at(address, size)
    end = data.find(0)
    return data if end < 0 else data[:end]


def _text_set(address, value, size):
    if value is None:
        _write(address, 8, 0)
        return None
    if isinstance(value, bytes):
        held = _Held(value)
        _write(address, 8, _octets_address(value))
        return held
    if isinstance(value, int):
        _write(address, 8, value)
        return None
    raise TypeError(f"bytes or integer address expected instead of {type(value).__name__} instance")


def _text_get(address, size):
    return _c_octets(_read(address, 8))


def _wide_pointer(value):
    data = _wide_bytes(value)
    memory = _Memory(len(data) + 4)
    _copy_in(memory.address, data)
    return memory


def _wide_set(address, value, size):
    if value is None:
        _write(address, 8, 0)
        return None
    if isinstance(value, int):
        _write(address, 8, value)
        return None
    if not isinstance(value, str):
        raise TypeError(f"unicode string or integer address expected instead of {type(value).__name__} instance")
    memory = _wide_pointer(value)
    _write(address, 8, memory.address)
    return _Capsule(memory)


def _wide_get(address, size):
    pointer = _read(address, 8)
    return _wide_text(pointer, _wide_length(pointer)) if pointer else None


def _pointer_set(address, value, size):
    if value is None:
        _write(address, 8, 0)
    elif isinstance(value, int):
        _write(address, 8, value)
    else:
        raise TypeError("cannot be converted to pointer")


def _pointer_get(address, size):
    return _read(address, 8) or None


# ---- libffi's descriptions of types ----------------------------------------
# struct { size_t size; unsigned short alignment, type; ffi_type **elements; }

_FFI_FLOAT, _FFI_DOUBLE, _FFI_LONG_DOUBLE, _FFI_STRUCT, _FFI_POINTER, _FFI_COMPLEX = 2, 3, 4, 13, 14, 15


def _describe(block, size, alignment, kind, elements=0):
    _write(block, 8, size)
    _write(block + 8, 2, alignment)
    _write(block + 10, 2, kind)
    _write(block + 16, 8, elements)


def _primitive(size, alignment, kind, element=0):
    memory = _Memory(24 + 16)
    _primitives.append(memory)
    if element:
        _write(memory.address + 24, 8, element)
    _describe(memory.address, size, alignment, kind, memory.address + 24 if element else 0)
    return memory.address


_primitives = []
_ffi_void = _primitive(1, 1, 0)
_ffi_u8, _ffi_s8 = _primitive(1, 1, 5), _primitive(1, 1, 6)
_ffi_u16, _ffi_s16 = _primitive(2, 2, 7), _primitive(2, 2, 8)
_ffi_u32, _ffi_s32 = _primitive(4, 4, 9), _primitive(4, 4, 10)
_ffi_u64, _ffi_s64 = _primitive(8, 8, 11), _primitive(8, 8, 12)
_ffi_float, _ffi_double = _primitive(4, 4, _FFI_FLOAT), _primitive(8, 8, _FFI_DOUBLE)
_ffi_long_double = _ffi_double if _DARWIN else _primitive(16, 16, _FFI_LONG_DOUBLE)
_ffi_pointer = _primitive(8, 8, _FFI_POINTER)

_LONG_DOUBLE = 8 if _DARWIN else 16


class _Format:
    """What a _type_ code means."""

    def __init__(self, code, ffi, functions):
        self.code = code
        self.ffi = ffi
        self.size = _read(ffi, 8)
        self.align = _read(ffi + 8, 2)
        self.set, self.get = functions[0], functions[1]
        self.set_swapped, self.get_swapped = functions[2:] if len(functions) > 2 else (None, None)


_formats = {}


def _add_formats():
    integers = {}
    for size, unsigned, plain in ((1, _ffi_u8, _ffi_s8), (2, _ffi_u16, _ffi_s16),
                                  (4, _ffi_u32, _ffi_s32), (8, _ffi_u64, _ffi_s64)):
        integers[size] = (unsigned, _make_integer(size, False)), (plain, _make_integer(size, True))
    for code, size in (("b", 1), ("h", 2), ("i", 4), ("l", 8), ("q", 8)):
        unsigned, plain = integers[size]
        _formats[code] = _Format(code, plain[0], plain[1])
        _formats[code.upper()] = _Format(code.upper(), unsigned[0], unsigned[1])
    for code, ffi, functions in (
        ("d", _ffi_double, (_d_set, _d_get, _d_set_swapped, _d_get_swapped)),
        ("g", _ffi_long_double, (_long_double_set, _long_double_get)),
        ("f", _ffi_float, (_f_set, _f_get, _f_set_swapped, _f_get_swapped)),
        ("Zd", _primitive(16, 8, _FFI_COMPLEX, _ffi_double),
         _pair(_d_set, _d_get, 8) + _pair(_d_set_swapped, _d_get_swapped, 8)),
        ("Zf", _primitive(8, 4, _FFI_COMPLEX, _ffi_float),
         _pair(_f_set, _f_get, 4) + _pair(_f_set_swapped, _f_get_swapped, 4)),
        ("Zg", _primitive(2 * _LONG_DOUBLE, _LONG_DOUBLE, _FFI_COMPLEX, _ffi_long_double),
         _pair(_long_double_set, _long_double_get, _LONG_DOUBLE)),
        ("v", _ffi_s16, (_v_set, _v_get)),
        ("c", _ffi_s8, (_char_set, _char_get)),
        ("u", _ffi_s32, (_wchar_set, _wchar_get)),
        ("P", _ffi_pointer, (_pointer_set, _pointer_get)),
        ("z", _ffi_pointer, (_text_set, _text_get)),
        ("Z", _ffi_pointer, (_wide_set, _wide_get)),
        ("O", _ffi_pointer, (_object_set, _object_get)),
        ("?", _ffi_u8, (_bool_set, _bool_get)),
    ):
        _formats[code] = _Format(code, ffi, functions)


_add_formats()
_SIMPLE_CODES = "cbBhHiIlLdfuzZqQPOv?g"
_PEP3118_CODES = {"l": "q", "L": "Q"}


# ---- what a C type knows ---------------------------------------------------

class _Info:
    """StgInfo."""
    __slots__ = ("type", "size", "align", "length", "ffi", "proto", "set", "get", "param", "argtypes",
                 "converters", "restype", "checker", "flags", "pointer_type", "final", "format", "shape",
                 "elements", "keep", "_format_memory", "_shape_memory")

    def __init__(self, type_):
        self.type = type_
        self.size = self.align = self.length = 0
        self.ffi = 0
        self.proto = self.set = self.get = self.param = None
        self.argtypes = self.converters = self.checker = None
        self.restype = _UNSET
        self.flags = 0
        self.pointer_type = None
        self.final = False
        self.format = None
        self.shape = ()
        self.elements = ()
        self.keep = None
        self._format_memory = self._shape_memory = None

    def format_address(self):
        if self._format_memory is None:
            data = (self.format or "B").encode() + b"\0"
            self._format_memory = _Memory(len(data))
            _copy_in(self._format_memory.address, data)
        return self._format_memory.address

    def shape_address(self):
        if self._shape_memory is None:
            self._shape_memory = _Memory(8 * len(self.shape))
            for i, length in enumerate(self.shape):
                _write(self._shape_memory.address + 8 * i, 8, length)
        return self._shape_memory.address


def _info_of(type_):
    """The information of a class itself, not of a base; or None."""
    if not isinstance(type_, CType_Type):
        return None
    info = getattr(type_, "_pcc_info_", None)
    return info if info is not None and info.type is type_ else None


def _new_info(type_):
    if _info_of(type_) is not None:
        raise SystemError(f"'{type_.__name__}': StgInfo is already initialized")
    info = _Info(type_)
    type.__setattr__(type_, "_pcc_info_", info)
    return info


def _full_name(kind):
    module = kind.__module__
    return kind.__qualname__ if module in ("builtins", "__main__") else module + "." + kind.__qualname__


def _is_simple_instance(type_):
    """Whether a value of the type stays an object: a subclass of c_int does."""
    return isinstance(type_, PyCSimpleType) and type_.__base__ is not _SimpleCData


def _concrete(type_, message="abstract class"):
    info = _info_of(type_)
    if info is None:
        raise TypeError(message)
    return info


class CArgObject:
    """A value on its way to a function's parameter."""
    __slots__ = ("_tag", "_ffi", "_memory", "_address", "_obj", "_hold")

    def __new__(cls, *args, **kwds):
        raise TypeError("cannot create '_ctypes.CArgObject' instances")

    def __repr__(self):
        tag, address = self._tag, self._address
        if tag in ("b", "B"):
            return f"<cparam '{tag}' ({_signed_at(address, 1)})>"
        if tag in ("h", "H"):
            return f"<cparam '{tag}' ({_signed_at(address, 2)})>"
        if tag in ("i", "I"):
            return f"<cparam '{tag}' ({_signed_at(address, 4)})>"
        if tag in ("l", "L", "q", "Q"):
            return f"<cparam '{tag}' ({_signed_at(address, 8)})>"
        if tag == "d":
            return f"<cparam 'd' ({_d_get(address, 8)!r})>"
        if tag == "f":
            return f"<cparam 'f' ({_f_get(address, 4)!r})>"
        if tag == "c":
            code = _read(address, 1)
            if 32 <= code < 127 and code != 92 and code != 39:
                return f"<cparam 'c' ('{chr(code)}')>"
            return f"<cparam 'c' ('\\x{code:02x}')>"
        if tag in ("z", "Z", "P"):
            return f"<cparam '{tag}' ({_read(address, 8):#x})>"
        return f"<cparam '{tag}' at {id(self):#x}>"


CArgObject.__module__ = "_ctypes"


def _signed_at(address, size):
    value = _read(address, size)
    return value - (1 << size * 8) if value >> size * 8 - 1 else value


def _new_argument(tag, ffi, value=None, obj=None):
    """A parameter; ``value`` is a pointer's, or its bytes are set later."""
    argument = object.__new__(CArgObject)
    argument._tag, argument._ffi = tag, ffi
    argument._memory = _Memory(32)
    argument._address = argument._memory.address
    argument._obj = obj
    argument._hold = None
    if value is not None:
        _write(argument._address, 8, value)
    return argument


CArgObject_obj = CArgObject._obj


def _set_argument(tag, format, value, size):
    argument = _new_argument(tag, format.ffi)
    _keep_in_argument(argument, format.set(argument._address, value, size))
    return argument


def _keep_in_argument(argument, keep):
    if type(keep) is _Held:
        argument._hold = keep
        keep = keep.value
    argument._obj = keep


# ---- the metaclasses -------------------------------------------------------

class CType_Type(type):
    def __sizeof__(cls):
        info = _info_of(cls)
        size = type.__sizeof__(cls)
        if info is not None:
            size += len(info.format or "") + 1 + 8 * len(info.shape) + 8 * (len(info.elements) + 1)
        return size

    @property
    def __pointer_type__(cls):
        info = _info_of(cls)
        if info is None:
            raise TypeError(f"{cls!r} must have storage info")
        if info.pointer_type is None:
            raise AttributeError(f"{cls!r} has no attribute '__pointer_type__'")
        return info.pointer_type

    @__pointer_type__.setter
    def __pointer_type__(cls, value):
        info = _info_of(cls)
        if info is None:
            raise TypeError(f"{cls!r} must have storage info")
        info.pointer_type = value

    @__pointer_type__.deleter
    def __pointer_type__(cls):
        cls.__pointer_type__ = None

    def __mul__(cls, length):
        return _repeat(cls, length)

    def __rmul__(cls, length):
        return _repeat(cls, length)


def _repeat(cls, length):
    if not hasattr(type(length), "__index__"):
        raise TypeError(f"can't multiply sequence by non-int of type '{type(length).__name__}'")
    length = _index(length)
    if length > 0x7FFFFFFFFFFFFFFF or length < -0x8000000000000000:
        raise OverflowError("cannot fit 'int' into an index-sized integer")
    if length < 0:
        raise ValueError(f"Array length must be >= 0, not {length}")
    return _array_type(cls, length)


_array_types = {}


def _array_type(itemtype, length):
    key = itemtype, length
    known = _array_types.get(key)
    result = known() if known is not None else None
    if result is None:
        # Like any new class, the type belongs to the module that asks for it.
        depth = 2
        while (module := _sys._getframemodulename(depth)) == __name__:
            depth += 1
        result = PyCArrayType(f"{itemtype.__name__}_Array_{length}", (Array,),
                              {"_length_": length, "_type_": itemtype, "__module__": module})
        known = _array_types.get(key)  # The class body's hooks may have made one.
        other = known() if known is not None else None
        if other is not None:
            return other
        _array_types[key] = _weakref.ref(result)
    return result


def _from_param(type_, value):
    if isinstance(value, type_):
        return value
    if type(value) is CArgObject:
        info, obj = _info_of(type_), value._obj
        if info is not None and obj is not None and info.proto is not None and isinstance(obj, info.proto):
            return value
        name = type(obj).__name__ if obj is not None else "???"
        raise TypeError(f"expected {type_.__name__} instance instead of pointer to {name}")
    parameter = getattr(value, "_as_parameter_", _UNSET)
    if parameter is not _UNSET:
        return _from_param(type_, parameter)
    raise TypeError(f"expected {type_.__name__} instance instead of {type(value).__name__}")


def _at_address(type_, address):
    """An object over memory that something else keeps."""
    _sys.audit("ctypes.cdata", address)
    info = _concrete(type_)
    info.final = True
    return _new_data(type_, info, address)


def _new_data(type_, info, address):
    data = object.__new__(type_)
    data._pcc_address = address
    data._pcc_size = info.size
    data._pcc_length = info.length
    data._pcc_index = 0
    data._pcc_base = data._pcc_objects = data._pcc_memory = data._pcc_holds = None
    if isinstance(type_, PyCFuncPtrType):
        data._pcc_callable = data._pcc_errcheck = data._pcc_checker = None
        data._pcc_restype = _UNSET
        data._pcc_argtypes = data._pcc_converters = data._pcc_paramflags = None
    return data


def _new_owner(type_, info):
    """An object with memory of its own."""
    info.final = True
    memory = _Memory(info.size)
    data = _new_data(type_, info, memory.address)
    data._pcc_memory = memory
    return data


def _from_base(type_, base, index, address):
    info = _concrete(type_)
    if base is None:
        data = _new_owner(type_, info)
        memcpy(int_to_ptr(data._pcc_address), int_to_ptr(address), info.size)
    else:
        info.final = True
        data = _new_data(type_, info, address)
        data._pcc_base = base
    data._pcc_index = index
    return data


class _CDataType(CType_Type):
    """The methods that every C type has."""

    def from_param(cls, value, /):
        """Convert a Python object into a function call parameter."""
        return _from_param(cls, value)

    def from_address(cls, value, /):
        """C.from_address(integer) -> C instance

Access a C instance at the specified address."""
        if not isinstance(value, int):
            raise TypeError("integer expected")
        return _at_address(cls, _address_of_integer(value))

    def from_buffer(cls, obj, offset=0, /):
        """C.from_buffer(object, offset=0) -> C instance

Create a C instance from a writeable buffer."""
        info = _concrete(cls)
        view = memoryview(obj)
        if view.readonly:
            raise TypeError("underlying buffer is not writable")
        if not view.c_contiguous:
            raise TypeError("underlying buffer is not C contiguous")
        _check_room(info, view.nbytes, offset)
        address = _view_address(view)
        _sys.audit("ctypes.cdata/buffer", address, view.nbytes, offset)
        result = _at_address(cls, address + offset)
        _keep_reference(result, -1, view)
        return result

    def from_buffer_copy(cls, buffer, offset=0, /):
        """C.from_buffer_copy(object, offset=0) -> C instance

Create a C instance from a readable buffer."""
        data = _octets(buffer)
        info = _concrete(cls)
        _check_room(info, len(data), offset)
        _sys.audit("ctypes.cdata/buffer", _octets_address(data), len(data), offset)
        result = _new_owner(cls, info)
        _copy_in(result._pcc_address, data[offset:offset + info.size])
        return result

    def in_dll(cls, dll, name, /):
        """C.in_dll(dll, name) -> C instance

Access a C instance in a dll."""
        _sys.audit("ctypes.dlsym", dll, name)
        address = _symbol(_handle_of(dll), name, ValueError, "symbol '%s' not found")
        return _at_address(cls, address)


def _check_room(info, size, offset):
    if offset < 0:
        raise ValueError("offset cannot be negative")
    if info.size > size - offset:
        raise ValueError(f"Buffer size too small ({size} instead of at least {info.size + offset} bytes)")


_get_buffer = extern("PyObject_GetBuffer", (c_obj, c_rawptr, c_int64), c_int64)
_release_buffer = extern("PyBuffer_Release", (c_rawptr,), c_void)


def _view_address(view):
    """Where a memoryview's items are; the view keeps them there."""
    request = _Memory(80)  # one Py_buffer
    _get_buffer(view, int_to_ptr(request.address), 0)
    if _error_pending():
        raise
    address = _read(request.address, 8)
    _release_buffer(int_to_ptr(request.address))
    return address


def _handle_of(dll):
    handle = dll._handle
    if not isinstance(handle, int):
        raise TypeError("the _handle attribute of the second argument must be an integer")
    if handle > _WORD or handle < -0x8000000000000000:
        raise ValueError("could not convert the _handle attribute to a pointer")
    return handle & _WORD


def _machine(address):
    """An unsigned address as the i64 that calls take."""
    return address - 0x10000000000000000 if address >= 0x8000000000000000 else address


# -- structures and unions --

def _struct_param(self):
    info = type(self)._pcc_info_
    if self._pcc_size > 8:
        memory = _Memory(self._pcc_size)
        memmove(int_to_ptr(memory.address), int_to_ptr(self._pcc_address), self._pcc_size)
        argument = _new_argument("V", info.ffi)
        argument._memory = memory
        argument._address = memory.address
        argument._obj = _StructParam(self)
    else:
        argument = _new_argument("V", info.ffi)
        memmove(int_to_ptr(argument._address), int_to_ptr(self._pcc_address), self._pcc_size)
        argument._obj = self
    return argument


class _StructParam:
    """Keeps the structure whose copy is passed."""
    __slots__ = ("keep",)

    def __init__(self, keep):
        self.keep = keep


_StructParam.__name__ = _StructParam.__qualname__ = "StructParam_Type"


class _StructUnionType(_CDataType):
    def __init__(cls, name, bases, namespace, /, **kwds):
        if _CData in bases or "_abstract_" in cls.__dict__:
            return
        info = _new_info(cls)
        info.format = "B"
        info.param = _struct_param
        if "_fields_" in cls.__dict__:
            cls._fields_ = cls.__dict__["_fields_"]
            return
        base = _info_of(cls.__base__)
        if base is not None:
            for name in ("size", "align", "length", "proto", "set", "get", "param", "flags", "format", "shape",
                         "elements", "ffi", "keep"):
                setattr(info, name, getattr(base, name))
            base.final = True

    def __setattr__(cls, name, value):
        if name == "_fields_":
            _set_fields(cls, value)
        type.__setattr__(cls, name, value)


class PyCStructType(_StructUnionType):
    """metatype for the CData Objects"""


class UnionType(_StructUnionType):
    """metatype for the Union Objects"""


def _set_fields(cls, fields):
    info = _concrete(cls, "ctypes state is not initialized")
    base = _info_of(cls.__base__)
    if info.final:
        raise AttributeError("_fields_ is final")
    from ctypes._layout import get_layout
    layout = get_layout(cls, fields, is_struct=isinstance(cls, PyCStructType),
                        base=cls.__base__ if base is not None else None)
    align, size = _index(layout.align), _index(layout.size)
    if align < 0:
        raise ValueError("align must be a non-negative integer")
    if size < 0:
        raise ValueError("size must be a non-negative integer")
    info.format = layout.format_spec
    layout_fields = tuple(layout.fields)
    elements = list(base.elements) if base is not None else []
    first = len(elements) if base is None else base.length
    arrays = False
    for i, field in enumerate(layout_fields):
        if not isinstance(field, CField):
            raise TypeError("fields must be of type CField, got " + _full_name(type(field)))
        if field._index != i:
            raise ValueError(f"field {field.name!r} index mismatch (expected {i}, got {field._index})")
        proto = field.type
        if isinstance(proto, PyCArrayType):
            arrays = True
        item = _info_of(proto)
        elements.append(item.ffi)
        if item.flags & (_IS_POINTER | _HAS_POINTER):
            info.flags |= _HAS_POINTER
        item.final = True
        type.__setattr__(cls, field.name, field)
    keep = [field.type for field in layout_fields]
    if arrays and size <= _MAX_REGISTER_STRUCT:
        # Passed in registers: libffi must see what the arrays hold.
        for i, field in enumerate(layout_fields):
            if isinstance(field.type, PyCArrayType):
                array = _info_of(field.type)
                item = _info_of(array.proto)
                block = _struct_description(
                    array.length * _read(item.ffi, 8), _read(item.ffi + 8, 2), [item.ffi] * array.length)
                keep.append(block)
                elements[first + i] = block.address
    info.elements = tuple(elements)
    block = _struct_description(size, align, elements)
    info.ffi = block.address
    info.keep = block, keep, base
    info.size, info.align, info.length = size, align, first + len(layout_fields)
    if info.final:
        raise AttributeError("Structure or union cannot contain itself")
    info.final = True
    _add_anonymous_fields(cls)


def _struct_description(size, align, elements):
    block = _Memory(24 + 8 * (len(elements) + 1))
    _describe(block.address, size, align, _FFI_STRUCT, block.address + 24)
    for i, element in enumerate(elements):
        _write(block.address + 24 + 8 * i, 8, element)
    return block


def _add_anonymous_fields(cls):
    names = getattr(cls, "_anonymous_", _UNSET)
    if names is _UNSET:
        return
    try:
        names = list(names)
    except TypeError:
        raise TypeError("_anonymous_ must be a sequence") from None
    for name in names:
        field = getattr(cls, name)
        if type(field) is not CField:
            raise AttributeError(f"'{name}' is specified in _anonymous_ but not in _fields_")
        field._anonymous = True
        _copy_fields(cls, field, field._index, field.byte_offset)


def _copy_fields(cls, field, index, offset):
    """The fields of an anonymous member as fields of ``cls``."""
    for item in field.type._fields_:
        inner = getattr(field.type, item[0])
        if type(inner) is not CField:
            raise TypeError("unexpected type")
        if inner._anonymous:
            _copy_fields(cls, inner, index + inner._index, offset + inner.byte_offset)
            continue
        copy = object.__new__(CField)
        copy._name, copy._type, copy._byte_size = inner._name, inner._type, inner._byte_size
        copy._byte_offset = inner._byte_offset + offset
        copy._bit_size, copy._bit_offset = inner._bit_size, inner._bit_offset
        copy._index = inner._index + index
        copy._get, copy._set, copy._anonymous = inner._get, inner._set, False
        setattr(cls, item[0], copy)


# -- pointers --

def _pointer_param(self):
    return _new_argument("P", _ffi_pointer, _read(self._pcc_address, 8), self)


def _shape_format(shape, prefix, suffix):
    return prefix + ("(" + ",".join(map(str, shape)) + ")" if shape else "") + suffix


def _set_pointed(cls, info, proto):
    if not isinstance(proto, type):
        raise TypeError("_type_ must be a type")
    item = _info_of(proto)
    if item is None:
        raise TypeError(f"{proto!r} must have storage info")
    info.proto = proto
    if item.pointer_type is None:
        item.pointer_type = cls
    info.format = _shape_format(item.shape, "&", item.format or "B")
    info._format_memory = None


class PyCPointerType(_CDataType):
    """metatype for the Pointer Objects"""

    def __init__(cls, name, bases, namespace, /, **kwds):
        if _CData in bases:
            return
        info = _new_info(cls)
        info.size = info.align = 8
        info.length = 1
        info.ffi = _ffi_pointer
        info.param = _pointer_param
        info.flags |= _IS_POINTER
        if "_type_" in cls.__dict__:
            _set_pointed(cls, info, cls.__dict__["_type_"])

    def from_param(cls, value, /):
        """Convert a Python object into a function call parameter."""
        if value is None:
            return value
        info = _concrete(cls)
        if info.proto is None:
            raise TypeError("cannot convert argument: POINTER _type_ type is not set")
        if isinstance(value, info.proto):
            if not isinstance(value, _CData):
                raise TypeError("expected CData instance")
            return _new_argument("P", _ffi_pointer, value._pcc_address, value)
        if isinstance(value, (_Pointer, Array)) and issubclass(_info_of(type(value)).proto, info.proto):
            return value
        return _from_param(cls, value)

    def set_type(cls, type, /):
        _set_pointed(cls, _concrete(cls), type)
        cls._type_ = type


# -- arrays --

def _array_param(self):
    return _new_argument("P", _ffi_pointer, self._pcc_address, self)


class PyCArrayType(_CDataType):
    """metatype for the Array Objects"""

    def __init__(cls, name, bases, namespace, /, **kwds):
        if _CData in bases:
            return
        length = getattr(cls, "_length_", _UNSET)
        if length is _UNSET:
            raise AttributeError("class must define a '_length_' attribute")
        if not isinstance(length, int):
            raise TypeError("The '_length_' attribute must be an integer")
        if length < 0:
            raise ValueError("The '_length_' attribute must not be negative")
        if length > 0x7FFFFFFFFFFFFFFF:
            raise OverflowError("The '_length_' attribute is too large")
        proto = getattr(cls, "_type_", _UNSET)
        if proto is _UNSET:
            raise AttributeError("class must define a '_type_' attribute")
        info = _new_info(cls)
        item = _info_of(proto)
        if item is None:
            raise TypeError("_type_ must have storage info")
        if item.size * length > 0x7FFFFFFFFFFFFFFF:
            raise OverflowError("array too large")
        info.format = item.format
        info.shape = (length,) + item.shape
        if item.flags & (_IS_POINTER | _HAS_POINTER):
            info.flags |= _HAS_POINTER
        info.size, info.align, info.length = item.size * length, item.align, length
        info.proto = proto
        info.param = _array_param
        info.ffi = _ffi_pointer
        if item.get is _char_get:
            type.__setattr__(cls, "raw", _char_raw)
            type.__setattr__(cls, "value", _char_value)
        elif item.get is _wchar_get:
            type.__setattr__(cls, "value", _wchar_value)


def _get_raw(self):
    return _bytes_at(self._pcc_address, self._pcc_size)


def _set_raw(self, value):
    data = _octets(value)
    if len(data) > self._pcc_size:
        raise ValueError("byte string too long")
    _copy_in(self._pcc_address, data)


def _get_text(self):
    return _array_get(self._pcc_address, self._pcc_size)


def _set_text(self, value):
    if not isinstance(value, bytes):
        raise TypeError(f"bytes expected instead of {type(value).__name__} instance")
    if len(value) > self._pcc_size:
        raise ValueError("byte string too long")
    _copy_in(self._pcc_address, value if len(value) == self._pcc_size else value + b"\0")


def _get_wide(self):
    return _wide_array_get(self._pcc_address, self._pcc_size)


def _set_wide(self, value):
    if not isinstance(value, str):
        raise TypeError(f"unicode string expected instead of {type(value).__name__} instance")
    room = self._pcc_size // 4
    if len(value) > room:
        raise ValueError("string too long")
    data = _wide_bytes(value)
    _copy_in(self._pcc_address, data if len(value) == room else data + b"\0\0\0\0")


def _no_delete(self):
    raise TypeError("can't delete attribute")


_char_raw = property(_get_raw, _set_raw, None, "value")
_char_value = property(_get_text, _set_text, _no_delete, "string value")
_wchar_value = property(_get_wide, _set_wide, _no_delete, "string value")


# -- simple types --

def _simple_param(self):
    info = type(self)._pcc_info_
    format = _formats[info.proto]
    argument = _new_argument(format.code, format.ffi, None, self)
    memcpy(int_to_ptr(argument._address), int_to_ptr(self._pcc_address), info.size)
    return argument


def _points_to(value, get):
    """Whether an array, a pointer or a byref() leads to that simple type."""
    if isinstance(value, (Array, _Pointer)):
        info = _info_of(type(value))
        info = _info_of(info.proto) if info is not None and info.proto is not None else None
    elif type(value) is CArgObject:
        info = _info_of(type(value._obj))
    else:
        return False
    return info is not None and info.get is get


def _text_from_param(cls, value, name, kind, format, get):
    if value is None:
        return None
    if isinstance(value, kind):
        return _set_argument(format, _formats[format], value, 0)
    if isinstance(value, cls) or _points_to(value, get):
        return value
    parameter = getattr(value, "_as_parameter_", _UNSET)
    if parameter is not _UNSET:
        return _text_from_param(cls, parameter, name, kind, format, get)
    raise TypeError(f"'{type(value).__name__}' object cannot be interpreted as ctypes.{name}")


def _c_char_p_from_param(cls, value, /):
    return _text_from_param(cls, value, "c_char_p", bytes, "z", _char_get)


def _c_wchar_p_from_param(cls, value, /):
    return _text_from_param(cls, value, "c_wchar_p", str, "Z", _wchar_get)


def _c_void_p_from_param(cls, value, /):
    if value is None:
        return None
    if isinstance(value, int):
        return _set_argument("P", _formats["P"], value, 8)
    if isinstance(value, bytes):
        return _set_argument("z", _formats["z"], value, 0)
    if isinstance(value, str):
        return _set_argument("Z", _formats["Z"], value, 0)
    if isinstance(value, (cls, Array, _Pointer)):
        return value
    if type(value) is CArgObject and value._tag == "P":
        return value
    if isinstance(value, CFuncPtr):
        return _new_argument("P", _ffi_pointer, _read(value._pcc_address, 8), value)
    info = _info_of(type(value))
    if info is not None and isinstance(info.proto, str) and info.proto[0] in "zZ":
        return _new_argument("Z", _ffi_pointer, _read(value._pcc_address, 8), value)
    parameter = getattr(value, "_as_parameter_", _UNSET)
    if parameter is not _UNSET:
        return _c_void_p_from_param(cls, parameter)
    raise TypeError(f"'{type(value).__name__}' object cannot be interpreted as ctypes.c_void_p")


class PyCSimpleType(_CDataType):
    """metatype for the PyCSimpleType Objects"""

    def __init__(cls, name, bases, namespace, /, **kwds):
        if _CData in bases:
            return
        proto = getattr(cls, "_type_", _UNSET)
        if proto is _UNSET:
            raise AttributeError("class must define a '_type_' attribute")
        if not isinstance(proto, str):
            raise TypeError("class must define a '_type_' string attribute")
        format = _formats.get(proto)
        if format is None:
            raise AttributeError(
                "class must define a '_type_' attribute which must be\n"
                f"one of these characters: '{_SIMPLE_CODES}',\nor one of these strings: 'Zf', 'Zd', 'Zg'.")
        info = _new_info(cls)
        info.ffi, info.align, info.size = format.ffi, format.align, format.size
        info.set, info.get = format.set, format.get
        info.format = "<" + _PEP3118_CODES.get(proto, proto)
        info.param = _simple_param
        info.proto = proto
        if cls.__base__ is _SimpleCData:
            method = {"z": _c_char_p_from_param, "Z": _c_wchar_p_from_param, "P": _c_void_p_from_param}.get(proto)
            if method is not None:
                type.__setattr__(cls, "from_param", classmethod(method))
            if proto in ("z", "Z", "P", "O") or proto[0] == "Z":
                if proto[0] != "Z" or proto == "Z":
                    info.flags |= _IS_POINTER
        if type(cls) is PyCSimpleType and format.set_swapped is not None:
            swapped = type.__new__(PyCSimpleType, name + "_be", bases, dict(namespace))
            other = _new_info(swapped)
            other.ffi, other.align, other.size = format.ffi, format.align, format.size
            other.set, other.get = format.set_swapped, format.get_swapped
            other.proto = proto
            type.__setattr__(cls, "__ctype_be__", swapped)
            type.__setattr__(cls, "__ctype_le__", cls)
            type.__setattr__(swapped, "__ctype_le__", cls)
            type.__setattr__(swapped, "__ctype_be__", swapped)
            other.format = ">" + info.format[1:]

    def from_param(cls, value, /):
        """Convert a Python object into a function call parameter."""
        if isinstance(value, cls):
            return value
        info = _concrete(cls)
        format = _formats[info.proto]
        try:
            return _set_argument(format.code, format, value, info.size)
        except Exception as error:
            parameter = getattr(value, "_as_parameter_", _UNSET)
            if parameter is _UNSET:
                raise
        return cls.from_param(parameter)


# -- function pointers --

def _converters(argtypes):
    try:
        types = tuple(argtypes)
    except TypeError:
        raise TypeError("_argtypes_ must be a sequence of types") from None
    if len(types) > CTYPES_MAX_ARGCOUNT:
        raise ArgumentError(
            f"_argtypes_ has too many arguments ({len(types)}), maximum is {CTYPES_MAX_ARGCOUNT}")
    result = []
    for i, item in enumerate(types):
        converter = getattr(item, "from_param", None)
        if converter is None:
            raise TypeError(f"item {i + 1} in _argtypes_ has no from_param method")
        result.append(converter)
    return tuple(result)


class PyCFuncPtrType(_CDataType):
    """metatype for C function pointers"""

    def __init__(cls, name, bases, namespace, /, **kwds):
        if _CData in bases:
            return
        info = _new_info(cls)
        info.param = _pointer_param
        info.format = "X{}"
        info.size = info.align = 8
        info.length = 1
        info.ffi = _ffi_pointer
        names = cls.__dict__
        flags = names.get("_flags_")
        if not isinstance(flags, int):
            raise TypeError("class must define _flags_ which must be an integer")
        info.flags = flags & 0xFFFFFFFF | _IS_POINTER
        if "_argtypes_" in names:
            info.converters = _converters(names["_argtypes_"])
            info.argtypes = names["_argtypes_"]
        if "_restype_" in names:
            restype = names["_restype_"]
            if restype is not None and _info_of(restype) is None and not callable(restype):
                raise TypeError("_restype_ must be a type, a callable, or None")
            info.restype = restype
            info.checker = getattr(restype, "_check_retval_", None)


# ---- keeping objects alive -------------------------------------------------

def _container(data):
    """The object that owns the memory, with its table of kept objects."""
    while data._pcc_base is not None:
        data = data._pcc_base
    if data._pcc_objects is None and data._pcc_length:
        data._pcc_objects = {}
    return data


def _keep_reference(data, index, keep):
    if keep is None:
        return
    hold = None
    if type(keep) is _Held:
        hold, keep = keep, keep.value
    root = _container(data)
    if type(root._pcc_objects) is not dict:
        root._pcc_objects = keep
        root._pcc_holds = hold
        return
    key = f"{index & 0xFFFFFFFF:x}"
    while data._pcc_base is not None:
        key += f":{data._pcc_index & 0xFFFFFFFF:x}"
        data = data._pcc_base
    if len(key) > 239:
        raise ValueError("ctypes object structure too deep")
    root._pcc_objects[key] = keep
    if hold is not None or root._pcc_holds is not None:
        if root._pcc_holds is None:
            root._pcc_holds = {}
        root._pcc_holds[key] = hold


def _get_value(type_, get, base, index, size, address):
    if get is None:
        info = _info_of(type_)
        if info is not None and info.get is not None and not _is_simple_instance(type_):
            get = info.get
    if get is not None:
        return get(address, size)
    return _from_base(type_, base, index, address)


def _set_value(data, type_, set, value, index, size, address):
    _keep_reference(data, index, _store(type_, set, value, size, address))


def _store(type_, set, value, size, address):
    """Store a value of the type; the object to keep, or None."""
    if set is not None:
        return set(address, value, size)
    if not isinstance(value, _CData):
        info = _info_of(type_)
        if info is not None and info.set is not None:
            return info.set(address, value, size)
        if isinstance(value, tuple):
            error = None
            try:
                value = type_(*value)
            except Exception as e:
                error = e
            if error is not None:
                raise RuntimeError(f"({type_.__name__}) {type(error).__name__}: {error}")
            return _store(type_, None, value, size, address)
        if value is None and isinstance(type_, PyCPointerType):
            _write(address, 8, 0)
            return None
        raise TypeError(f"expected {type_.__name__} instance, got {type(value).__name__}")
    if isinstance(value, type_):
        memmove(int_to_ptr(address), int_to_ptr(value._pcc_address), size)
        return _container(value)._pcc_objects
    if isinstance(type_, PyCPointerType) and isinstance(value, Array):
        if _info_of(type(value)).proto is not _info_of(type_).proto:
            raise TypeError(f"incompatible types, {type(value).__name__} instance instead of {type_.__name__} instance")
        _write(address, 8, value._pcc_address)
        return _container(value)._pcc_objects, value
    raise TypeError(f"incompatible types, {type(value).__name__} instance instead of {type_.__name__} instance")


# ---- the fields of a structure ---------------------------------------------

class CField:
    """Structure/Union member"""
    __module__ = "ctypes"
    __slots__ = ("_name", "_type", "_byte_size", "_byte_offset", "_bit_size", "_bit_offset", "_index",
                 "_get", "_set", "_anonymous")

    def __new__(cls, *, name, type, byte_size, byte_offset, index, _internal_use, bit_size=None, bit_offset=None):
        if not _internal_use:
            raise TypeError(f"cannot create {_full_name(cls)} object")
        byte_size, byte_offset, index = _index(byte_size), _index(byte_offset), _index(index)
        if byte_size < 0:
            raise ValueError(f"byte size of field {name!r} must not be negative, got {byte_size}")
        info = _info_of(type)
        if info is None:
            raise TypeError(f"type of field {name!r} must be a C type")
        if byte_size != info.size:
            raise ValueError(f"byte size of field {name!r} ({byte_size}) does not match type size ({info.size})")
        width = low = 0
        if bit_size is not None:
            kind = _read(info.ffi + 10, 2)
            if not 5 <= kind <= 12 or info.get is _char_get or info.get is _wchar_get:
                raise TypeError("bit fields not allowed for type " + type.__name__)
            if byte_size > 100:
                raise ValueError(f"bit field {name!r} size too large, got {byte_size}")
            width = _index(bit_size)
            if not 0 < width <= 255:
                raise ValueError(f"bit size of field {name!r} out of range, got {width}")
            low = _index(bit_offset)
            if not 0 <= low <= 255:
                raise ValueError(f"bit offset of field {name!r} out of range, got {low}")
            if width + low > byte_size * 8:
                raise ValueError(f"bit field {name!r} overflows its type ({low} + {width} > {byte_size * 8})")
        elif bit_offset is not None:
            raise ValueError(f"field {name!r}: bit_offset must be specified if bit_size is")
        if not isinstance(name, str):
            raise TypeError(f"CField() argument 'name' must be str, not {name.__class__.__name__}")
        self = object.__new__(cls)
        self._name, self._type, self._index = name, type, index
        self._byte_size, self._byte_offset = byte_size, byte_offset
        self._bit_size, self._bit_offset = width, low
        self._anonymous = False
        self._get = self._set = None
        if isinstance(type, PyCArrayType) and info.proto is not None:
            # An array of characters reads and sets as a string.
            item = _info_of(info.proto)
            if item.get is _char_get:
                self._get, self._set = _array_get, _array_set
            elif item.get is _wchar_get:
                self._get, self._set = _wide_array_get, _wide_array_set
        return self

    @property
    def size(self):
        """size in bytes of this field. For bitfields, this is a legacy packed value; use byte_size instead"""
        return self._bit_size << 16 | self._bit_offset if self._bit_size else self._byte_size

    @property
    def bit_size(self):
        """size of this field in bits"""
        return self._bit_size or self._byte_size * 8

    @property
    def is_bitfield(self):
        """true if this is a bitfield"""
        return self._bit_size != 0

    @property
    def is_anonymous(self):
        """true if this field is anonymous"""
        return self._anonymous

    @property
    def name(self):
        """name of this field"""
        return self._name

    @property
    def type(self):
        """type of this field"""
        return self._type

    @property
    def offset(self):
        """offset in bytes of this field (same as byte_offset)"""
        return self._byte_offset

    @property
    def byte_offset(self):
        """offset in bytes of this field. For bitfields: excludes bit_offset."""
        return self._byte_offset

    @property
    def byte_size(self):
        """size of this field in bytes"""
        return self._byte_size

    @property
    def bit_offset(self):
        """additional offset in bits (relative to byte_offset); zero for non-bitfields"""
        return self._bit_offset

    def __get__(self, instance, owner=None, /):
        if instance is None:
            return self
        if not isinstance(instance, _CData):
            raise TypeError("not a ctype instance")
        size = self._bit_size << 16 | self._bit_offset if self._bit_size else self._byte_size
        return _get_value(self._type, self._get, instance, self._index, size,
                          instance._pcc_address + self._byte_offset)

    def __set__(self, instance, value, /):
        if not isinstance(instance, _CData):
            raise TypeError("not a ctype instance")
        size = self._bit_size << 16 | self._bit_offset if self._bit_size else self._byte_size
        _set_value(instance, self._type, self._set, value, self._index, size,
                   instance._pcc_address + self._byte_offset)

    def __delete__(self, instance, /):
        raise TypeError("can't delete attribute")

    def __repr__(self):
        head = f"<{_full_name(type(self))} {self._name!r} type={self._type.__name__}, ofs={self._byte_offset}, "
        if self._bit_size:
            return head + f"bit_size={self._bit_size}, bit_offset={self._bit_offset}>"
        return head + f"size={self._byte_size}>"


# ---- the data --------------------------------------------------------------

class _CData:
    """XXX to be provided"""
    __slots__ = ("__weakref__", "_pcc_address", "_pcc_size", "_pcc_length", "_pcc_index", "_pcc_base",
                 "_pcc_objects", "_pcc_memory", "_pcc_holds")

    def __hash__(self):
        raise TypeError("unhashable type")

    def __new__(cls, /, *args, **kwds):
        return _new_owner(cls, _concrete(cls))

    @property
    def _b_base_(self):
        """the base object"""
        return self._pcc_base

    @property
    def _b_needsfree_(self):
        """whether the object owns the memory or not"""
        return 1 if self._pcc_memory is not None else 0

    @property
    def _objects(self):
        """internal objects tree (NEVER CHANGE THIS OBJECT!)"""
        return self._pcc_objects

    def __ctypes_from_outparam__(self, /):
        """default __ctypes_from_outparam__ method returns self."""
        return self

    def __reduce__(self, /):
        if type(self)._pcc_info_.flags & (_IS_POINTER | _HAS_POINTER):
            raise ValueError("ctypes objects containing pointers cannot be pickled")
        return _unpickle, (type(self), (self.__dict__, _bytes_at(self._pcc_address, self._pcc_size)))

    def __setstate__(self, state, data, /):
        _copy_in(self._pcc_address, data[:self._pcc_size])
        names = self.__dict__
        if not isinstance(names, dict):
            raise TypeError(f"{type(self).__name__}.__dict__ must be a dictionary, not {type(names).__name__}")
        names.update(state)

    def __buffer__(self, flags, /):
        info = type(self)._pcc_info_
        item = type(self)
        while isinstance(item, PyCArrayType):
            item = item._pcc_info_.proto
        result = _view_of_items(
            self, int_to_ptr(self._pcc_address), int_to_ptr(info.format_address()), _info_of(item).size, 0,
            len(info.shape), int_to_ptr(info.shape_address()))
        if _error_pending():
            raise
        return result


def _unpickle(type_, state, /):
    data = type_.__new__(type_)
    data.__setstate__(*state)
    return data


class _SimpleCData(_CData, metaclass=PyCSimpleType):
    """This non-public class is the base class of all fundamental ctypes data types.
It contains the common attributes of the fundamental ctypes data types.
_SimpleCData is a subclass of _CData, so it inherits their methods and attributes."""

    __slots__ = ()

    def __init__(self, /, *args):
        if args:
            if len(args) > 1:
                raise TypeError(f"__init__ expected at most 1 argument, got {len(args)}")
            _set_simple(self, args[0])

    @property
    def value(self):
        """current value"""
        info = type(self)._pcc_info_
        return info.get(self._pcc_address, info.size)

    @value.setter
    def value(self, value):
        _set_simple(self, value)

    @value.deleter
    def value(self):
        raise TypeError("can't delete attribute")

    def __ctypes_from_outparam__(self, /):
        if _is_simple_instance(type(self)):
            return self
        return _SimpleCData.value.__get__(self)

    def __bool__(self):
        info = type(self)._pcc_info_
        return _bytes_at(self._pcc_address, info.size) != bytes(info.size)

    def __repr__(self):
        cls = type(self)
        if cls.__base__ is not _SimpleCData:
            return f"<{cls.__name__} object at {id(self):#x}>"
        return f"{cls.__name__}({_SimpleCData.value.__get__(self)!r})"


def _set_simple(self, value):
    info = type(self)._pcc_info_
    _keep_reference(self, 0, info.set(self._pcc_address, value, info.size))


def _init_fields(self, cls, args, kwds, index):
    """Store positional arguments in the fields of the bases, then of ``cls``."""
    if _info_of(cls.__base__) is not None:
        index = _init_fields(self, cls.__base__, args, kwds, index)
    fields = cls.__dict__.get("_fields_")
    if fields is None:
        return index
    length = _info_of(cls).length
    for i in range(index, min(length, len(args))):
        name = fields[i - index][0]
        if name in kwds:
            raise TypeError(f"duplicate values for field {name!r}")
        setattr(self, name, args[i])
    return length


def _init_structure(self, args, kwds):
    if args and _init_fields(self, type(self), args, kwds, 0) < len(args):
        raise TypeError("too many initializers")
    for name, value in kwds.items():
        setattr(self, name, value)


class Structure(_CData, metaclass=PyCStructType):
    """Structure base class"""
    __slots__ = ()

    def __init__(self, /, *args, **kwds):
        _init_structure(self, args, kwds)


class Union(_CData, metaclass=UnionType):
    """Union base class"""
    __slots__ = ()

    def __init__(self, /, *args, **kwds):
        _init_structure(self, args, kwds)


def _index_or_slice(item):
    return hasattr(type(item), "__index__")


def _position(item):
    value = _index(item)
    if value > 0x7FFFFFFFFFFFFFFF or value < -0x8000000000000000:
        raise IndexError(f"cannot fit '{type(item).__name__}' into an index-sized integer")
    return value


def _slice_of(kind, address, positions, count):
    """Characters as a string; None for other types."""
    info = _info_of(kind)
    if info.get is _char_get:
        if count <= 0:
            return b""
        if positions.step == 1:
            return _bytes_at(address + positions.start, count)
        return b"".join([_bytes_at(address + i, 1) for i in positions])
    if info.get is _wchar_get:
        if count <= 0:
            return ""
        if positions.step == 1:
            return _wide_text(address + 4 * positions.start, count)
        return "".join([_wide_text(address + 4 * i, 1) for i in positions])
    return None


class Array(_CData, metaclass=PyCArrayType):
    """Abstract base class for arrays.

The recommended way to create concrete array types is by multiplying any
ctypes data type with a non-negative integer. Alternatively, you can subclass
this type and define _length_ and _type_ class variables. Array elements can
be read and written using standard subscript and slice accesses for slice
reads, the resulting object is not itself an Array."""
    __slots__ = ()

    def __init__(self, /, *args):
        for i, value in enumerate(args):
            self[i] = value

    def __class_getitem__(cls, item, /):
        """Arrays are generic over the type of their elements"""
        from types import GenericAlias
        return GenericAlias(cls, item)

    def __len__(self):
        return self._pcc_length

    def __getitem__(self, item, /):
        if _index_or_slice(item):
            index = _position(item)
            return _array_item(self, index + self._pcc_length if index < 0 else index)
        if not isinstance(item, slice):
            raise TypeError("indices must be integers")
        positions = range(*item.indices(self._pcc_length))
        text = _slice_of(type(self)._pcc_info_.proto, self._pcc_address, positions, len(positions))
        return [_array_item(self, i) for i in positions] if text is None else text

    def __setitem__(self, item, value, /):
        if _index_or_slice(item):
            index = _position(item)
            _set_array_item(self, index + self._pcc_length if index < 0 else index, value)
            return
        if not isinstance(item, slice):
            raise TypeError("indices must be integer")
        positions = range(*item.indices(self._pcc_length))
        if isinstance(value, dict):
            raise TypeError("dict is not a sequence")
        if len(value) != len(positions):
            raise ValueError("Can only assign sequence of same size")
        for i, position in enumerate(positions):
            _set_array_item(self, position, value[i])

    def __delitem__(self, item, /):
        raise TypeError("Array does not support item deletion")


def _array_item(self, index):
    info = type(self)._pcc_info_
    if not 0 <= index < self._pcc_length:
        raise IndexError("invalid index")
    size = info.size // info.length
    return _get_value(info.proto, None, self, index, size, self._pcc_address + index * size)


def _set_array_item(self, index, value):
    info = type(self)._pcc_info_
    if not 0 <= index < info.length:
        raise IndexError("invalid index")
    size = info.size // info.length
    _set_value(self, info.proto, None, value, index, size, self._pcc_address + index * size)


class _Pointer(_CData, metaclass=PyCPointerType):
    """Private, abstract base class for pointers.

Concrete pointer types are created by calling POINTER() with the type that will be pointed to; this is done automatically by pointer().

If a pointer points to an array, its elements can be read and written using standard subscript and slice accesses. Pointer objects have no size, so len() will raise TypeError. Negative subscripts will read from the memory before the pointer (as in C), and out-of-range subscripts will probably crash with an access violation (if you\u2019re lucky)."""
    __slots__ = ()

    def __new__(cls, /, *args, **kwds):
        info = _info_of(cls)
        if info is None or info.proto is None:
            raise TypeError("Cannot create instance: has no _type_")
        return _new_owner(cls, info)

    def __init__(self, /, *args):
        if len(args) > 1:
            raise TypeError(f"POINTER expected at most 1 argument, got {len(args)}")
        if args:
            _set_contents(self, args[0])

    def __bool__(self):
        return _read(self._pcc_address, 8) != 0

    @property
    def contents(self):
        """the object this pointer points to (read-write)"""
        return _from_base(type(self)._pcc_info_.proto, self, 0, _target(self))

    @contents.setter
    def contents(self, value):
        _set_contents(self, value)

    @contents.deleter
    def contents(self):
        raise TypeError("Pointer does not support item deletion")

    def __getitem__(self, item, /):
        if _index_or_slice(item):
            return _pointer_item(self, _position(item))
        if not isinstance(item, slice):
            raise TypeError("Pointer indices must be integer")
        step = 1 if item.step is None else _index(item.step)
        if step == 0:
            raise ValueError("slice step cannot be zero")
        if item.start is None:
            if step < 0:
                raise ValueError("slice start is required for step < 0")
            start = 0
        else:
            start = _index(item.start)
        if item.stop is None:
            raise ValueError("slice stop is required")
        positions = range(start, _index(item.stop), step)
        proto = type(self)._pcc_info_.proto
        text = _slice_of(proto, _read(self._pcc_address, 8), positions, len(positions))
        return [_pointer_item(self, i) for i in positions] if text is None else text

    def __setitem__(self, index, value, /):
        address = _target(self)
        proto = type(self)._pcc_info_.proto
        size = _info_of(proto).size
        index = _position(index)
        _set_value(self, proto, None, value, index, size, address + index * size)

    def __delitem__(self, index, /):
        raise TypeError("Pointer does not support item deletion")


def _target(self):
    address = _read(self._pcc_address, 8)
    if not address:
        raise ValueError("NULL pointer access")
    return address


def _pointer_item(self, index):
    address = _target(self)
    proto = type(self)._pcc_info_.proto
    size = _info_of(proto).size
    return _get_value(proto, None, self, index, size, address + index * size)


def _set_contents(self, value):
    proto = type(self)._pcc_info_.proto
    if not isinstance(value, _CData) and not isinstance(value, proto):
        raise TypeError(f"expected {proto.__name__} instead of {type(value).__name__}")
    _write(self._pcc_address, 8, value._pcc_address)
    _keep_reference(self, 1, value)
    _keep_reference(self, 0, _container(value)._pcc_objects)


# ---- libffi ----------------------------------------------------------------

_ffi_functions = {}


def _ffi(name):
    """The address of a function of libffi."""
    address = _ffi_functions.get(name)
    if address is None:
        library = _open_library(
            (b"/usr/lib/libffi.dylib\0",), (b"libffi.so.8\0", b"libffi.so.7\0", b"libffi.so.6\0", b"libffi.so\0"))
        if not library:
            raise OSError("ctypes calls functions with the system's libffi, which is not installed")
        address = _ffi_functions[name] = _library_function(library, name.encode() + b"\0")
        if not address:
            raise OSError(f"libffi has no {name}")
    return address


class ArgumentError(Exception):
    __module__ = "ctypes"


def _extended(kind, prefix, error):
    """Another kind of exception with the text of the first."""
    return kind(f"{prefix}{type(error).__name__}: {error}")


def _convert(value, index):
    """ConvParam: (ffi type, address of the value, what keeps it)."""
    info = _info_of(type(value))
    if info is not None:
        argument = info.param(value)
        return argument._ffi, argument._address, argument
    if type(value) is CArgObject:
        return value._ffi, value._address, value
    if value is None:
        memory = _Memory(8)
        return _ffi_pointer, memory.address, memory
    if isinstance(value, int):
        if value > _WORD or value < -0x8000000000000000:
            raise OverflowError("int too long to convert")
        memory = _Memory(8)
        _write(memory.address, 4, value)
        return _ffi_s32, memory.address, memory
    if isinstance(value, bytes):
        memory = _Memory(8)
        _write(memory.address, 8, _octets_address(value))
        return _ffi_pointer, memory.address, (memory, _Held(value))
    if isinstance(value, str):
        memory, text = _Memory(8), _wide_pointer(value)
        _write(memory.address, 8, text.address)
        return _ffi_pointer, memory.address, (memory, text)
    parameter = getattr(value, "_as_parameter_", _UNSET)
    if parameter is not _UNSET:
        return _convert(parameter, index)
    raise TypeError(f"Don't know how to convert parameter {index}")


class _Errors(_local):
    errno = 0


_errors = _Errors()


def _exchange_errno():
    place = int_to_ptr(_direct(_errno_function))
    saved = _errors.errno
    _errors.errno = load_i32(place, 0)
    store_i32(place, 0, saved)


def _call_procedure(function, args, flags, converters, restype, checker):
    _sys.audit("ctypes.call_function", function, args)
    count = len(args)
    if count > CTYPES_MAX_ARGCOUNT:
        raise ArgumentError(f"too many arguments ({count}), maximum is {CTYPES_MAX_ARGCOUNT}")
    fixed = len(converters) if converters is not None else 0
    params = []
    for i, value in enumerate(args):
        failure = None
        try:
            params.append(_convert(converters[i](value) if i < fixed else value, i + 1))
        except Exception as error:
            failure = error
        if failure is not None:
            raise _extended(ArgumentError, f"argument {i + 1}: ", failure)
    internal = _internal_functions.get(function)
    if internal is not None:
        return internal(*[address for ffi, address, keep in params])
    if restype is None:
        result_type, size = _ffi_void, 8
    else:
        info = _info_of(restype) if restype is not _UNSET else None
        result_type = info.ffi if info is not None else _ffi_s32
        size = max(_read(result_type, 8), 8)
    # The cif, the argument types, their addresses, and the result.
    block = _Memory(64 + 16 * count + size + 16)
    cif = block.address
    types, values = cif + 64, cif + 64 + 8 * count
    result = values + 8 * count + 15 & ~15
    for i in range(count):
        ffi, address, keep = params[i]
        _write(types + 8 * i, 8, ffi)
        _write(values + 8 * i, 8, address)
    if fixed and count > fixed:
        problem = _direct(_ffi("ffi_prep_cif_var"), cif, _FFI_ABI, fixed, count, result_type, types)
        if problem & 0xFFFFFFFF:
            raise RuntimeError("ffi_prep_cif_var failed")
    elif _direct(_ffi("ffi_prep_cif"), cif, _FFI_ABI, count, result_type, types) & 0xFFFFFFFF:
        raise RuntimeError("ffi_prep_cif failed")
    call = _ffi("ffi_call")
    run = _direct if flags & FUNCFLAG_PYTHONAPI else _call
    if flags & FUNCFLAG_USE_ERRNO:
        _exchange_errno()
        run(call, cif, _machine(function), result, values)
        _exchange_errno()
    else:
        run(call, cif, _machine(function), result, values)
    if flags & FUNCFLAG_PYTHONAPI and _error_pending():
        raise
    return _result(restype, result, checker)


def _result(restype, address, checker):
    if restype is _UNSET:
        return _signed_at(address, 4)
    if restype is None:
        return None
    info = _info_of(restype)
    if info is None:
        return restype(_signed_at(address, 4))
    if info.get is not None and not _is_simple_instance(restype):
        value = info.get(address, info.size)
        if info.get is _object_get:
            _drop_reference(value)  # The function returned one.
    else:
        value = _from_base(restype, None, 0, address)
    return value if checker is None else checker(value)


# -- functions of this module that ctypes calls by address --

_internal_functions = {}
_internal_memory = []


def _internal(function):
    memory = _Memory(1)
    _internal_memory.append(memory)
    _internal_functions[memory.address] = function
    return memory.address


def _run_string_at(pointer, size):
    address, count = _read(pointer, 8), _signed_at(size, 4)
    _sys.audit("ctypes.string_at", address, count)
    if count == -1:
        return _c_octets(address)
    if count < 0:
        raise SystemError("Negative size passed to PyBytes_FromStringAndSize")
    return _bytes_at(address, count)


def _run_wstring_at(pointer, size):
    address, count = _read(pointer, 8), _signed_at(size, 4)
    _sys.audit("ctypes.wstring_at", address, count)
    return _wide_text(address, _wide_length(address) if count == -1 else count)


def _run_memoryview_at(pointer, size, readonly):
    address, count, flag = _read(pointer, 8), _signed_at(size, 8), _read(readonly, 4)
    _sys.audit("ctypes.memoryview_at", address, count, flag)
    if count < 0:
        raise ValueError(f"memoryview_at: size is negative (or overflowed): {count}")
    return _view_of_memory(_NoOwner(), int_to_ptr(address), count, 1 if flag else 0)


class _NoOwner:
    """The caller of memoryview_at() keeps the memory."""
    __pcc_exporter__ = None


def _run_cast(pointer, source, type_address):
    address = _read(pointer, 8)
    source, type_ = _object_get(source, 8), _object_get(type_address, 8)
    if not isinstance(type_, CType_Type):
        raise TypeError("cast() argument 2 must be a pointer type")
    if not isinstance(type_, (PyCPointerType, PyCFuncPtrType)):
        info = _info_of(type_)
        if info is None or not isinstance(info.proto, str) or info.proto[0] not in "sPzUZXO":
            raise TypeError(f"cast() argument 2 must be a pointer type, not {type_.__name__}")
    result = type_()
    if isinstance(source, _CData):
        root = _container(source)
        if source._pcc_objects is None:
            source._pcc_objects = {}
        kept = source._pcc_objects
        result._pcc_objects = kept
        if type(kept) is dict:
            kept[id(source)] = source
        result._pcc_holds = root._pcc_holds
    _write(result._pcc_address, 8, address)
    return result


_string_at_addr = _internal(_run_string_at)
_wstring_at_addr = _internal(_run_wstring_at)
_memoryview_at_addr = _internal(_run_memoryview_at)
_cast_addr = _internal(_run_cast)


# ---- functions that C calls ------------------------------------------------

_thunks = {}
_next_thunk = 0
_closure_entry = 0


def _run_closure(cif, result, values, number, e, f):
    known = _thunks.get(number)
    thunk = known() if known is not None else None
    if thunk is None:
        return 0
    try:
        _run_thunk(thunk, result, values)
    except BaseException as error:
        _unraisable(error, f"Exception ignored while calling ctypes callback function {thunk.callable!r}", None)
    return 0


def _run_thunk(thunk, result_address, values):
    function = thunk.callable
    args = []
    for i, kind in enumerate(thunk.converters):
        try:
            address = _read(values + 8 * i, 8)
            info = _info_of(kind)
            if info is None:
                raise TypeError(f"cannot build parameter of type {kind!r}")
            if info.get is not None and not _is_simple_instance(kind):
                args.append(info.get(address, info.size))
            else:
                value = kind()
                if not isinstance(value, _CData):
                    raise TypeError(f"{kind!r} returned unexpected result of type {_full_name(type(value))}")
                memcpy(int_to_ptr(value._pcc_address), int_to_ptr(address), info.size)
                args.append(value)
        except Exception as error:
            _unraisable(error, f"Exception ignored while creating argument {i} for ctypes callback "
                        f"function {function!r}", None)
            return
    swap = thunk.flags & FUNCFLAG_USE_ERRNO
    if swap:
        _exchange_errno()
    failure = None
    try:
        value = function(*args)
    except BaseException as error:
        failure = error
    if swap:
        _exchange_errno()
    if failure is not None:
        _unraisable(failure, f"Exception ignored while calling ctypes callback function {function!r}", None)
        return
    if thunk.setfunc is None:
        return
    size, kind = _read(thunk.ffi_restype, 8), _read(thunk.ffi_restype + 10, 2)
    try:
        keep = thunk.setfunc(result_address, value, size)
        if size < 8 and 5 <= kind <= 10:  # An integer fills a register.
            _write(result_address, 8, _read(result_address, size) if kind & 1 else _signed_at(result_address, size))
        if thunk.setfunc is _object_set:
            _take_reference(value)  # The caller gets one.
        elif keep is not None:
            _callback_results.append(keep)
            _warn(RuntimeWarning, "memory leak in callback function.")
    except BaseException as error:
        _unraisable(error, f"Exception ignored while converting result of ctypes callback function {function!r}",
                    None)


_callback_results = []


def _new_thunk(function, converters, restype, flags):
    global _next_thunk, _closure_entry
    thunk = object.__new__(CThunkObject)
    thunk._closure = 0
    thunk._number = _next_thunk = _next_thunk + 1
    thunk.callable, thunk.converters, thunk.restype, thunk.flags = function, tuple(converters), restype, flags
    count = len(thunk.converters)
    block = thunk._block = _Memory(64 + 8 * (count + 1) + 8)
    code_place = block.address + 64 + 8 * (count + 1)
    if restype is None or restype is _UNSET:
        if restype is _UNSET:
            raise TypeError("invalid result type for callback function")
        thunk.setfunc, thunk.ffi_restype = None, _ffi_void
    else:
        info = _info_of(restype)
        if info is None or info.set is None:
            raise TypeError("invalid result type for callback function")
        thunk.setfunc, thunk.ffi_restype = info.set, info.ffi
    for i, kind in enumerate(thunk.converters):
        info = _info_of(kind)
        _write(block.address + 64 + 8 * i, 8, info.ffi if info is not None else _ffi_s32)
    problem = _signed(_direct(_ffi("ffi_prep_cif"), block.address, _FFI_ABI, count, thunk.ffi_restype,
                              block.address + 64))
    if problem:
        raise RuntimeError(f"ffi_prep_cif failed with {problem}")
    if not _closure_entry:
        _closure_entry = _callback(_run_closure)
    thunk._closure = _direct(_ffi("ffi_closure_alloc"), 128, code_place)
    if not thunk._closure:
        raise MemoryError
    thunk.entry = _read(code_place, 8)
    problem = _signed(_direct(_ffi("ffi_prep_closure_loc"), thunk._closure, block.address, _closure_entry,
                              thunk._number, thunk.entry))
    if problem:
        raise RuntimeError(f"ffi_prep_closure failed with {problem}")
    _thunks[thunk._number] = _weakref.ref(thunk)
    return thunk


# ---- function pointers -----------------------------------------------------

_IN, _OUT, _LCID = 1, 2, 4


def _check_flags(cls, paramflags, argtypes):
    info = _concrete(cls)
    if argtypes is None:
        argtypes = info.argtypes
    if paramflags is None or argtypes is None:
        return
    if not isinstance(paramflags, tuple):
        raise TypeError("paramflags must be a tuple or None")
    if len(paramflags) != len(argtypes):
        raise ValueError("paramflags must have the same length as argtypes")
    for i, item in enumerate(paramflags):
        if (not isinstance(item, tuple) or not 1 <= len(item) <= 3 or not isinstance(item[0], int)
                or len(item) > 1 and item[1] is not None and not isinstance(item[1], str)):
            raise TypeError("paramflags must be a sequence of (int [,string [,value]]) tuples")
        kind = item[0] & (_IN | _OUT | _LCID)
        if kind == _OUT:
            _check_out_type(argtypes[i], i + 1)
        elif kind not in (0, _IN, _IN | _LCID, _IN | _OUT):
            raise TypeError(f"paramflag value {item[0]} not supported")


def _check_out_type(type_, index):
    if isinstance(type_, (PyCPointerType, PyCArrayType)):
        return
    info = _info_of(type_)
    if info is not None and isinstance(info.proto, str) and info.proto[0] in "PzZ":
        return
    name = type_.__name__ if isinstance(type_, type) else type(type_).__name__
    raise TypeError(f"'out' parameter {index} must be a pointer type, not {name}")


def _last_error():
    return _c_octets(_direct(_dlerror))


def _symbol(handle, name, kind, message):
    """dlsym, with dlerror's text in the exception."""
    data = name.encode() if isinstance(name, str) else name
    if b"\0" in data:
        raise ValueError("embedded null character")
    text = _Memory(len(data) + 1)
    _copy_in(text.address, data)
    _last_error()
    address = _direct(_dlsym, _machine(handle), text.address) & _WORD
    if not address:
        error = _last_error()
        if error is not None:
            raise kind(error.decode("utf-8", "surrogateescape"))
        raise kind(message % data.decode("utf-8", "replace"))
    return address


class CFuncPtr(_CData, metaclass=PyCFuncPtrType):
    """Function Pointer"""
    __slots__ = ("_pcc_callable", "_pcc_errcheck", "_pcc_restype", "_pcc_checker", "_pcc_argtypes",
                 "_pcc_converters", "_pcc_paramflags")

    def __new__(cls, /, *args, **kwds):
        if args and isinstance(args[0], tuple):
            return _function_from_library(cls, *args)
        self = _new_owner(cls, _concrete(cls))
        if not args:
            return self
        if len(args) == 1 and isinstance(args[0], int):
            _write(self._pcc_address, 8, _address_of_integer(args[0]))
            return self
        if len(args) != 1:
            raise TypeError(f"function takes exactly 1 argument ({len(args)} given)")
        function = args[0]
        if not callable(function):
            raise TypeError("argument must be callable or integer function address")
        info = _info_of(cls)
        if info.argtypes is None:
            raise TypeError("cannot construct instance of this class: no argtypes")
        thunk = _new_thunk(function, info.argtypes, info.restype, info.flags)
        self._pcc_callable = function
        _write(self._pcc_address, 8, thunk.entry)
        _keep_reference(self, 0, thunk)
        return self

    def __init__(self, /, *args, **kwds):
        pass

    @property
    def errcheck(self):
        """a function to check for errors"""
        return self._pcc_errcheck

    @errcheck.setter
    def errcheck(self, value):
        if not callable(value):
            raise TypeError("the errcheck attribute must be callable")
        self._pcc_errcheck = value

    @errcheck.deleter
    def errcheck(self):
        self._pcc_errcheck = None

    @property
    def restype(self):
        """specify the result type"""
        value = self._pcc_restype
        if value is _UNSET:
            value = type(self)._pcc_info_.restype
        return None if value is _UNSET else value

    @restype.setter
    def restype(self, value):
        if value is not None and _info_of(value) is None and not callable(value):
            raise TypeError("restype must be a type, a callable, or None")
        self._pcc_checker = getattr(value, "_check_retval_", None)
        self._pcc_restype = value

    @restype.deleter
    def restype(self):
        self._pcc_restype, self._pcc_checker = _UNSET, None

    @property
    def argtypes(self):
        """specify the argument types"""
        value = self._pcc_argtypes
        return type(self)._pcc_info_.argtypes if value is None else value

    @argtypes.setter
    def argtypes(self, value):
        if value is None:
            self._pcc_argtypes = self._pcc_converters = None
            return
        converters = _converters(value)
        _check_flags(type(self), self._pcc_paramflags, value)
        self._pcc_converters, self._pcc_argtypes = converters, value

    @argtypes.deleter
    def argtypes(self):
        self._pcc_argtypes = self._pcc_converters = None

    def __bool__(self):
        return _read(self._pcc_address, 8) != 0

    def __repr__(self):
        return f"<{type(self).__name__} object at {id(self):#x}>"

    def __call__(self, /, *args, **kwds):
        info = type(self)._pcc_info_
        restype, checker = self._pcc_restype, self._pcc_checker
        if restype is _UNSET:
            restype = info.restype
        if checker is None:
            checker = info.checker
        converters = self._pcc_converters if self._pcc_converters is not None else info.converters
        argtypes = self._pcc_argtypes if self._pcc_argtypes is not None else info.argtypes
        returned = ()
        if self._pcc_paramflags is not None and argtypes:
            args, returned = _build_arguments(self._pcc_paramflags, argtypes, args, kwds)
        if converters is not None:
            required, actual = len(converters), len(args)
            if info.flags & FUNCFLAG_CDECL:
                if required > actual:
                    raise TypeError(f"this function takes at least {required} argument{'' if required == 1 else 's'} "
                                    f"({actual} given)")
            elif required != actual:
                raise TypeError(f"this function takes {required} argument{'' if required == 1 else 's'} "
                                f"({actual} given)")
        result = _call_procedure(_read(self._pcc_address, 8), args, info.flags, converters, restype, checker)
        if self._pcc_errcheck is not None:
            checked = self._pcc_errcheck(result, self, args)
            if checked is not args:
                return checked
        if not returned:
            return result
        values = [args[i].__ctypes_from_outparam__() if kind == _OUT else args[i] for i, kind in returned]
        return values[0] if len(values) == 1 else tuple(values)


def _function_from_library(cls, target, paramflags=None):
    if len(target) != 2:
        raise TypeError("illegal func_spec argument")
    name, dll = target
    if not isinstance(name, (str, bytes)):
        raise TypeError("function name must be string, bytes object or integer")
    _sys.audit("ctypes.dlsym", dll, name.decode() if isinstance(name, bytes) else name)
    address = _symbol(_handle_of(dll), name, AttributeError, "function '%s' not found")
    _check_flags(cls, paramflags, None)
    self = _new_owner(cls, _concrete(cls))
    self._pcc_paramflags = paramflags
    _write(self._pcc_address, 8, address)
    _keep_reference(self, 0, dll)
    return self


def _build_arguments(paramflags, argtypes, given, kwds):
    """The call's arguments, and which of them the call returns."""
    args, returned, used = [], [], 0
    for i, item in enumerate(paramflags):
        kind = item[0] & (_IN | _OUT | _LCID)
        name = item[1] if len(item) > 1 else None
        default = item[2] if len(item) > 2 else _UNSET
        if kind == _IN | _LCID:
            args.append(0 if default is _UNSET else default)
        elif kind == _OUT:
            returned.append((i, _OUT))
            if default is not _UNSET:
                args.append(default)
                continue
            proto = _info_of(argtypes[i]).proto
            if isinstance(proto, str):
                raise TypeError(f"{argtypes[i].__name__} 'out' parameter must be passed as default value")
            args.append(argtypes[i]() if isinstance(argtypes[i], PyCArrayType) else proto())
        elif kind in (0, _IN, _IN | _OUT):
            if kind & _OUT:
                returned.append((i, _IN))
            if used < len(given):
                args.append(given[used])
                used += 1
            elif name is not None and name in kwds:
                args.append(kwds[name])
                used += 1
            elif default is not _UNSET:
                args.append(default)
            elif name is not None:
                raise TypeError(f"required argument '{name}' missing")
            else:
                raise TypeError("not enough arguments")
        else:
            raise ValueError(f"paramflag {kind} not yet implemented")
    actual = len(given) + len(kwds)
    if actual != used:
        raise TypeError(f"call takes exactly {used} arguments ({actual} given)")
    return tuple(args), returned


# ---- the module's functions ------------------------------------------------

def get_errno():
    _sys.audit("ctypes.get_errno")
    return _errors.errno


def set_errno(value, /):
    _sys.audit("ctypes.set_errno", value)
    number = _index(value)
    if not -0x80000000 <= number <= 0x7FFFFFFF:
        raise OverflowError("signed integer is " + ("greater than maximum" if number > 0 else "less than minimum"))
    old, _errors.errno = _errors.errno, number
    return old


def buffer_info(obj, /):
    """Return buffer interface information"""
    info = _info_of(obj) or _info_of(type(obj))
    if info is None:
        raise TypeError("not a ctypes type or object")
    return info.format, len(info.shape), info.shape


def resize(obj, size, /):
    info = _info_of(type(_data_argument("resize() argument 1", obj)))
    size = _index(size)
    if size < info.size:
        raise ValueError(f"minimum size is {info.size}")
    if obj._pcc_memory is None:
        raise ValueError("Memory cannot be resized because this object doesn't own it")
    memory = _Memory(size)
    memcpy(int_to_ptr(memory.address), int_to_ptr(obj._pcc_address), min(size, obj._pcc_size))
    obj._pcc_address = memory.address
    obj._pcc_memory = memory
    obj._pcc_size = size


def _file_name(name):
    data = _os.fsencode(name)
    if b"\0" in data:
        raise ValueError("embedded null byte")
    return data


def dlopen(name, flag=RTLD_LOCAL, /):
    """dlopen(name, flag={RTLD_GLOBAL|RTLD_LOCAL}) open a shared library"""
    mode = _index(flag) | _RTLD_NOW
    text = None
    if name is not None:
        data = _file_name(name)
        text = _Memory(len(data) + 1)
        _copy_in(text.address, data)
    _sys.audit("ctypes.dlopen", name)
    handle = _call(_dlopen, text.address if text is not None else 0, mode) & _WORD
    if not handle:
        error = _last_error()
        raise OSError("dlopen() error" if error is None else error.decode("utf-8", "surrogateescape"))
    return handle


def _pointer_argument(value):
    if not isinstance(value, int):
        raise TypeError("an integer is required")
    return _address_of_integer(value)


def dlclose(handle, /):
    """dlclose a library"""
    if _signed(_call(_dlclose, _machine(_pointer_argument(handle)))):
        error = _last_error()
        raise OSError("dlclose() error" if error is None else error.decode("utf-8", "surrogateescape"))


def dlsym(handle, name, /):
    """find symbol in shared library"""
    if not isinstance(name, str):
        raise TypeError(f"dlsym() argument 2 must be str, not {type(name).__name__}")
    address = _pointer_argument(handle)
    _sys.audit("ctypes.dlsym/handle", handle, name)
    return _symbol(address, name, OSError, "symbol '%s' not found")


if _DARWIN:
    def _dyld_shared_cache_contains_path(name, /):
        """check if path is in the shared cache"""
        if name is None:
            return False
        data = _file_name(name)
        text = _Memory(len(data) + 1)
        _copy_in(text.address, data)
        return _direct(_libc_function(b"_dyld_shared_cache_contains_path\0"), text.address) & 0xFF != 0
else:
    def dllist():
        """dllist() return a list of loaded shared libraries"""
        global _library_entry
        if not _library_entry:
            _library_entry = _callback(_add_library)
        _library_names.clear()
        _call(_libc_function(b"dl_iterate_phdr\0"), _library_entry, 0)
        return list(_library_names)

    def _add_library(entry, size, data, d, e, f):
        name = _c_octets(_read(entry + 8, 8))
        _library_names.append(_os.fsdecode(name or b""))
        return 0

    _library_entry = 0
    _library_names = []


def alignment(obj, /):
    """alignment(C type) -> integer
alignment(C instance) -> integer
Return the alignment requirements of a C instance"""
    info = _info_of(obj) or _info_of(type(obj))
    if info is None:
        raise TypeError("no alignment info")
    return info.align


def sizeof(obj, /):
    """Return the size in bytes of a C instance."""
    info = _info_of(obj)
    if info is not None:
        return info.size
    if isinstance(obj, _CData):
        return obj._pcc_size
    raise TypeError("this type has no size")


def _data_argument(function, obj):
    if not isinstance(obj, _CData):
        raise TypeError(f"{function} must be _ctypes._CData, not {type(obj).__name__}")
    return obj


def byref(obj, offset=0, /):
    """Return a pointer lookalike to a C instance, only usable as function argument."""
    _data_argument("byref() argument 1", obj)
    return _new_argument("P", _ffi_pointer, obj._pcc_address + _index(offset), obj)


def addressof(obj, /):
    """Return the address of the C instance internal buffer"""
    _data_argument("addressof() argument", obj)
    _sys.audit("ctypes.addressof", obj)
    return obj._pcc_address


def call_function(function, arguments, /):
    return _call_procedure(_pointer_argument(function), arguments, 0, None, _UNSET, None)


def call_cdeclfunction(function, arguments, /):
    return _call_procedure(_pointer_argument(function), arguments, FUNCFLAG_CDECL, None, _UNSET, None)


def PyObj_FromPtr(address, /):
    value = _object_at(int_to_ptr(_pointer_argument(address)))
    _sys.audit("ctypes.PyObj_FromPtr", value)
    return value


def Py_INCREF(obj, /):
    _take_reference(obj)
    return obj


def Py_DECREF(obj, /):
    _drop_reference(obj)
    return obj


def __getattr__(name):
    if name == "__version__":
        _warn(DeprecationWarning, "'__version__' is deprecated and slated for removal in Python 3.20")
        return "1.1.0"
    raise AttributeError(f"module '_ctypes' has no attribute {name!r}")
