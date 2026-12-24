"""gzip and the compression package: files, headers, seeking and errors."""
import builtins, gzip, io, os, struct, sys, tempfile, warnings, zlib
import compression, compression.bz2, compression.gzip, compression.lzma, compression.zlib
from compression._common import _streams


def r(f, *a, **k):
    try: print(repr(f(*a, **k))[:160])
    except Exception as e: print(type(e).__module__, type(e).__qualname__, str(e).replace(folder, "<folder>"))


folder = tempfile.mkdtemp(); name = os.path.join(folder, "words.txt.gz")
print(gzip.__all__, gzip.FTEXT, gzip.FHCRC, gzip.FEXTRA, gzip.FNAME, gzip.FCOMMENT, gzip.READ, gzip.WRITE, gzip.READ_BUFFER_SIZE, _streams.BUFFER_SIZE)
print(compression.gzip.open is gzip.open, compression.zlib.compress is zlib.compress, compression.bz2.__name__, compression.lzma.LZMAFile.__name__, gzip.BadGzipFile.__mro__, gzip.GzipFile.__mro__)
text = b"".join(b"%d words on this line\n" % (i * i % 1009) for i in range(6000))

# one-shot
for level in range(10):
    c = gzip.compress(text, level); print(c[:10], gzip.decompress(c) == text, end=" ")
print(gzip.compress(b"abc", mtime=12345)[:10], gzip.compress(b"abc", 9, mtime=2 ** 32 - 1)[:10], gzip.compress(b"", 0), gzip.decompress(b""))
r(gzip.compress, b"abc", mtime=2 ** 32); r(gzip.compress, b"abc", mtime=-1); r(gzip.compress, "abc"); r(gzip.compress, b"abc", 10)
two = gzip.compress(b"first ") + gzip.compress(b"second"); print(gzip.decompress(two), gzip.decompress(two + b"\0" * 20), gzip.decompress(bytearray(two)))
bad = bytearray(gzip.compress(text))
for data in (b"x", b"no gzip file", two + b"tail", bytes(bad[:5]), bytes(bad[:-1]), bytes(bad[:-9]), bytes(bad[:-8]) + b"\0" * 8, bytes(bad[:-4]) + b"\1\0\0\0", b"\x1f\x8b\x07" + bytes(bad[3:]), b"\x1f\x8b\x08\x04\0\0\0\0\0\0\5\0ab"):
    r(gzip.decompress, data); r(lambda: len(gzip.GzipFile(fileobj=io.BytesIO(data)).read()))

# headers
header = b"\x1f\x8b\x08" + bytes([gzip.FEXTRA | gzip.FNAME | gzip.FCOMMENT | gzip.FHCRC]) + struct.pack("<LBB", 77, 0, 3) + struct.pack("<H", 4) + b"extr" + b"name\0" + b"comment\0"
body = zlib.compress(b"payload", 9, -15) + struct.pack("<LL", zlib.crc32(b"payload"), 7)
r(gzip.decompress, header + b"\0\0" + body); header += struct.pack("<H", zlib.crc32(header) & 0xFFFF)
print(gzip.decompress(header + body)); g = gzip.GzipFile(fileobj=io.BytesIO(header + body)); print(g.mtime, g.read(), g.mtime, g.name, g.mode)

# files
with gzip.open(name, "wb", compresslevel=6) as f:
    print(type(f).__name__, f.writable(), f.readable(), f.seekable(), f.mode, f.fileno() > 2, f.tell(), f.write(text), f.write(memoryview(b"more\n")), f.write(b""), f.tell(), f.seek(f.tell() + 3), f.flush(), f.closed, f.name == name)
    r(f.read); r(f.peek, 1); r(f.read1); r(f.readinto, bytearray(3)); r(f.seek, 0); r(f.write, "text"); r(f.rewind)
print(f.closed, f.fileobj, f.close()); r(f.write, b"x"); r(f.read); r(f.flush)
with open(name, "rb") as raw: start = raw.read(20); print(start[:4], start[8:10], start[10:20])
with gzip.open(name) as f:
    print(f.read(10), f.read(0), f.peek(4)[:4], f.read1(5), f.tell(), f.readline(), f.readlines(30), f.seek(-5, 1), f.seek(3), f.read(4), f.readinto(bytearray(7)), f.mtime == struct.unpack("<L", start[4:8])[0])
    print(f.seek(len(text)), f.read(), f.read(), f.tell(), f.seek(10 ** 7), f.rewind(), f.tell(), f.readable(), f.writable(), f.mode)
    r(f.write, b"x"); r(f.seek, 0, 2); r(f.seek, 1, 5); print(sum(map(len, f)))
with gzip.open(name, "ab") as f: f.write(b"appended\n")
with gzip.open(name, "rt", encoding="ascii", newline="\n") as f: lines = f.readlines(); print(type(f).__name__, len(lines), lines[0], repr(lines[-1]), f.encoding)
with gzip.open(name, "wt", 1, "utf-16", "strict", "\r\n") as f: print(f.write("one\ntwo é\n"))
print(gzip.open(name).read(), gzip.open(name, "rt", encoding="utf-16").read())
r(gzip.open, name, "xb"); os.remove(name)
with gzip.open(name, "xb") as f: f.write(b"new")
print(gzip.open(name).read()); r(gzip.open, name + "nothing"); r(gzip.open, name, "rw"); r(gzip.open, name, "rbt"); r(gzip.open, name, "rb", encoding="ascii"); r(gzip.open, name, "rb", errors="x"); r(gzip.open, name, "rb", newline=""); r(gzip.open, 3.5); r(gzip.GzipFile, name, "rU"); r(gzip.GzipFile, name, "wz"); r(gzip.GzipFile); r(gzip.open, name, "wb", 11)

# file objects and names
raw = io.BytesIO()
with gzip.GzipFile("inner.gz", "wb", 9, raw, mtime=0) as f: f.write(b"abc"); print(f.name, f.myfileobj)
print(raw.closed, raw.getvalue()[:16]); raw = io.BytesIO()
with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=5.7) as f: f.write(bytearray(b"abcd"))
print(raw.getvalue()[:12], gzip.GzipFile(fileobj=io.BytesIO(raw.getvalue())).read()); raw = io.BytesIO()
with gzip.GzipFile("naïve €.gz", "wb", fileobj=raw, mtime=0) as f: pass
print(raw.getvalue()[:14]); raw = io.BytesIO()
with gzip.GzipFile("naïve", "wb", fileobj=raw, mtime=0) as f: pass
print(raw.getvalue()[:18])
class Plain:
    def __init__(self): self.data = []
    def write(self, b): self.data.append(bytes(b)); return len(b)
    def flush(self): self.data.append("flush")
plain = Plain()
with gzip.GzipFile(fileobj=plain, mode="w", mtime=0) as f: print(f.name, f.write(b"q" * 10), f.flush())
print(plain.data[0], "flush" in plain.data)
with warnings.catch_warnings(record=True) as seen:
    warnings.simplefilter("always"); f = gzip.GzipFile(fileobj=io.BytesIO()); print(f.mode); f.close()
    class Named(io.BytesIO): mode = "wb"; name = "n"
    f = gzip.GzipFile(fileobj=Named()); print(f.mode, f.name); f.close()
    print([(w.category.__name__, str(w.message)) for w in seen])
class Slow(io.RawIOBase):
    def __init__(self, data): self.data = data
    def readable(self): return True
    def readinto(self, b): n = len(self.data[:1]); b[:n] = self.data[:n]; self.data = self.data[1:]; return n
print(gzip.GzipFile(fileobj=io.BufferedReader(Slow(two))).read(), io.TextIOWrapper(gzip.GzipFile(fileobj=io.BytesIO(two))).read(), io.BufferedReader(gzip.GzipFile(fileobj=io.BytesIO(two))).read(4))
p = gzip._PaddedFile(io.BytesIO(b"tail"), b"front"); print(p.read(3), p.read(4), p.prepend(b"zz"), p.read(9), p.seekable())
d = _streams.DecompressReader(io.BytesIO(zlib.compress(text)), zlib._ZlibDecompressor, trailing_error=zlib.error); print(d.readable(), d.seekable(), d.read(5), d.tell(), d.seek(20), d.read(4), len(d.readall()), d.seek(-4, 2), d.read(), d.close(), d.closed)
r(d.read)

for n in os.listdir(folder): os.remove(os.path.join(folder, n))
os.rmdir(folder)
