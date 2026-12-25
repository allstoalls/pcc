"""Arrays of basic C values: the type ``array`` of CPython's C module.

The items lie in one bytearray, as machine values in the machine's byte
order; an item is read and written through a memoryview of the bytearray cast
to the item format. That view is made on the first access and given up before
the bytearray changes its size, which it could not do while a view exists: a
view that a program holds therefore stops a resize, as in CPython.

Operations follow Modules/arraymodule.c of CPython 3.15, with its messages.
Two differences are visible: the type is an ordinary class, so a message that
the interpreter makes from a C type's name says ``array`` for ``array.array``,
and a wrong number of arguments is reported as it is for a Python function.

Resizing an array in one thread while another thread uses it is not excluded.
"""

import sys as _sys
from collections.abc import MutableSequence as _MutableSequence
from operator import index as _index
from _pcc_type_alias import GenericAlias as _GenericAlias

from pcc.extern import c_obj, c_rawptr, extern
from pcc.unsafe import abi_constant, ptr_to_int, store_i8

# CPython has these functions in C.
__pcc_builtin_functions__ = True

__all__ = ["array", "ArrayType", "typecodes"]

# The bytes of a bytes or bytearray object.
_data_address: "extern" = extern("py_bytes_data_ptr", (c_obj,), c_rawptr)

# What an item is.
_INT = 0
_FLOAT = 1
_COMPLEX = 2
_HALF = 3
_TEXT = 4

_WINDOWS = _sys.platform == "win32"
_WCHAR_SIZE = 2 if _WINDOWS else 4
_LONG_SIZE = 4 if _WINDOWS else 8

# typecode: (itemsize, format of the item view, kind, machine format code of
# _array_reconstructor, lowest and highest int)
_DESCRIPTIONS = {
    "b": (1, "b", _INT, 1, -(1 << 7), (1 << 7) - 1),
    "B": (1, "B", _INT, 0, 0, (1 << 8) - 1),
    "u": (_WCHAR_SIZE, "H" if _WCHAR_SIZE == 2 else "I", _TEXT, 18 if _WCHAR_SIZE == 2 else 20, 0, 0),
    "w": (4, "I", _TEXT, 20, 0, 0),
    "h": (2, "h", _INT, 4, -(1 << 15), (1 << 15) - 1),
    "H": (2, "H", _INT, 2, 0, (1 << 16) - 1),
    "i": (4, "i", _INT, 8, -(1 << 31), (1 << 31) - 1),
    "I": (4, "I", _INT, 6, 0, (1 << 32) - 1),
    "l": (_LONG_SIZE, "l", _INT, 8 if _WINDOWS else 12, -(1 << (_LONG_SIZE * 8 - 1)), (1 << (_LONG_SIZE * 8 - 1)) - 1),
    "L": (_LONG_SIZE, "L", _INT, 6 if _WINDOWS else 10, 0, (1 << (_LONG_SIZE * 8)) - 1),
    "q": (8, "q", _INT, 12, -(1 << 63), (1 << 63) - 1),
    "Q": (8, "Q", _INT, 10, 0, (1 << 64) - 1),
    "e": (2, "e", _HALF, 26, 0, 0),
    "f": (4, "f", _FLOAT, 14, 0, 0),
    "d": (8, "d", _FLOAT, 16, 0, 0),
    "Zf": (8, "Zf", _COMPLEX, 22, 0, 0),
    "Zd": (16, "Zd", _COMPLEX, 24, 0, 0),
}

typecodes = tuple(_DESCRIPTIONS)

_BLOCK = 64 * 1024
_MAXSIZE = _sys.maxsize


def _range_error(code, value):
    """The OverflowError for an int that no item of type ``code`` holds."""
    if code in "IL":
        if value < 0:
            return OverflowError("can't convert negative value to unsigned int")
        if value >> (_LONG_SIZE * 8):
            return OverflowError("Python int too large to convert to C unsigned long")
        return OverflowError("unsigned int is greater than maximum")
    if code == "Q" and value < 0:
        return OverflowError("can't convert negative int to unsigned")
    if code in "qQ":
        return OverflowError("int too big to convert")
    if code == "l" or value < -(1 << (_LONG_SIZE * 8 - 1)) or value >= 1 << (_LONG_SIZE * 8 - 1):
        return OverflowError("Python int too large to convert to C long")
    # The C function reads a short or an int first and narrows that.
    if code == "B":
        name = "unsigned byte integer"
    elif code == "b" and -(1 << 15) <= value < 1 << 15:
        name = "signed char"
    elif code in "bh":
        name = "signed short integer"
    elif code == "H" and -(1 << 31) <= value < 1 << 31:
        name = "unsigned short"
    else:
        name = "signed integer"
    return OverflowError(name + (" is less than minimum" if value < 0 else " is greater than maximum"))


def _character(value):
    """The code point of a one-character str."""
    if not isinstance(value, str):
        raise TypeError("array item must be a unicode character, not " + type(value).__name__)
    if len(value) != 1:
        raise TypeError(f"array item must be a unicode character, not a string of length {len(value)}")
    return ord(value)


def _real(value):
    if isinstance(value, float):
        return value
    kind = type(value)
    if not hasattr(kind, "__float__") and not hasattr(kind, "__index__"):
        raise TypeError("must be real number, not " + kind.__name__)
    return float(value)


def _complex(value):
    if isinstance(value, complex):
        return value
    if hasattr(type(value), "__complex__"):
        return complex(value)
    return complex(_real(value), 0.0)


def _pack(code, value):
    """The bytes of one item."""
    size, layout, kind, _, low, high = _DESCRIPTIONS[code]
    if kind == _INT:
        number = _index(value)
        if number < low or number > high:
            raise _range_error(code, number)
        return number.to_bytes(size, "little", signed=low < 0)
    cell = bytearray(size)
    view = memoryview(cell).cast(layout)
    if kind == _FLOAT:
        view[0] = _real(value)
    elif kind == _HALF:
        # The C function takes a C float and packs that.
        single = memoryview(bytearray(4)).cast("f")
        single[0] = _real(value)
        try:
            view[0] = single[0]
        except ValueError:
            raise OverflowError("float too large to pack with e format") from None
    elif kind == _TEXT:
        point = _character(value)
        if size == 2 and point > 0xFFFF:
            raise TypeError("the string cannot be converted to a single wchar_t character")
        view[0] = point
    else:
        view[0] = _complex(value)
    view.release()
    return cell


def _pack_list(code, values):
    """The bytes of all items of a list, or as many as could be stored and
    the exception that stopped it."""
    size, layout, kind, _, low, high = _DESCRIPTIONS[code]
    out = bytearray()
    if kind < _HALF:
        # The view takes any int in range and any float. It is asked first,
        # and the slow way below repeats the item that it refused.
        count = len(values)
        cells = bytearray(count * size)
        view = memoryview(cells).cast(layout)
        done = 0
        try:
            if kind == _INT:
                for value in values:
                    if type(value) is not int:
                        break
                    view[done] = value
                    done += 1
            else:
                for value in values:
                    if type(value) is not float:
                        break
                    view[done] = value
                    done += 1
        except (ValueError, OverflowError, IndexError):
            pass
        view.release()
        if done == count and count == len(values):
            return cells, None
        out = cells[:done * size]
        values = values[done:]
    try:
        for value in values:
            out += _pack(code, value)
    except BaseException as error:
        return out, error
    return out, None


def _decoded(raw):
    """The text of UTF-32 code points in machine order."""
    view = memoryview(raw).cast("I")
    out = []
    at = 0
    for point in view:
        if 0xD800 <= point < 0xE000:
            reason = "code point in surrogate code point range(0xd800, 0xe000)"
        elif point > 0x10FFFF:
            reason = "code point not in range(0x110000)"
        else:
            out.append(chr(point))
            at += 4
            continue
        raise UnicodeDecodeError("utf-32-le", bytes(raw), at, at + 4, reason)
    return "".join(out)


def _shown(value):
    """The type of a wrong argument as a C function names it."""
    return "None" if value is None else type(value).__name__


def _bounds(key, length):
    """slice.indices() with the message of a subscription."""
    try:
        return key.indices(length)
    except TypeError:
        for part in (key.start, key.stop, key.step):
            if part is not None and not hasattr(type(part), "__index__"):
                raise TypeError("slice indices must be integers or have an __index__ method") from None
        raise


def _slice_position(value, length):
    """A start or stop argument as the slice protocol reads it."""
    try:
        position = _index(value)
    except TypeError:
        raise TypeError("slice indices must be integers or have an __index__ method") from None
    if position < 0:
        position += length
        if position < 0:
            position = 0
    return position


class array:
    """array(typecode [, initializer]) -> array

    Return a new array whose items are restricted by typecode, and
    initialized from the optional initializer value, which must be a list,
    string or iterable over elements of the appropriate type.

    Arrays represent basic values and behave very much like lists, except
    the type of objects stored in them is constrained. The type is specified
    at object creation time by using a type code, which is a string.
    The following type codes are defined:

        Type code   C Type             Minimum size in bytes
        'b'         signed integer     1
        'B'         unsigned integer   1
        'u'         Unicode character  2 (see note)
        'h'         signed integer     2
        'H'         unsigned integer   2
        'i'         signed integer     2
        'I'         unsigned integer   2
        'l'         signed integer     4
        'L'         unsigned integer   4
        'q'         signed integer     8 (see note)
        'Q'         unsigned integer   8 (see note)
        'e'         16-bit IEEE floats 2
        'f'         floating-point     4
        'd'         floating-point     8
        'Zf'        float complex      8
        'Zd'        double complex     16

    NOTE: The 'u' typecode corresponds to Python's unicode character. On
    narrow builds this is 2-bytes on wide builds this is 4-bytes.

    NOTE: The 'q' and 'Q' type codes are only available if the platform
    C compiler used to build Python supports 'long long', or, on Windows,
    '__int64'.
    """

    __slots__ = ("_code", "_size", "_layout", "_kind", "_data", "_view", "__weakref__")

    def __new__(cls, *args, **kwargs):
        if kwargs and (cls is array or cls.__init__ is object.__init__):
            raise TypeError("array.array() takes no keyword arguments")
        if not args:
            raise TypeError("array() takes at least 1 argument (0 given)")
        if len(args) > 2:
            raise TypeError(f"array() takes at most 2 arguments ({len(args)} given)")
        code = args[0]
        if not isinstance(code, str):
            raise TypeError("array() argument 1 must be str, not " + _shown(code))
        description = _DESCRIPTIONS.get(code)
        if len(args) == 2 and code != "u" and code != "w":
            initial = args[1]
            if isinstance(initial, str):
                raise TypeError(f"cannot use a str to initialize an array with typecode '{code}'")
            if isinstance(initial, array) and initial._kind == _TEXT:
                raise TypeError(f"cannot use a unicode array to initialize an array with typecode '{code}'")
        if code == "u":
            from warnings import warn
            warn("The 'u' type code is deprecated and will be removed in Python 3.16",
                 DeprecationWarning, stacklevel=2)
        if description is None:
            raise ValueError("bad typecode (must be b, B, u, w, h, H, i, I, l, L, q, Q, e, f, d, Zf or Zd)")
        self = object.__new__(cls)
        self._code = code
        self._size = description[0]
        self._layout = description[1]
        self._kind = description[2]
        self._data = bytearray()
        self._view = None
        if len(args) == 2:
            initial = args[1]
            if isinstance(initial, (bytes, bytearray)):
                self.frombytes(initial)
            elif isinstance(initial, str):
                self.fromunicode(initial)
            elif isinstance(initial, array) and initial._code == code:
                self._data += initial._data
            elif isinstance(initial, (list, tuple, array)):
                raw, error = _pack_list(code, initial.tolist() if isinstance(initial, array) else list(initial))
                if error is not None:
                    raise error
                self._data = raw
            else:
                self.extend(initial)
        return self

    # ---- storage ----

    def _items(self):
        """The view the items are read and written through."""
        view = self._view
        if view is None:
            view = memoryview(self._data).cast(self._layout)
            self._view = view
        return view

    def _unlock(self):
        """Give up the view, so that the bytearray may change its size."""
        view = self._view
        if view is not None:
            self._view = None
            view.release()

    def _splice(self, start, stop, raw):
        """Replace the items ``start`` to ``stop`` by the ones in ``raw``."""
        size = self._size
        if len(raw) == (stop - start) * size:
            if raw:
                self._data[start * size:stop * size] = raw
            return
        self._unlock()
        try:
            self._data[start * size:stop * size] = raw
        except BufferError:
            raise BufferError("cannot resize an array that is exporting buffers") from None

    def _append_bytes(self, raw):
        if not raw:
            return
        self._unlock()
        try:
            self._data += raw
        except BufferError:
            raise BufferError("cannot resize an array that is exporting buffers") from None

    def _resizable(self):
        """Raise now what a resize would raise."""
        self._unlock()
        try:
            self._data += b"\0"
        except BufferError:
            raise BufferError("cannot resize an array that is exporting buffers") from None
        del self._data[-1:]

    def _like(self, raw):
        """An array of this type code with the items in ``raw``."""
        out = object.__new__(array)
        out._code = self._code
        out._size = self._size
        out._layout = self._layout
        out._kind = self._kind
        out._data = raw
        out._view = None
        return out

    def _item(self, position):
        value = self._items()[position]
        return chr(value) if self._kind == _TEXT else value

    @property
    def typecode(self):
        """the typecode character used to create the array"""
        return self._code

    @property
    def itemsize(self):
        """the size, in bytes, of one array item"""
        return self._size

    def __buffer__(self, flags, /):
        """Return a buffer object that exposes the underlying memory of the object."""
        view = memoryview(self._data).cast(self._layout)
        if self._kind == _TEXT:
            # The format of a character, which no cast accepts.
            store_i8(view, abi_constant("object.memoryview.format_offset"), 117 if self._size == 2 else 119)
        return view

    # ---- sequence ----

    def __len__(self):
        return len(self._data) // self._size

    def __getitem__(self, key, /):
        if isinstance(key, slice):
            size = self._size
            data = self._data
            start, stop, step = _bounds(key, len(data) // size)
            if step == 1:
                return self._like(data[start * size:max(start, stop) * size])
            return self._like(_take(data, size, range(start, stop, step)))
        length = len(self._data) // self._size
        position = _position(key)
        if position < 0:
            position += length
        if position < 0 or position >= length:
            raise IndexError("array index out of range")
        return self._item(position)

    def __setitem__(self, key, value, /):
        if isinstance(key, slice):
            self._assign_slice(key, value)
            return
        length = len(self._data) // self._size
        position = _position(key)
        if position < 0:
            position += length
        if position < 0 or position >= length:
            raise IndexError("array assignment index out of range")
        if self._kind == _FLOAT and type(value) is float:
            self._items()[position] = value
            return
        raw = _pack(self._code, value)
        size = self._size
        self._data[position * size:(position + 1) * size] = raw

    def _assign_slice(self, key, value):
        size = self._size
        start, stop, step = _bounds(key, len(self._data) // size)
        if not isinstance(value, array):
            raise TypeError(f'can only assign array (not "{type(value).__name__}") to array slice')
        if value._code != self._code:
            raise TypeError("bad argument type for built-in operation")
        raw = value._data
        if value is self:
            raw = raw[:]
        if step == 1:
            self._splice(start, max(start, stop), raw)
            return
        if not raw:
            del self[key]
            return
        chosen = range(start, stop, step)
        if len(raw) != len(chosen) * size:
            raise ValueError(f"attempt to assign array of size {len(raw) // size} "
                             f"to extended slice of size {len(chosen)}")
        data = self._data
        for column in range(size):
            first = start * size + column
            last = chosen[-1] * size + column
            if step > 0:
                data[first:last + 1:step * size] = raw[column::size]
            else:
                data[last:first + 1:-step * size] = raw[column::size][::-1]

    def __delitem__(self, key, /):
        size = self._size
        length = len(self._data) // size
        if isinstance(key, slice):
            start, stop, step = _bounds(key, length)
            if step == 1:
                self._splice(start, max(start, stop), b"")
                return
            chosen = range(start, stop, step)
            if not chosen:
                return
            if step < 0:
                chosen = chosen[::-1]
            data = self._data
            kept = bytearray()
            following = 0
            for position in chosen:
                kept += data[following * size:position * size]
                following = position + 1
            kept += data[following * size:]
            self._splice(0, length, kept)
            return
        position = _position(key)
        if position < 0:
            position += length
        if position < 0 or position >= length:
            raise IndexError("array assignment index out of range")
        self._splice(position, position + 1, b"")

    def __iter__(self):
        return arrayiterator(self)

    def __contains__(self, value, /):
        return value in self.tolist()

    def __add__(self, other, /):
        if not isinstance(other, array):
            raise TypeError(f'can only append array (not "{type(other).__name__}") to array')
        if other._code != self._code:
            raise TypeError("bad argument type for built-in operation")
        return self._like(self._data + other._data)

    def __iadd__(self, other, /):
        if not isinstance(other, array):
            raise TypeError(f'can only extend array with array (not "{type(other).__name__}")')
        self.extend(other)
        return self

    def __mul__(self, count, /):
        return self._like(self._data * _count(count))

    def __rmul__(self, count, /):
        return self._like(self._data * _count(count))

    def __imul__(self, count, /):
        count = _count(count)
        if count != 1 and self._data:
            self._splice(0, len(self._data) // self._size, self._data * count)
        return self

    def __eq__(self, other, /):
        if not isinstance(other, array):
            return NotImplemented
        if self._code == other._code and self._kind == _INT:
            return self._data == other._data
        if len(self) != len(other):
            return False
        if self._code == other._code:
            return self._items().tolist() == other._items().tolist()
        return self.tolist() == other.tolist()

    def __ne__(self, other, /):
        equal = self.__eq__(other)
        return equal if equal is NotImplemented else not equal

    __hash__ = None

    def __lt__(self, other, /):
        if not isinstance(other, array):
            return NotImplemented
        if self._code == other._code:
            return self._items().tolist() < other._items().tolist()
        return self.tolist() < other.tolist()

    def __le__(self, other, /):
        if not isinstance(other, array):
            return NotImplemented
        if self._code == other._code:
            return self._items().tolist() <= other._items().tolist()
        return self.tolist() <= other.tolist()

    def __gt__(self, other, /):
        if not isinstance(other, array):
            return NotImplemented
        if self._code == other._code:
            return self._items().tolist() > other._items().tolist()
        return self.tolist() > other.tolist()

    def __ge__(self, other, /):
        if not isinstance(other, array):
            return NotImplemented
        if self._code == other._code:
            return self._items().tolist() >= other._items().tolist()
        return self.tolist() >= other.tolist()

    def __repr__(self):
        name = type(self).__name__
        if not self._data:
            return f"{name}('{self._code}')"
        items = self.tounicode() if self._kind == _TEXT else self.tolist()
        return f"{name}('{self._code}', {items!r})"

    # ---- methods ----

    def append(self, v, /):
        """Append new value v to the end of the array."""
        self._append_bytes(_pack(self._code, v))

    def extend(self, bb, /):
        """Append items to the end of the array."""
        if isinstance(bb, array):
            if bb._code != self._code:
                raise TypeError("can only extend with array of same kind")
            self._append_bytes(bb._data[:] if bb is self else bb._data)
            return
        code = self._code
        if type(bb) is list or type(bb) is tuple or type(bb) is range:
            # No code of the program runs between two items, unless an item
            # is converted by one; those are packed in the same order.
            raw, error = _pack_list(code, list(bb))
            self._append_bytes(raw)
            if error is not None:
                raise error
            return
        for value in bb:
            self._append_bytes(_pack(code, value))

    def insert(self, i, v, /):
        """Insert a new item v into the array before position i."""
        position = _index(i)
        raw = _pack(self._code, v)
        length = len(self._data) // self._size
        if position < 0:
            position = max(position + length, 0)
        elif position > length:
            position = length
        self._splice(position, position, raw)

    def pop(self, i=-1, /):
        """Return the i-th element and delete it from the array.

        i defaults to -1.
        """
        position = _index(i)
        length = len(self._data) // self._size
        if length == 0:
            raise IndexError("pop from empty array")
        if position < 0:
            position += length
        if position < 0 or position >= length:
            raise IndexError("pop index out of range")
        value = self._item(position)
        self._splice(position, position + 1, b"")
        return value

    def remove(self, v, /):
        """Remove the first occurrence of v in the array."""
        values = self.tolist()
        try:
            position = values.index(v)
        except ValueError:
            position = -1
        if position < 0:
            raise ValueError("array.remove(x): x not in array")
        self._splice(position, position + 1, b"")

    def index(self, v, start=0, stop=_MAXSIZE, /):
        """Return index of first occurrence of v in the array.

        Raise ValueError if the value is not present.
        """
        length = len(self._data) // self._size
        start = _slice_position(start, length)
        stop = _slice_position(stop, length)
        position = start
        for value in self.tolist()[start:stop]:
            if value == v:
                return position
            position += 1
        raise ValueError("array.index(x): x not in array")

    def count(self, v, /):
        """Return number of occurrences of v in the array."""
        return self.tolist().count(v)

    def reverse(self, /):
        """Reverse the order of the items in the array."""
        size = self._size
        data = self._data
        if not data:
            return
        raw = data[::-1]
        for column in range(size):
            data[column::size] = raw[size - 1 - column::size]

    def clear(self, /):
        """Remove all items from the array."""
        self._splice(0, len(self._data) // self._size, b"")

    def byteswap(self, /):
        """Byteswap all items of the array.

        If the items in the array are not 1, 2, 4, 8 or 16 bytes in size,
        RuntimeError is raised.  Note, that for complex types the order of
        components (the real part, followed by imaginary part) is preserved.
        """
        width = self._size
        if self._kind == _COMPLEX:
            width //= 2
        data = self._data
        if width == 1 or not data:
            return
        raw = data[:]
        for column in range(width):
            data[column::width] = raw[width - 1 - column::width]

    def buffer_info(self, /):
        """Return a tuple (address, length) giving the current memory address and the length in items of the buffer used to hold array's contents.

        The length should be multiplied by the itemsize attribute to
        calculate the buffer length in bytes.
        """
        data = self._data
        if not data:
            return (0, 0)
        return (ptr_to_int(_data_address(data)), len(data) // self._size)

    def tolist(self, /):
        """Convert array to an ordinary list with the same items."""
        values = self._items().tolist()
        if self._kind == _TEXT:
            return [chr(point) for point in values]
        return values

    def fromlist(self, list, /):
        """Append items to array from list."""
        if type(list) is not _List and not isinstance(list, _List):
            raise TypeError("arg must be list")
        if not list:
            return
        length = len(list)
        self._resizable()
        raw, error = _pack_list(self._code, list)
        if error is not None:
            raise error
        if len(list) != length:
            raise RuntimeError("list changed size during iteration")
        self._append_bytes(raw)

    def tobytes(self, /):
        """Convert the array to an array of machine values and return the bytes representation."""
        return bytes(self._data)

    def frombytes(self, buffer, /):
        """Appends items from the string, interpreting it as an array of machine values, as if it had been read from a file using the fromfile() method."""
        if buffer is self:
            buffer = self._data[:]
        if not isinstance(buffer, (bytes, bytearray)):
            try:
                view = memoryview(buffer)
            except TypeError:
                raise TypeError(f"a bytes-like object is required, not '{type(buffer).__name__}'") from None
            buffer = view.tobytes()
            view.release()
        if len(buffer) % self._size:
            raise ValueError("bytes length not a multiple of item size")
        self._append_bytes(buffer)

    def tofile(self, f, /):
        """Write all items (as machine values) to the file object f."""
        data = self._data
        for at in range(0, len(data), _BLOCK):
            f.write(bytes(data[at:at + _BLOCK]))

    def fromfile(self, f, n, /):
        """Read n objects from the file object f and append them to the end of the array."""
        count = _index(n)
        if count < 0:
            raise ValueError("negative count")
        size = count * self._size
        raw = f.read(size)
        if not isinstance(raw, bytes):
            raise TypeError("read() didn't return bytes")
        self.frombytes(raw)
        if len(raw) != size:
            raise EOFError("read() didn't return enough bytes")

    def tounicode(self, /):
        """Extends this array with data from the unicode string ustr.

        Convert the array to a unicode string.  The array must be a unicode
        type array; otherwise a ValueError is raised.  Use
        array.tobytes().decode() to obtain a unicode string from an array of
        some other type.
        """
        if self._kind != _TEXT:
            raise ValueError("tounicode() may only be called on unicode type arrays ('u' or 'w')")
        if self._size == 2:
            return bytes(self._data).decode("utf-16-le", "surrogatepass")
        if self._code == "w":
            return _decoded(self._data)
        points = self._items().tolist()
        for point in points:
            if point > 0x10FFFF:
                raise ValueError(f"character U+{point:x} is not in range [U+0000; U+10ffff]")
        return "".join([chr(point) for point in points])

    def fromunicode(self, ustr, /):
        """Extends this array with data from the unicode string ustr.

        The array must be a unicode type array; otherwise a ValueError is
        raised.  Use array.frombytes(ustr.encode(...)) to append Unicode
        data to an array of some other type.
        """
        if not isinstance(ustr, str):
            raise TypeError("fromunicode() argument must be str, not " + _shown(ustr))
        if self._kind != _TEXT:
            raise ValueError("fromunicode() may only be called on unicode type arrays ('u' or 'w')")
        if self._size == 2:
            self._append_bytes(ustr.encode("utf-16-le", "surrogatepass"))
            return
        raw = bytearray(4 * len(ustr))
        view = memoryview(raw).cast("I")
        at = 0
        for character in ustr:
            view[at] = ord(character)
            at += 1
        view.release()
        self._append_bytes(raw)

    # ---- copies ----

    def __copy__(self, /):
        """Return a copy of the array."""
        return self._like(self._data[:])

    def __deepcopy__(self, unused, /):
        """Return a copy of the array."""
        return self._like(self._data[:])

    def __reduce_ex__(self, value, /):
        """Return state information for pickling."""
        if not isinstance(value, int):
            raise TypeError("__reduce_ex__ argument should be an integer")
        state = getattr(self, "__dict__", None)
        if value < 3:
            return (type(self), (self._code, self.tolist()), state)
        return (_array_reconstructor,
                (type(self), self._code, _DESCRIPTIONS[self._code][3], bytes(self._data)), state)

    __class_getitem__ = classmethod(_GenericAlias)


_List = list
ArrayType = array
_MutableSequence.register(array)


def _position(key):
    try:
        position = _index(key)
    except TypeError:
        if hasattr(type(key), "__index__"):
            raise
        raise TypeError("array indices must be integers") from None
    if position > _MAXSIZE or position < -_MAXSIZE - 1:
        raise IndexError("cannot fit 'int' into an index-sized integer")
    return position


def _count(value):
    try:
        count = _index(value)
    except TypeError:
        raise TypeError(f"can't multiply sequence by non-int of type '{type(value).__name__}'") from None
    return max(count, 0)


def _take(data, size, positions):
    """The items at ``positions``, a range with any step."""
    count = len(positions)
    out = bytearray(count * size)
    if count:
        step = positions.step * size
        for column in range(size):
            first = positions[0] * size + column
            last = positions[-1] * size + column
            if step > 0:
                out[column::size] = data[first:last + 1:step]
            else:
                out[column::size] = data[last:first + 1:-step][::-1]
    return out


class arrayiterator:
    __slots__ = ("_array", "_at")

    def __init__(self, items, at=0):
        self._array = items
        self._at = at

    def __iter__(self):
        return self

    def __next__(self):
        items = self._array
        if items is not None:
            at = self._at
            if at < len(items._data) // items._size:
                self._at = at + 1
                return items._item(at)
            self._array = None
        raise StopIteration

    def __reduce__(self):
        """Return state information for pickling."""
        items = self._array
        if items is None:
            return (iter, ((),))
        return (iter, (items,), self._at)

    def __setstate__(self, state, /):
        """Set state information for unpickling."""
        at = _index(state)
        items = self._array
        if items is not None:
            self._at = min(max(at, 0), len(items))


# The formats of _array_reconstructor: (item size, typecode or codec) by code.
# An odd code is the big-endian form of the one before it. The sizes of the
# two text formats are the ones the C module checks.
_MACHINE_FORMATS = (
    (1, "B"), (1, "b"), (2, "H"), (2, "h"), (4, "I"), (4, "i"), (8, "Q"), (8, "q"),
    (4, "f"), (8, "d"), (4, "utf-16"), (8, "utf-32"), (8, "Zf"), (16, "Zd"), (2, "e"),
)


def _array_reconstructor(arraytype, typecode, mformat_code, items, /):
    """Internal. Used for pickling support."""
    if not isinstance(typecode, str):
        raise TypeError("_array_reconstructor() argument 2 must be str, not " + _shown(typecode))
    code = _index(mformat_code)
    if not isinstance(arraytype, type):
        raise TypeError("first argument must be a type object, not " + type(arraytype).__name__)
    if not issubclass(arraytype, array):
        raise TypeError(arraytype.__name__ + " is not a subtype of array.array")
    if typecode not in _DESCRIPTIONS:
        raise ValueError("second argument must be a valid type code")
    if code < 0 or code > 27:
        raise ValueError("third argument must be a valid machine format code.")
    if not isinstance(items, bytes):
        raise TypeError("fourth argument should be bytes, not " + type(items).__name__)
    if code == _DESCRIPTIONS[typecode][3]:
        return arraytype.__new__(arraytype, typecode, items)
    if code < 2:
        size, layout = _MACHINE_FORMATS[code]
        return arraytype.__new__(arraytype, layout, items)
    size, layout = _MACHINE_FORMATS[code // 2 + 1]
    if len(items) % size:
        raise ValueError("string length not a multiple of item size")
    if code >= 18 and code <= 21:
        return arraytype.__new__(arraytype, typecode, items.decode(layout + ("-be" if code & 1 else "-le")))
    values = array(layout, items)
    if code & 1:
        values.byteswap()
    if layout in "HhIiQq":
        # An int format is kept, whatever type code was asked for.
        return arraytype.__new__(arraytype, layout, values.tobytes())
    return arraytype.__new__(arraytype, typecode, values.tolist())
