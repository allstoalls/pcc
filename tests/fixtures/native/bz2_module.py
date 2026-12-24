"""bz2 and _bz2: one-shot calls, streams, files and errors."""
import array, bz2, copy, io, os, tempfile, _bz2


def r(f, *a, **k):
    try: print(repr(f(*a, **k))[:160])
    except Exception as e: print(type(e).__module__, type(e).__qualname__, str(e).replace(folder, "<folder>"))


folder = tempfile.mkdtemp(); name = os.path.join(folder, "words.bz2")
print(bz2.__all__, sorted(n for n in dir(_bz2) if n[:1] != "_"), bz2.BZ2Compressor, bz2.BZ2Decompressor, bz2.BZ2File.__mro__)
text = b"".join(b"%d words on this line\n" % (i * i % 1009) for i in range(6000))
for level in (1, 5, 9): c = bz2.compress(text, level); print(c[:4], len(c) < len(text), bz2.decompress(c) == text)
print(bz2.compress(b"").hex(), bz2.decompress(b""), bz2.decompress(bz2.compress(b"")), bz2.decompress(bz2.compress(b"one ") + bz2.compress(b"two") + b"trailing"))
for data in (bytearray(text), memoryview(text), array.array("i", range(500))): print(bz2.decompress(bytearray(bz2.compress(data))) == bytes(data))
c = bz2.compress(text)
for data in (b"x", b"garbage data", c[:-1], c[:10], c[:20] + b"\xff\xff" + c[22:], b"BZh0" + c[4:]): r(lambda: len(bz2.decompress(data)))
r(bz2.compress, b"", 0); r(bz2.compress, b"", 10); r(bz2.compress, b"", "1"); r(bz2.compress, "text"); r(bz2.decompress, "text"); r(bz2.compress, b"", 1 << 40); r(bz2.compress, b"", 1.5)

k = bz2.BZ2Compressor(3); out = b"".join(k.compress(text[i:i + 9999]) for i in range(0, len(text), 9999)); out += k.flush(); print(bz2.decompress(out) == text)
r(k.compress, b"x"); r(k.flush); r(bz2.BZ2Compressor().compress, "x"); print(bz2.BZ2Compressor().compress(b""), bz2.decompress(bz2.BZ2Compressor().flush()))
d = bz2.BZ2Decompressor(); print(d.eof, d.needs_input, d.unused_data, b"".join(d.decompress(out[i:i + 7]) for i in range(0, len(out), 7)) == text, d.eof, d.needs_input, d.unused_data)
r(d.decompress, b"x"); d = bz2.BZ2Decompressor(); print(len(d.decompress(out + b"after")), d.unused_data, d.eof)
d = bz2.BZ2Decompressor(); sizes = []; feed = out + b"more"
while not d.eof: sizes.append((len(d.decompress(feed, max_length=40000)), d.needs_input)); feed = b""
print(sizes, d.unused_data)
d = bz2.BZ2Decompressor(); print(d.decompress(out[:50], 0), d.needs_input, d.decompress(out[50:100], 5), d.needs_input, d.decompress(out[100:], 9), d.needs_input, len(d.decompress(b"", 60000)), d.needs_input, len(d.decompress(b"")), d.eof)
d = bz2.BZ2Decompressor(); r(d.decompress, b"wrong header"); print(d.needs_input, d.eof); r(d.decompress, b""); r(d.decompress, "x"); r(d.decompress, b"", "x")
for o in (bz2.BZ2Compressor(), bz2.BZ2Decompressor()):
    cls = type(o); print(cls, cls.__module__, sorted(n for n in dir(o) if n[:1] != "_")); r(copy.copy, o); r(lambda: type("Sub", (cls,), {}))

# files
with bz2.open(name, "wb", 4) as f:
    print(type(f).__name__, f.mode, f.name == name, f.write(text), f.write(memoryview(b"end\n")), f.writelines([b"a\n", b"b\n"]), f.tell(), f.writable(), f.readable(), f.seekable(), f.fileno() > 2, f.closed)
    r(f.read); r(f.seek, 0); r(f.write, "x"); r(f.peek); r(f.writelines, ["x"])
print(f.closed, f.close()); r(f.write, b"x"); r(f.fileno); r(lambda: f.name); r(lambda: f.mode)
with bz2.BZ2File(name) as f:
    print(f.read(5), f.read(0), f.peek()[:3], f.read1(4), f.readinto(bytearray(8)), f.readline(), f.readline(3), f.readlines(40), f.tell(), f.seek(2), f.read(3), f.seek(-3, 2), f.read(), f.read(), f.seek(-4, 1), f.read(9), f.mode)
    r(f.write, b"x"); r(f.seek, 0, 9); f.seek(0); print(sum(map(len, f)), f.closed)
with bz2.open(name, "at", encoding="utf-8", newline="\r\n") as f: print(f.write("é\n"))
with bz2.open(name, "rt", encoding="utf-8", newline="") as f: print(f.readlines()[-3:])
with open(name, "ab") as f: f.write(b"trailing")
print(bz2.open(name).read()[-6:]); os.remove(name)
with bz2.BZ2File(name, "x") as f: f.write(b"new")
raw = open(name, "rb"); f = bz2.BZ2File(raw); print(f.read(), f.name == name, f.close(), raw.closed); raw.close(); r(bz2.BZ2File, name, "x"); r(bz2.open, name + "none")
r(bz2.BZ2File, name, "z"); r(bz2.BZ2File, name, "rb", compresslevel=0); r(bz2.BZ2File, 3.5); r(bz2.open, name, "rbt"); r(bz2.open, name, "rb", encoding="x"); r(bz2.open, name, "rb", errors="x"); r(bz2.open, name, "rb", newline="x")
r(bz2.BZ2File(io.BytesIO(out[:-3])).read); r(bz2.BZ2File(io.BytesIO(b"junk")).read); f = bz2.BZ2File(io.BytesIO(out)); print(f.read1(-1)[:6], f.seekable(), hasattr(f, "name")); r(f.fileno)
raw = io.BytesIO(); f = bz2.BZ2File(raw, "w"); print(f.write(b"kept"), f.close(), bz2.decompress(raw.getvalue()))
os.remove(name); os.rmdir(folder)
