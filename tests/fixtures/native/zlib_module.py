"""zlib: one-shot calls, stream objects, dictionaries, checksums and errors."""
import array, copy, io, zlib


def r(f, *a, **k):
    try: print(repr(f(*a, **k))[:160])
    except Exception as e: print(type(e).__module__, type(e).__qualname__, e)


print(sorted(n for n in dir(zlib) if n[:1] != "_"), zlib.__name__, zlib.error, zlib.error.__bases__)
print(zlib.ZLIB_VERSION[:2] == zlib.ZLIB_RUNTIME_VERSION[:2], [getattr(zlib, n) for n in sorted(dir(zlib)) if n[:2] in ("Z_", "DE", "MA")])
text = b"".join(b"line %d of some text\n" % (i * i % 97) for i in range(4000))
for level in (-1, 0, 1, 6, 9):
    for wbits in (15, 9, -15, -9, 31, 25):
        c = zlib.compress(text, level, wbits)
        print(level, wbits, len(c) < len(text), zlib.decompress(c, wbits) == text, zlib.decompress(c, wbits, 1) == text, end=" ")
print()
print(zlib.decompress(zlib.compress(text), wbits=0) == text, zlib.decompress(zlib.compress(text), wbits=47, bufsize=len(text)) == text, zlib.compress(b"", 0))
for data in (bytearray(text), memoryview(text), array.array("i", range(500))):
    print(zlib.decompress(bytearray(zlib.compress(data))) == bytes(data), zlib.crc32(data), zlib.adler32(data))
r(zlib.compress, memoryview(text)[::-1]); r(zlib.decompress, memoryview(text)[::2])

# streams
for args in ((), (9,), (1, zlib.DEFLATED, -15), (6, zlib.DEFLATED, 15, 1), (6, 8, 31, 9, zlib.Z_HUFFMAN_ONLY), (6, 8, 15, 8, zlib.Z_RLE), (6, 8, 15, 8, zlib.Z_FIXED), (6, 8, 15, 8, zlib.Z_FILTERED)):
    c = zlib.compressobj(*args); out = b"".join(c.compress(text[i:i + 777]) for i in range(0, len(text), 777)) + c.flush()
    d = zlib.decompressobj(args[2] if len(args) > 2 else 15); back = b"".join(d.decompress(out[i:i + 5]) for i in range(0, len(out), 5))
    print(args, back + d.flush() == text, d.eof, d.unused_data, d.unconsumed_tail)
c = zlib.compressobj(level=5, method=8, wbits=15, memLevel=7, strategy=0, zdict=b"some text\n")
parts = [c.compress(text[:50]), c.flush(zlib.Z_NO_FLUSH), c.flush(zlib.Z_SYNC_FLUSH), c.compress(text[50:90]), c.flush(zlib.Z_FULL_FLUSH), c.compress(text[90:]), c.flush()]
print([bool(p) for p in parts], parts[2][-4:], parts[4][-4:])
d = zlib.decompressobj(zdict=b"some text\n"); print(d.decompress(b"".join(parts[:3])), d.decompress(parts[3] + parts[4]), d.decompress(parts[5] + parts[6]) == text[90:], d.eof)
r(zlib.decompressobj().decompress, b"".join(parts)); r(zlib.decompressobj(zdict=b"other").decompress, b"".join(parts)); r(zlib.decompress, b"".join(parts))
c = zlib.compressobj(wbits=-15, zdict=bytearray(b"raw words")); raw = c.compress(b"raw words raw words") + c.flush()
print(zlib.decompressobj(-15, zdict=memoryview(b"raw words")).decompress(raw)); r(zlib.decompressobj(-15).decompress, raw)

for sync in (zlib.Z_NO_FLUSH, zlib.Z_SYNC_FLUSH, zlib.Z_FULL_FLUSH, zlib.Z_PARTIAL_FLUSH, zlib.Z_BLOCK):
    for level in range(10):
        c = zlib.compressobj(level); print(zlib.decompress(c.compress(text[:3000]) + c.flush(sync) + c.compress(text[3000:]) + c.flush()) == text, end=" ")
print()
for wbits, window in ((15, 14), (15, -15), (-15, 15), (31, 15), (9, 32 + 9), (9, 0), (31, 47), (25, 32 + 9), (25, 31)):
    c = zlib.compressobj(level=1, wbits=wbits); out = c.compress(text) + c.flush(); r(lambda: len(zlib.decompress(out, window))); r(lambda: len(zlib.decompressobj(window).decompress(out)))

# copies
c = zlib.compressobj(); first = c.compress(text[:3000]); other = c.copy(); third = copy.copy(c); fourth = copy.deepcopy(c)
for k, tail in ((c, b"one"), (other, b"two"), (third, b"three"), (fourth, b"four")): print(zlib.decompress(first + k.compress(tail) + k.flush())[3000:])
z = zlib.compress(text) + b"after"
d = zlib.decompressobj(); head = d.decompress(z[:200]); other = d.copy(); third = copy.copy(d); fourth = copy.deepcopy(d)
for k in (d, other, third, fourth): print(head + k.decompress(z[200:]) + k.flush() == text, k.unused_data, k.eof)
r(c.copy); r(c.compress, b"x"); r(c.flush); r(d.copy); r(d.decompress, b"more"); print(d.unused_data, d.flush(), d.eof)

# limits
z = zlib.compress(b"A" * 100000 + text) + b"rest"
d = zlib.decompressobj(); got = []; feed = z
while not d.eof:
    got.append(len(d.decompress(feed, 4096))); feed = d.unconsumed_tail
print(got, d.unused_data, d.unconsumed_tail)
d = zlib.decompressobj(); print(len(d.decompress(z[:-4], 10)), len(d.unconsumed_tail) > 0, len(d.flush(1)) + 10 == 100000 + len(text), d.unconsumed_tail, d.eof)
d = zlib.decompressobj(); print(len(d.decompress(z[:60], max_length=0)), d.decompress(b"") == b"", d.eof)
print(zlib.decompressobj().flush(), zlib.decompressobj().decompress(b""))
r(zlib.decompressobj().decompress, z, -1); r(zlib.decompressobj().flush, 0); r(zlib.decompressobj().flush, -3); r(zlib.decompressobj().flush, 1 << 70); r(zlib.decompressobj().decompress, "text"); r(zlib.decompressobj().decompress, z, "1")

# _ZlibDecompressor
d = zlib._ZlibDecompressor(); print(d.eof, d.needs_input, d.unused_data)
sizes = []; feed = z
while not d.eof:
    sizes.append((len(d.decompress(feed, max_length=50000)), d.needs_input)); feed = b""
print(sizes, d.unused_data, d.needs_input); r(d.decompress, b"x")
d = zlib._ZlibDecompressor(wbits=-15); print(len(d.decompress(z[2:900], 10)), d.needs_input, len(d.decompress(z[900:], 10)), d.needs_input, d.decompress(b"", 0), d.needs_input, len(d.decompress(b"")), d.eof)
r(zlib._ZlibDecompressor().decompress, b"garbage"); r(zlib._ZlibDecompressor().decompress, "x"); r(zlib._ZlibDecompressor, 3); r(zlib._ZlibDecompressor, -15, 5)

# checksums
for f in (zlib.crc32, zlib.adler32):
    print([f(b, v) for b in (b"", b"abc", text) for v in (0, 1, -1, 0xFFFFFFFF, 12345)], f(b"abc"), f(b"c", f(b"ab")) == f(b"abc"))
    r(f, "a"); r(f, b"a", 1.0); r(f, b"a", None); r(f, memoryview(b"abcdef")[::2]); r(f, [1])
a, b = text[:1000], text[1000:5000]
print(zlib.adler32_combine(zlib.adler32(a), zlib.adler32(b), len(b)) == zlib.adler32(a + b), zlib.crc32_combine(zlib.crc32(a), zlib.crc32(b), len(b)) == zlib.crc32(a + b), zlib.crc32_combine(1, 2, True), zlib.adler32_combine(1, 1, 0))
for f in (zlib.adler32_combine, zlib.crc32_combine): r(f, 1, 2, -1); r(f, 1, 2, 1.5); r(f, "1", 2, 3); r(f, 1, 2, 0); r(f, 1, 2, 1 << 70)

# errors
for data in (b"", b"x", b"garbage in", zlib.compress(text)[:-1], zlib.compress(text)[:-1] + b"\0", b"\x78\x9c\xff", b"\x79\x9c\0\0"):
    r(zlib.decompress, data); d = zlib.decompressobj(); r(lambda: len(d.decompress(data)))
r(zlib.compress, b"a", 10); r(zlib.compress, b"a", -2); r(zlib.compress, b"a", 6, 3); r(zlib.compress, "a"); r(zlib.compress, 5); r(zlib.compress, b"a", "1"); r(zlib.compress, b"a", 1 << 40); r(zlib.compress, b"a", 1.5)
r(zlib.compressobj, 10); r(zlib.compressobj, method=3); r(zlib.compressobj, wbits=3); r(zlib.compressobj, memLevel=10); r(zlib.compressobj, strategy=9); r(zlib.compressobj, zdict="a"); r(zlib.compressobj, zdict=5)
r(zlib.decompress, b"a", 3); r(zlib.decompress, b"a", bufsize=-1); r(zlib.decompress, b"a", bufsize=1 << 70); r(zlib.decompressobj, 3); r(zlib.decompressobj, zdict="a"); r(zlib.decompressobj, zdict=5); r(lambda: zlib.decompressobj(-15, zdict=b"x" * 70000).eof)
c = zlib.compressobj(); r(c.compress, "a"); r(c.flush, 9); r(c.flush, "9"); print(zlib.decompress(c.flush()))
for o in (zlib.compressobj(), zlib.decompressobj(), zlib._ZlibDecompressor()):
    cls = type(o); print(cls, cls.__name__, cls.__module__, sorted(n for n in dir(o) if n[:1] != "_")); r(o.__reduce_ex__, 2); r(lambda: type("Sub", (cls,), {}))
r(type(zlib.compressobj())); r(type(zlib.decompressobj())); r(copy.copy, zlib._ZlibDecompressor()); r(lambda: zlib.nothing)
try: zlib.decompress(b"nope")
except zlib.error as e: print(repr(e), e.args)
