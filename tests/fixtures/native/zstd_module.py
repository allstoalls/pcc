"""compression.zstd and _zstd: frames, parameters, dictionaries, files and errors."""
import array, copy, io, os, tempfile, _zstd
from compression import zstd
from compression.zstd import CompressionParameter as CP, DecompressionParameter as DP, Strategy, ZstdCompressor, ZstdDecompressor, ZstdDict, ZstdError, ZstdFile


def r(f, *a, **k):
    try: print(repr(f(*a, **k))[:200])
    except Exception as e: print(type(e).__module__, type(e).__qualname__, str(e).replace(folder, "<folder>"))


folder = tempfile.mkdtemp(); name = os.path.join(folder, "words.zst")
print(zstd.__all__, sorted(n for n in dir(_zstd) if n[:1] != "_"), zstd.COMPRESSION_LEVEL_DEFAULT, zstd.zstd_version_info > (1, 4, 5), ZstdError, ZstdError.__mro__, ZstdError.__doc__)
print([(p.name, p.value) for p in CP], [(p.name, p.value) for p in DP], [(p.name, p.value) for p in Strategy], CP.window_log.bounds(), CP.strategy.bounds(), DP.window_log_max.bounds(), CP.checksum_flag.bounds())
text = b"".join(b"%d words on this line\n" % (i * i % 1009) for i in range(6000))

# one-shot
for level in (None, -5, 0, 1, 3, 19, True): c = zstd.compress(text, level); print(len(c) < len(text), zstd.decompress(c) == text, zstd.get_frame_info(c), zstd.get_frame_size(c + b"rest") == len(c))
print(zstd.decompress(zstd.compress(b"one ") + zstd.compress(b"two")), zstd.compress(b"").hex(), zstd.decompress(bytearray(zstd.compress(array.array("i", [1, 2])))), zstd.decompress(zstd.compress(memoryview(b"view"))))
c = zstd.compress(text, options={CP.checksum_flag: 1, CP.window_log: 12, CP.strategy: Strategy.btopt, CP.content_size_flag: 0, CP.enable_long_distance_matching: 1, CP.compression_level: 5}); print(zstd.decompress(c) == text, zstd.get_frame_info(c), zstd.decompress(c, options={DP.window_log_max: 12}) == text); r(zstd.decompress, zstd.compress(text * 9, options={CP.window_log: 20, CP.content_size_flag: 0}), options={DP.window_log_max: 11})
for data in (b"", b"x", b"garbage data", c[:-1], c[:9], c[:-4] + b"\0\0\0\0", c + b"tail", "text", 3): r(lambda: len(zstd.decompress(data)))
r(zstd.compress, "text"); r(zstd.get_frame_size, b"abc"); r(zstd.get_frame_size, c[:-1]); r(zstd.get_frame_info, b"abc"); r(zstd.get_frame_info, "abc"); r(zstd.get_frame_info, c[:3])

# compressor
k = ZstdCompressor(); print(k.CONTINUE, k.FLUSH_BLOCK, k.FLUSH_FRAME, k.last_mode); parts = [k.compress(text[:100]), k.compress(text[100:200], k.FLUSH_BLOCK), k.compress(text[200:300], mode=k.CONTINUE), k.flush(k.FLUSH_BLOCK), k.compress(text[300:], k.FLUSH_FRAME)]; print([bool(p) for p in parts], k.last_mode, k.flush().hex(), k.flush(mode=1).hex(), k.last_mode)
d = ZstdDecompressor(); print(d.decompress(parts[1]) == text[:200], d.eof, d.needs_input, d.decompress(parts[3]) == text[200:300], d.decompress(parts[4]) == text[300:], d.eof, d.needs_input, d.unused_data)
k = ZstdCompressor(options={CP.checksum_flag: 1}); out = b"".join(k.compress(text[i:i + 9999]) for i in range(0, len(text), 9999)) + k.flush(); print(zstd.decompress(out) == text, zstd.get_frame_info(out))
k = ZstdCompressor(); print(k.set_pledged_input_size(6), zstd.get_frame_info(k.compress(b"sixsix", k.FLUSH_FRAME)), k.set_pledged_input_size(None), zstd.get_frame_info(k.compress(b"six") + k.flush())); print(k.last_mode, zstd.decompress(k.compress(b"again", 2)))
k.compress(b"x"); r(k.set_pledged_input_size, 3); k = ZstdCompressor()
for size in (-1, "a", 1.5, 1 << 64, (1 << 64) - 2, (1 << 64) - 1, 1 << 70): r(k.set_pledged_input_size, size)
r(k.compress, "a"); r(k.compress, b"", 9); r(k.compress, b"", "9"); r(k.flush, 0); r(k.flush, 1 << 40); r(k.compress, b"", 1 << 40)
k = ZstdCompressor(options={CP.nb_workers: 2, CP.job_size: 0, CP.overlap_log: 1}); out = b"".join(k.compress(text * 9) for _ in range(3)) + k.flush(k.FLUSH_BLOCK) + k.compress(b"end") + k.flush(); print(zstd.decompress(out) == text * 27 + b"end"); k.compress(text * 99); del k
r(ZstdCompressor, 100); r(ZstdCompressor, -1 << 40); r(ZstdCompressor, 1 << 40); r(ZstdCompressor, "a"); r(ZstdCompressor, 1.5); r(ZstdCompressor, 1, {}); r(ZstdCompressor, 1, []); print(zstd.decompress(ZstdCompressor(None, {}, None).flush()))
for options in ([], {"a": 1}, {100: "a"}, {1 << 40: 3}, {100: 1 << 40}, {999: 3}, {CP.window_log: 3}, {DP.window_log_max: 3}, {100: 1000}, {CP.strategy: 12}, {1.5: 3}): r(ZstdCompressor, options=options); r(zstd.compress, b"", options=options)

# decompressor
d = ZstdDecompressor(); print(d.eof, d.needs_input, d.unused_data, b"".join(d.decompress(c[i:i + 7]) for i in range(0, len(c), 7)) == text, d.eof, d.needs_input, d.unused_data); r(d.decompress, b"x"); print(d.eof, d.needs_input)
d = ZstdDecompressor(); print(len(d.decompress(c + b"after")), d.unused_data, d.eof)
d = ZstdDecompressor(); sizes = []; feed = c + b"more"
while not d.eof: sizes.append((len(d.decompress(feed, max_length=40000)), d.needs_input)); feed = b""
print(sizes, d.unused_data)
d = ZstdDecompressor(); print(d.decompress(c[:500], 0), d.needs_input, len(d.decompress(c[500:900], 5)), len(d.decompress(c[900:], 9)), d.needs_input, len(d.decompress(b"")), d.eof)
d = ZstdDecompressor(); r(d.decompress, b"wrong header here"); print(d.needs_input, d.eof, len(d.decompress(c))); r(ZstdDecompressor().decompress, "x"); r(ZstdDecompressor().decompress, b"", "x"); r(ZstdDecompressor().decompress, b"", 1 << 70)
r(ZstdDecompressor, 3); r(ZstdDecompressor, options=3)
for options in ({CP.window_log: 3}, {100: 99}, {5: 99}, {"a": 99}, {100: "a"}, {1 << 40: 1}): r(ZstdDecompressor, options=options)
raw_dict = ZstdDict(b"some words on this line that repeat", is_raw=True)
for o in (ZstdCompressor(), ZstdDecompressor(), raw_dict):
    cls = type(o); print(cls, cls.__module__, sorted(n for n in dir(o) if n[:1] != "_")); r(copy.copy, o); r(lambda: type("Sub", (cls,), {}))

# dictionaries
samples = [b"".join(b"word %d line %d\n" % (i * j % 97, j) for j in range(i % 13 + 3)) for i in range(1500)]
trained = zstd.train_dict(samples, 3000); print(repr(trained).split("=")[0], len(trained) <= 3000, trained.dict_id > 0, type(trained.dict_content), len(trained.dict_content) == len(trained), ZstdDict(trained.dict_content).dict_id == trained.dict_id)
done = zstd.finalize_dict(trained, samples, 5000, 5); print(type(done), len(done) <= 5000, done.dict_id > 0)
for z in (trained, done, raw_dict):
    for use in (z, z.as_digested_dict, z.as_undigested_dict, z.as_prefix):
        for level in (1, 9):
            c = zstd.compress(samples[5], level, zstd_dict=use); print(zstd.decompress(c, use if use is z.as_prefix or type(use) is tuple and use[1] == 2 else z) == samples[5], zstd.get_frame_info(c).dictionary_id == (0 if type(use) is tuple and use[1] == 2 else z.dict_id), end=" ")
    k = ZstdCompressor(zstd_dict=z.as_prefix); print(ZstdDecompressor(z.as_prefix).decompress(k.compress(samples[7]) + k.flush()) == samples[7])
c = zstd.compress(samples[5], zstd_dict=trained); r(zstd.decompress, c); r(zstd.decompress, c, done); print(raw_dict, raw_dict.dict_id, len(raw_dict), raw_dict.as_prefix, raw_dict.as_digested_dict[1], raw_dict.as_undigested_dict[1])
for value in (3, (raw_dict, 9), (raw_dict, "a"), (3, 1), (raw_dict,), [raw_dict, 1], b"bytes"): r(ZstdCompressor, zstd_dict=value); r(ZstdDecompressor, value)
r(ZstdDict, b"abc"); r(ZstdDict, b"abcdefghi"); r(ZstdDict, "abcdefghi"); r(ZstdDict, b"abcdefghi", is_raw=1); r(ZstdDict, bytearray(b"abcdefghi"), is_raw=[]); r(ZstdDecompressor, ZstdDict(b"\x37\xa4\x30\xec" + b"\1" * 30))
r(zstd.train_dict, [], 10); r(zstd.train_dict, samples[:1], 10); r(zstd.train_dict, samples, 0); r(zstd.train_dict, samples, "a"); r(zstd.train_dict, 3, 10); r(zstd.train_dict, ["a"], 10); r(zstd.finalize_dict, 3, samples, 5000, 2); r(zstd.finalize_dict, trained, [], 5000, 2); r(zstd.finalize_dict, trained, samples, 0, 2); r(zstd.finalize_dict, trained, samples, 5000, "a"); r(zstd.finalize_dict, trained, samples, 10, 2)
for a in ((b"", (), 0), (b"abc", (1,), 5), (b"abc", (3,), 5), (b"abc", (-1,), 5), (b"abc", (1 << 70,), 5), (b"abc", ("a",), 5), (b"abc", [3], 5), (bytearray(b"abc"), (3,), 5)): r(_zstd.train_dict, *a)
for a in ((b"", b"abc", (3,), 0, 3), (b"", b"abc", (3,), 5, 3), ("", b"", (), 5, 3), (b"", "", (3,), 5, 3), (b"", b"", 3, 5, 3), (b"", b"", (), 5, "a")): r(_zstd.finalize_dict, *a)
for a in ((100, True), (100, False), (5, True), (5, False), ("a", True), (1 << 40, 0)): r(_zstd.get_param_bounds, *a)
r(_zstd.set_parameter_types, 1, 2); r(_zstd.set_parameter_types, int, 2)

# files
with zstd.open(name, "wb", level=2) as f:
    print(type(f).__name__, f.mode, f.name == name, f.write(text), f.write(memoryview(b"end\n")), f.writelines([b"a\n", b"b\n"]), f.tell(), f.flush() is None, f.writable(), f.readable(), f.seekable(), f.fileno() > 2, f.closed)
    r(f.read); r(f.seek, 0); r(f.write, "x"); r(f.peek); r(f.flush, 9); r(f.flush, f.FLUSH_FRAME)
print(f.closed, f.close()); r(f.write, b"x"); r(f.fileno); r(lambda: f.name)
with ZstdFile(name) as f:
    print(f.read(5), f.read(0), f.peek()[:3], f.read1(4), f.readinto(bytearray(8)), f.readline(), f.readline(3), f.readlines(40), f.tell(), f.seek(2), f.read(3), f.seek(-3, 2), f.read(), f.read(), f.seek(-4, 1), f.read(9), f.mode)
    r(f.write, b"x"); r(f.seek, 0, 9); r(f.flush); f.seek(0); print(sum(map(len, f)), f.closed)
with zstd.open(name, "at", encoding="utf-8", newline="\r\n") as f: print(f.write("é\n"))
with zstd.open(name, "rt", encoding="utf-8", newline="") as f: print(f.readlines()[-3:])
os.remove(name)
with ZstdFile(name, "x", options={CP.checksum_flag: 1}, zstd_dict=trained) as f: f.write(b"new")
raw = open(name, "rb"); f = ZstdFile(raw, zstd_dict=trained); print(f.read(), f.name == name, f.close(), raw.closed); raw.close(); r(ZstdFile, name, "x"); r(zstd.open, name + "none")
r(ZstdFile, name, "z"); r(ZstdFile, name, "r", level=1); r(ZstdFile, name, "w", level=99); r(ZstdFile, 3.5); r(zstd.open, name, "rbt"); r(zstd.open, name, "rb", encoding="x"); r(zstd.open, name, "rb", errors="x"); r(zstd.open, name, "rb", newline="x"); r(ZstdFile, name, "w", level="a"); r(ZstdFile, name, "r", options=3); r(ZstdFile, name, "w", options=3)
c = zstd.compress(text); r(ZstdFile(io.BytesIO(c[:-3])).read); r(ZstdFile(io.BytesIO(b"junk" * 9)).read); r(ZstdFile(io.BytesIO(b"")).read)
os.remove(name); os.rmdir(folder)
