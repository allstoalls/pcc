"""CPython's ``marshal``.

``dumps`` writes format version 6 without back references, so CPython reads
what it writes; ``loads`` reads every version, references included. A code
object is the exception: that of source which ``compile`` read has pcc's own
instructions (``stored`` in :mod:`_pcc_compile`), which CPython cannot read. A
code object of CPython or of a compiled function is refused.

``struct`` is imported where a float is written or read, and the module of
``frozendict`` where one is read: a program has them when its own source names
this module, and not when only importlib does.
"""

# CPython has these functions in C.
__pcc_builtin_functions__ = True

version = 6

_REF = 0x80
_DEPTH = 2000
# After the type byte of a code object; CPython has an argument count there.
_OWN_CODE = b"\xff\xff\xff\xff"


class _Writer:
    def __init__(self, version, allow_code):
        self.parts = []
        self.version = version
        self.binary = version > 1   # floats; those of code objects are text
        self.allow_code = allow_code

    def size(self, count):
        if count > 0x7FFFFFFF:
            raise ValueError("unmarshallable object")
        self.parts.append(count.to_bytes(4, "little", signed=True))

    def text(self, value):
        data = value.encode("utf-8", "surrogatepass")
        if self.version >= 4 and value.isascii():
            if len(data) < 256:
                self.parts.append(b"z" + bytes((len(data),)))
            else:
                self.parts.append(b"a")
                self.size(len(data))
        else:
            self.parts.append(b"u")
            self.size(len(data))
        self.parts.append(data)

    def number(self, value):
        if -0x80000000 <= value <= 0x7FFFFFFF:
            self.parts.append(b"i" + value.to_bytes(4, "little", signed=True))
            return
        digits = []
        rest = abs(value)
        while rest:
            digits.append(rest & 0x7FFF)
            rest >>= 15
        self.parts.append(b"l")
        self.size(-len(digits) if value < 0 else len(digits))
        for digit in digits:
            self.parts.append(digit.to_bytes(2, "little"))

    def items(self, code, values, depth):
        self.parts.append(code)
        self.size(len(values))
        for value in values:
            self.value(value, depth)

    def real(self, value):
        if self.binary:
            import struct
            return struct.pack("<d", value)
        text = format(value, ".17g").encode("ascii")
        return bytes((len(text),)) + text

    def value(self, value, depth):
        depth += 1
        if depth > _DEPTH:
            raise ValueError("object too deeply nested to marshal")
        kind = type(value)
        if value is None:
            self.parts.append(b"N")
        elif value is StopIteration:
            self.parts.append(b"S")
        elif value is Ellipsis:
            self.parts.append(b".")
        elif kind is bool:
            self.parts.append(b"T" if value else b"F")
        elif kind is int:
            self.number(value)
        elif kind is float:
            self.parts.append(b"g" if self.binary else b"f")
            self.parts.append(self.real(value))
        elif kind is complex:
            self.parts.append(b"y" if self.binary else b"x")
            self.parts.append(self.real(value.real))
            self.parts.append(self.real(value.imag))
        elif kind is str:
            self.text(value)
        elif kind is bytes:
            self.parts.append(b"s")
            self.size(len(value))
            self.parts.append(value)
        elif kind is tuple:
            if self.version >= 4 and len(value) < 256:
                self.parts.append(b")" + bytes((len(value),)))
                for item in value:
                    self.value(item, depth)
            else:
                self.items(b"(", value, depth)
        elif kind is list:
            self.items(b"[", value, depth)
        elif kind is dict or kind.__name__ == "frozendict" and kind.__module__ == "builtins":
            if kind is not dict and self.version < 6:
                raise ValueError("unmarshallable object")
            self.parts.append(b"{" if kind is dict else b"}")
            for key, item in value.items():
                self.value(key, depth)
                self.value(item, depth)
            self.parts.append(b"0")
        elif kind is set or kind is frozenset:
            # CPython writes the items in the order of their own encodings.
            written = []
            for item in value:
                part = _Writer(self.version, self.allow_code)
                part.binary = self.binary
                part.value(item, depth)
                written.append(b"".join(part.parts))
            self.parts.append(b"<" if kind is set else b">")
            self.size(len(written))
            self.parts.extend(sorted(written))
        elif kind is slice:
            if self.version < 5:
                raise ValueError("unmarshallable object")
            self.parts.append(b":")
            for item in (value.start, value.stop, value.step):
                self.value(item, depth)
        elif kind.__name__ == "code" and hasattr(kind, "co_code"):
            if not self.allow_code:
                raise ValueError("marshalling code objects is disallowed")
            if not hasattr(value, "_ops"):
                raise NotImplementedError("the code object of a compiled function cannot be marshalled")
            from _pcc_compile import stored

            self.parts.append(b"c" + _OWN_CODE)
            binary = self.binary
            self.binary = False
            self.value(stored(value), depth)
            self.binary = binary
        else:
            try:
                data = memoryview(value).tobytes()
            except TypeError:
                raise ValueError("unmarshallable object") from None
            self.parts.append(b"s")
            self.size(len(data))
            self.parts.append(data)


_END = object()


class _Reader:
    def __init__(self, read, allow_code):
        self.read = read
        self.seen = []
        self.allow_code = allow_code

    def take(self, count):
        data = self.read(count)
        if len(data) < count:
            raise EOFError("marshal data too short")
        return data

    def size(self):
        return int.from_bytes(self.take(4), "little", signed=True)

    def real(self):
        import struct
        return struct.unpack("<d", self.take(8))[0]

    def length(self, what):
        count = self.size()
        if count < 0:
            raise ValueError("bad marshal data (" + what + " size out of range)")
        return count

    def keep(self, flagged, value):
        if flagged:
            self.seen.append(value)
        return value

    def item(self, depth):
        value = self.value(depth)
        if value is _END:
            raise TypeError("NULL object in marshal data for unknown type")
        return value

    def frozen(self, make, count, flagged, depth):
        # A tuple may be named by a reference before its items are read.
        index = len(self.seen)
        if flagged:
            self.seen.append(None)
        value = make([self.item(depth) for _ in range(count)])
        if flagged:
            self.seen[index] = value
        return value

    def value(self, depth):
        depth += 1
        if depth > _DEPTH:
            raise ValueError("recursion limit exceeded")
        code = self.read(1)
        if not code:
            raise EOFError("EOF read where object expected")
        flagged = bool(code[0] & _REF)
        kind = bytes((code[0] & ~_REF,))
        if kind == b"0":
            return _END
        if kind == b"N":
            return None
        if kind == b"S":
            return StopIteration
        if kind == b".":
            return Ellipsis
        if kind == b"F":
            return False
        if kind == b"T":
            return True
        if kind == b"i":
            return self.keep(flagged, self.size())
        if kind == b"l":
            count = self.size()
            value = 0
            data = self.take(2 * abs(count))
            digits = [int.from_bytes(data[at:at + 2], "little") for at in range(0, len(data), 2)]
            for digit in reversed(digits):
                if digit > 0x7FFF:
                    raise ValueError("bad marshal data (digit out of range in long)")
                value = value << 15 | digit
            if digits and not digits[-1]:
                raise ValueError("bad marshal data (unnormalized long data)")
            return self.keep(flagged, -value if count < 0 else value)
        if kind == b"g":
            return self.keep(flagged, self.real())
        if kind == b"f":
            return self.keep(flagged, float(self.take(self.take(1)[0])))
        if kind == b"y":
            real = self.real()
            return self.keep(flagged, complex(real, self.real()))
        if kind == b"x":
            real = float(self.take(self.take(1)[0]))
            return self.keep(flagged, complex(real, float(self.take(self.take(1)[0]))))
        if kind == b"s":
            return self.keep(flagged, self.take(self.length("bytes object")))
        if kind == b"z" or kind == b"Z":
            return self.keep(flagged, self.take(self.take(1)[0]).decode("ascii"))
        if kind == b"a" or kind == b"A":
            return self.keep(flagged, self.take(self.length("string")).decode("ascii"))
        if kind == b"u" or kind == b"t":
            return self.keep(flagged, self.take(self.length("string")).decode("utf-8", "surrogatepass"))
        if kind == b")":
            return self.frozen(tuple, self.take(1)[0], flagged, depth)
        if kind == b"(":
            return self.frozen(tuple, self.length("tuple"), flagged, depth)
        if kind == b"[":
            made = self.keep(flagged, [])
            for _ in range(self.length("list")):
                made.append(self.item(depth))
            return made
        if kind == b"<":
            made = self.keep(flagged, set())
            for _ in range(self.length("set")):
                made.add(self.item(depth))
            return made
        if kind == b">":
            return self.frozen(frozenset, self.length("set"), flagged, depth)
        if kind == b"{" or kind == b"}":
            index = len(self.seen)
            made = self.keep(flagged, {})
            while True:
                key = self.value(depth)
                if key is _END:
                    break
                made[key] = self.item(depth)
            if kind == b"}":
                from _pcc_frozendict import frozendict
                made = frozendict(made)
                if flagged:
                    self.seen[index] = made
            return made
        if kind == b":":
            return self.frozen(lambda parts: slice(*parts), 3, flagged, depth)
        if kind == b"r":
            index = self.size()
            if index < 0 or index >= len(self.seen):
                raise ValueError("bad marshal data (invalid reference)")
            return self.seen[index]
        if kind == b"c":
            if not self.allow_code:
                raise ValueError("unmarshalling code objects is disallowed")
            if self.take(4) != _OWN_CODE:
                raise NotImplementedError("a compiled program cannot load a CPython code object")
            try:
                from _pcc_compile import restored
            except ImportError:
                raise NotImplementedError(
                    "this program was compiled without what runs source; one that names exec has it") from None
            values = self.item(depth)
            try:
                return self.keep(flagged, restored(values))
            except (IndexError, TypeError, ValueError):
                raise ValueError("bad marshal data (code object)") from None
        raise ValueError("bad marshal data (unknown type code)")


def dumps(value, version=version, /, *, allow_code=True):
    """Return the bytes object that would be written to a file by dump()."""
    writer = _Writer(version, allow_code)
    writer.value(value, 0)
    return b"".join(writer.parts)


def dump(value, file, version=version, /, *, allow_code=True):
    """Write the value on the open file."""
    return file.write(dumps(value, version, allow_code=allow_code))


def load(file, /, *, allow_code=True):
    """Read one value from the open file and return it."""
    value = _Reader(file.read, allow_code).value(0)
    if value is _END:
        raise TypeError("NULL object in marshal data for object")
    return value


def loads(bytes, /, *, allow_code=True):
    """Convert the bytes-like object to a value."""
    data = memoryview(bytes).tobytes()
    position = 0

    def read(count):
        nonlocal position
        part = data[position:position + count]
        position += count
        return part

    value = _Reader(read, allow_code).value(0)
    if value is _END:
        raise TypeError("NULL object in marshal data for object")
    return value
