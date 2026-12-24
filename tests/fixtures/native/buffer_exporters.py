"""Classes with ``__buffer__`` where a function takes any bytes-like object."""
import array, binascii, hashlib, io, zlib


class Exporter:
    def __init__(self, data): self.data = data
    def __buffer__(self, flags): return memoryview(self.data)


class Failing:
    def __buffer__(self, flags): raise ValueError("no buffer today")


class Wrong:
    def __buffer__(self, flags): return b"bytes"


def r(f, *a):
    try: print(f(*a))
    except Exception as e: print(type(e).__name__, e)


numbers = array.array("H", [1, 2, 3]); text = Exporter(b"text")
for value in (numbers, text, Exporter(bytearray(b"mutable")), Failing(), Wrong(), object(), 5, "text", None):
    r(b"-".join, [b"a", value, bytearray(b"b")]); r(b"".join, (value,)); r(bytearray(b"+").join, iter([value, value]))
    r(zlib.crc32, value); r(zlib.adler32, value); r(lambda: hashlib.sha256(value).hexdigest()[:16]); r(binascii.hexlify, value)
    stream = io.BytesIO(); r(stream.write, value); print(stream.getvalue())
join = b", ".join
r(join, [text, numbers, memoryview(b"abcdef")[::2]]); r(join, [memoryview(numbers), text]); r(join, []); r(join, 5)
items = [text] * 3; print(b"|".join(items), b"".join([numbers] * 2) == numbers.tobytes() * 2)
released = memoryview(b"abc"); released.release(); r(join, [released])
