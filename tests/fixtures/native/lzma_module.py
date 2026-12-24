"""lzma and _lzma: containers, filters, checks, files and errors."""
import array, copy, io, lzma, os, tempfile, _lzma


def r(f, *a, **k):
    try: print(repr(f(*a, **k))[:200])
    except Exception as e: print(type(e).__module__, type(e).__qualname__, str(e).replace(folder, "<folder>"))


folder = tempfile.mkdtemp(); name = os.path.join(folder, "words.xz")
print(lzma.__all__, sorted(n for n in dir(_lzma) if n[:1] != "_"), [getattr(lzma, n) for n in sorted(dir(_lzma)) if n.isupper() and n[0] != "_"], lzma.LZMAError, lzma.LZMAError.__bases__, lzma.LZMAError.__doc__)
print([lzma.is_check_supported(n) for n in range(17)], lzma.is_check_supported(-1)); r(lzma.is_check_supported, "1"); r(lzma.is_check_supported, 1 << 40)
text = b"".join(b"%d words on this line\n" % (i * i % 1009) for i in range(6000))

# containers, presets and checks
chain = [{"id": lzma.FILTER_DELTA, "dist": 4}, {"id": lzma.FILTER_LZMA2, "preset": 3, "dict_size": 1 << 16, "lc": 1, "lp": 2, "pb": 1, "mode": lzma.MODE_NORMAL, "nice_len": 30, "mf": lzma.MF_BT3, "depth": 5}]
alone = [{"id": lzma.FILTER_LZMA1, "dict_size": 1 << 20, "mf": lzma.MF_HC4, "mode": lzma.MODE_FAST}]
for args in ({}, {"preset": 0}, {"preset": 9 | lzma.PRESET_EXTREME}, {"check": lzma.CHECK_NONE}, {"check": lzma.CHECK_CRC32}, {"check": lzma.CHECK_SHA256}, {"filters": chain}, {"filters": tuple(chain), "check": 1}, {"format": lzma.FORMAT_ALONE}, {"format": lzma.FORMAT_ALONE, "preset": 2}, {"format": lzma.FORMAT_ALONE, "filters": alone}):
    c = lzma.compress(text, **args); d = lzma.LZMADecompressor(); print(args.keys(), len(c) < len(text), lzma.decompress(c) == text, d.check, d.decompress(c) == text, d.check, lzma.decompress(c, args.get("format", lzma.FORMAT_XZ)) == text)
for filters in (chain[1:], chain, alone, [{"id": lzma.FILTER_X86, "start_offset": 16}, {"id": lzma.FILTER_LZMA2}], [{"id": lzma.FILTER_ARM}, {"id": lzma.FILTER_DELTA}, {"id": lzma.FILTER_LZMA2, "preset": 1}]):
    c = lzma.compress(text, lzma.FORMAT_RAW, filters=filters); d = lzma.LZMADecompressor(lzma.FORMAT_RAW, filters=filters); print(lzma.decompress(c, lzma.FORMAT_RAW, None, filters) == text, d.decompress(c) == text, d.check, d.eof)
print(lzma.decompress(lzma.compress(b"one ") + lzma.compress(b"two") + b"trailing"), lzma.decompress(lzma.compress(b"")), lzma.decompress(lzma.compress(memoryview(b"view"))), lzma.decompress(bytearray(lzma.compress(array.array("i", [1, 2])))))
c = lzma.compress(text)
for data in (b"", b"x", b"garbage data that is long enough", c[:-1], c[:20], c[:70] + b"\xff\xff" + c[72:]): r(lambda: len(lzma.decompress(data)))
r(lzma.decompress, c, lzma.FORMAT_ALONE); r(lzma.decompress, c, memlimit=1000); print(len(lzma.decompress(c, memlimit=1 << 30))); r(lzma.compress, "text"); r(lzma.decompress, "text")

# streams
k = lzma.LZMACompressor(); out = k.compress(b"") + b"".join(k.compress(text[i:i + 9999]) for i in range(0, len(text), 9999)); out += k.flush(); print(lzma.decompress(out) == text)
r(k.compress, b"x"); r(k.flush); r(lzma.LZMACompressor().compress, "x")
d = lzma.LZMADecompressor(); print(d.eof, d.needs_input, d.unused_data, d.check == lzma.CHECK_UNKNOWN, b"".join(d.decompress(out[i:i + 7]) for i in range(0, len(out), 7)) == text, d.eof, d.needs_input, d.unused_data, d.check); r(d.decompress, b"x")
d = lzma.LZMADecompressor(); print(len(d.decompress(out + b"after")), d.unused_data, d.eof)
d = lzma.LZMADecompressor(); sizes = []; feed = out + b"more"
while not d.eof: sizes.append((len(d.decompress(feed, max_length=40000)), d.needs_input)); feed = b""
print(sizes, d.unused_data)
d = lzma.LZMADecompressor(); print(d.decompress(out[:200], 0), d.needs_input, len(d.decompress(out[200:300], 5)), len(d.decompress(out[300:], 9)), d.needs_input, len(d.decompress(b"")), d.eof)
d = lzma.LZMADecompressor(); r(d.decompress, b"wrong header here"); print(d.needs_input, d.eof); r(d.decompress, "x"); r(d.decompress, b"", "x")
for o in (lzma.LZMACompressor(), lzma.LZMADecompressor()):
    cls = type(o); print(cls, cls.__module__, sorted(n for n in dir(o) if n[:1] != "_")); r(copy.copy, o); r(lambda: type("Sub", (cls,), {}))

# arguments
C, D = lzma.LZMACompressor, lzma.LZMADecompressor
r(C, format=9); r(C, format=-1); r(C, format="1"); r(C, format=1 << 40); r(C, format=-(1 << 40)); r(C, 1 << 80); r(C, preset=10); r(C, preset="a"); r(C, preset=-1); r(C, preset=1 << 40); r(C, check=99); r(C, check=2); r(C, format=lzma.FORMAT_ALONE, check=1); r(C, format=lzma.FORMAT_RAW, check=1); r(C, format=lzma.FORMAT_RAW); r(C, preset=1, filters=[]); r(C, 3, preset=4)
for filters in ([], 3, [3], [{}], [{"id": -1}], [{"id": 1 << 70}], [{"id": "x"}], [{"id": 55}], [{"id": 33, "zz": 3}], [{"id": 33, 5: 3}], [{"id": 33, "preset": 99}], [{"id": 33, "preset": -1}], [{"id": 33, "preset": None}], [{"id": 33, "lc": -1}], [{"id": 33, "lc": 9}], [{"id": 33, "dict_size": 1 << 40}], [{"id": 33, "mode": 44}], [{"id": 3, "dist": "a"}], [{"id": 3, "dist": 999}, {"id": 33}], [{"id": 3, "preset": 4}], [{"id": 4, "start_offset": -3}], [{"id": 4, "dist": 3}], [{"id": 3}] * 5, [{"id": 3}], [{"id": 33}, {"id": 3}], ({"id": 33},), "ab", iter([]), {}):
    r(lambda: len(C(filters=filters).flush()) > 0)
r(C, format=lzma.FORMAT_ALONE, filters=[{"id": lzma.FILTER_LZMA2}]); r(C, format=lzma.FORMAT_ALONE, filters=alone * 2); r(C, lzma.FORMAT_RAW, filters=[{"id": 3}])
r(D, format=lzma.FORMAT_RAW); r(D, filters=[]); r(D, format=lzma.FORMAT_XZ, filters=chain); r(D, format=lzma.FORMAT_RAW, memlimit=3); r(D, format=7); r(D, memlimit=-1); r(D, memlimit=1 << 70); r(D, memlimit="1"); r(D, "1"); r(D, lzma.FORMAT_RAW, None, [{"id": 3}])

# filter properties
for f in ({"id": 33}, {"id": lzma.FILTER_LZMA1}, {"id": lzma.FILTER_LZMA1, "lc": 0, "lp": 4, "pb": 0, "dict_size": 4096}, {"id": 4}, {"id": 4, "start_offset": 16}, {"id": 3, "dist": 9}, {"id": 3}, {"id": 3, "dist": 999}, {"id": 33, "dict_size": 3}, 3, {"id": 77}): r(_lzma._encode_filter_properties, f)
for a in ((33, b"\x16"), (33, b""), (4, b""), (4, b"\0\0\1\0"), (4, b"ab"), (55, b"abcd"), (-55, b"abcd"), (1 << 70, b"abcd"), (3, b"a"), (lzma.FILTER_LZMA1, b"]\0\0\x80\0"), (lzma.FILTER_LZMA1, b"]\0"), ("a", b"a"), (3, "a"), (33, bytearray(b"\x10"))): r(_lzma._decode_filter_properties, *a)

# files
with lzma.open(name, "wb", preset=2, check=lzma.CHECK_CRC32) as f:
    print(type(f).__name__, f.mode, f.name == name, f.write(text), f.write(memoryview(b"end\n")), f.writelines([b"a\n", b"b\n"]), f.tell(), f.writable(), f.readable(), f.seekable(), f.fileno() > 2, f.closed)
    r(f.read); r(f.seek, 0); r(f.write, "x"); r(f.peek)
print(f.closed, f.close()); r(f.write, b"x"); r(f.fileno); r(lambda: f.name)
with lzma.LZMAFile(name) as f:
    print(f.read(5), f.read(0), f.peek()[:3], f.read1(4), f.readinto(bytearray(8)), f.readline(), f.readline(3), f.readlines(40), f.tell(), f.seek(2), f.read(3), f.seek(-3, 2), f.read(), f.read(), f.seek(-4, 1), f.read(9), f.mode)
    r(f.write, b"x"); r(f.seek, 0, 9); f.seek(0); print(sum(map(len, f)), f.closed)
with lzma.open(name, "at", encoding="utf-8", newline="\r\n") as f: print(f.write("é\n"))
with lzma.open(name, "rt", encoding="utf-8", newline="") as f: print(f.readlines()[-3:])
with open(name, "ab") as f: f.write(b"trailing junk")
print(lzma.open(name).read()[-6:]); os.remove(name)
with lzma.LZMAFile(name, "x", format=lzma.FORMAT_ALONE) as f: f.write(b"new")
raw = open(name, "rb"); f = lzma.LZMAFile(raw); print(f.read(), f.name == name, f.close(), raw.closed); raw.close(); r(lzma.LZMAFile, name, "x"); r(lzma.open, name + "none"); raw = io.BytesIO()
with lzma.open(raw, "w", format=lzma.FORMAT_RAW, filters=chain) as f: f.write(text)
raw.seek(0); print(lzma.open(raw, format=lzma.FORMAT_RAW, filters=chain).read() == text)
r(lzma.LZMAFile, name, "z"); r(lzma.LZMAFile, name, "r", check=1); r(lzma.LZMAFile, name, "r", preset=1); r(lzma.LZMAFile, name, "w", preset=99); r(lzma.LZMAFile, 3.5); r(lzma.open, name, "rbt"); r(lzma.open, name, "rb", encoding="x"); r(lzma.open, name, "rb", errors="x"); r(lzma.open, name, "rb", newline="x")
r(lzma.LZMAFile(io.BytesIO(out[:-3])).read); r(lzma.LZMAFile(io.BytesIO(b"junk" * 9)).read); r(lzma.LZMAFile(io.BytesIO(b"")).read)
os.remove(name); os.rmdir(folder)
