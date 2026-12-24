"""Streams of the io module around other objects and in memory."""
import io
for cls in (io.StringIO, io.BytesIO):
    x = "a\nb\nc" if cls is io.StringIO else b"a\nb\nc"
    s = cls(x)
    print(s.readline(), s.read(), s.seek(0), list(s), s.getvalue(), s.tell(), s.seek(1), s.truncate(), s.getvalue(), isinstance(s, io.IOBase))
    with s: pass
    try: s.read()
    except ValueError as e: print(e)
raw = io.BytesIO(b"one\r\ntwo\rthree\n")
t = io.TextIOWrapper(raw, encoding="latin-1")
print(t, list(t), t.newlines)
r = io.BufferedReader(io.BytesIO(b"abcdef"), 4)
print(r.peek(1), r.read(2), r.read1(10), r.read(), r.tell(), r)
w = io.BufferedWriter(b := io.BytesIO(), 4)
print(w.write(b"ab"), b.getvalue(), w.write(b"cdef"), b.getvalue(), w.flush(), b.getvalue())
print(io.IncrementalNewlineDecoder(None, True).decode("a\r\nb\rc\r", final=True))
class R(io.RawIOBase):
    def __init__(self): self.d = [b"ab", b"c\nd", b""]
    def readable(self): return True
    def readinto(self, b):
        x = self.d.pop(0) if self.d else b""; b[:len(x)] = x; return len(x)
print(io.BufferedReader(R()).readlines(), io.TextIOWrapper(io.BufferedReader(R())).read())
for a in (("x", "q"), ("x", "rw"), ("x", "rb", 1, "utf-8")):
    try: io.open(*a)
    except ValueError as e: print(e)
try: io.TextIOWrapper(io.BytesIO(), newline="z")
except ValueError as e: print(e)
print(sorted(n for n in io.__all__), io.SEEK_END, io.DEFAULT_BUFFER_SIZE, io.text_encoding(None))
f = io.BufferedReader(io.BytesIO(bytes(range(65, 91)) * 40), 100)
for size in (3, 0, 7, 99, 100, 101, 250, 0, 1000):
    for method in (f.readinto, f.readinto1):
        ba = bytearray(size); n = method(ba); print(size, n, bytes(ba[:n])[:4], bytes(ba[:n])[-4:], f.tell())
