"""zipfile: writing and reading, every compression, passwords, paths, errors."""
import io, os, shutil, stat, struct, sys, tempfile, warnings, zipfile, zlib


root = os.path.realpath(tempfile.mkdtemp()); old_folder = os.getcwd(); os.chdir(root); os.umask(0o022)
os.environ["SOURCE_DATE_EPOCH"] = "1715000000"  # the time of an entry that gives none


def show(value):
    return repr(value).replace(root, "<root>")


def r(f, *a, **k):
    try: print(show(f(*a, **k)))
    except Exception as e: print(type(e).__module__, type(e).__qualname__, str(e).replace(root, "<root>"), getattr(e, "errno", None))


def fields(i):
    return (i.filename, i.date_time, i.compress_type, i.comment, i.extra, i.create_system, i.create_version, i.extract_version, i.reserved, i.flag_bits, i.volume, i.internal_attr, i.external_attr, getattr(i, "header_offset", None), getattr(i, "CRC", None), i.file_size, i.is_dir())


def info(name, **k):
    i = zipfile.ZipInfo(name, (2024, 5, 6, 7, 8, 10))
    for n, v in k.items(): setattr(i, n, v)
    return i


def tree(folder):
    return sorted((os.path.join(top, n), os.path.isdir(os.path.join(top, n)), None if os.path.isdir(os.path.join(top, n)) else os.path.getsize(os.path.join(top, n))) for top, folders, files in os.walk(folder) for n in folders + files)


print(zipfile.__all__, sorted(n for n in dir(zipfile) if n.isupper()), zipfile.BadZipfile is zipfile.error is zipfile.BadZipFile, zipfile.LargeZipFile.__mro__)

# entries
i = zipfile.ZipInfo(); print(i, fields(i)); r(zipfile.ZipInfo, "old", (1979, 1, 1, 0, 0, 0)); print(zipfile.ZipInfo("a\0b").filename, zipfile.ZipInfo("d/").is_dir(), info("x", compress_type=8, external_attr=0o100644 << 16, file_size=9, compress_size=5), info("caf\xe9", CRC=7).FileHeader(), info("d/", external_attr=16))
r(lambda: i.nothing)
open("f1", "w").write("file one"); os.chmod("f1", 0o640); os.utime("f1", (1580702706,) * 2); os.mkdir("folder"); open("folder/in", "w").write("inner"); os.utime("folder", (1612325106,) * 2); os.utime("folder/in", (1612325106,) * 2)
print(fields(zipfile.ZipInfo.from_file("f1")), fields(zipfile.ZipInfo.from_file("folder", "other")), zipfile.ZipInfo.from_file("f1", "/a//b").filename); r(zipfile.ZipInfo.from_file, "none"); os.utime("folder/in", (5, 5)); r(zipfile.ZipInfo.from_file, "folder/in"); print(zipfile.ZipInfo.from_file("folder/in", strict_timestamps=False).date_time)

# every compression, sized and streamed
data = b"The quick brown fox. " * 200
for kind in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED, zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA, zipfile.ZIP_ZSTANDARD):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", kind) as z:
        z.writestr(info("a.txt", compress_type=kind), data); z.writestr("text", "str\u4e2d", compresslevel=None)
        with z.open(info("s", compress_type=kind), "w") as f: print(f.write(data[:99]), f.write(b""), f.writable(), f.readable(), f.seekable()); f.write(memoryview(data)[99:])
        with z.open("big", "w", force_zip64=True) as f: f.write(b"64")
        z.mkdir("made"); z.mkdir("made2/", 0o700); z.write("f1"); z.write("folder"); z.write("f1", "copy", zipfile.ZIP_STORED); print(z.namelist(), z.compression, z.testzip())
    raw = b.getvalue(); z = zipfile.ZipFile(io.BytesIO(raw)); print(kind, z.testzip(), [(i.filename, i.compress_type, i.flag_bits, i.file_size, i.CRC, i.extract_version, len(i.extra), oct(i.external_attr >> 16)) for i in z.infolist()]); print(z.read("a.txt") == data == z.read("s"), z.read("text"), z.read("big"))
    with z.open("a.txt") as f: print(show(f)[:70], f.name, f.mode, f.readable(), f.seekable(), f.read(5), f.read1(3), f.peek(4)[:4], f.tell(), f.seek(20), f.read(7), f.seek(-5, 1), f.seek(-3, 2), f.read(), f.read(), f.seek(0), f.readline()[:9], bytes(f.readinto(bytearray(4)) for _ in range(1)))
    r(f.read); r(f.seek, 0); r(f.tell); print(f.closed)

class Stream(io.RawIOBase):
    def __init__(self): super().__init__(); self.data = bytearray()
    def writable(self): return True
    def write(self, b): self.data += bytes(b); return len(bytes(b))
s = Stream()
with zipfile.ZipFile(s, "w", zipfile.ZIP_DEFLATED) as z: z.writestr(info("u"), b"unseekable"); z.writestr(info("v", compress_type=8), data)
z = zipfile.ZipFile(io.BytesIO(bytes(s.data))); print([(i.filename, i.flag_bits, i.header_offset) for i in z.infolist()], z.read("v") == data, len(s.data))

# the archive: modes, comments, duplicates, append, printdir, repr
with zipfile.ZipFile("m.zip", "w") as z: z.writestr(info("a"), "1"); z.writestr(info("d/"), b""); z.comment = b"hello"; print(show(z), z.mode, z.filename, z.fp is not None, z.comment, z.debug, z.pwd); r(z.writestr, "", "x"); r(setattr, z, "comment", "str")
print(show(z)); r(z.read, "a"); r(z.writestr, "b", "2"); r(z.namelist)
with zipfile.ZipFile("m.zip", "a") as z: z.writestr(info("b", compress_type=8), "2" * 50); z.printdir(); r(z.getinfo, "none"); print(z.getinfo("a").filename, z.NameToInfo["b"].file_size, z.comment); z.debug = 0
with warnings.catch_warnings(record=True) as seen:
    warnings.simplefilter("always")
    with zipfile.ZipFile("m.zip", "a") as z: z.writestr(info("a"), "again"); z.comment = b"c" * 70000
    print([(w.category.__name__, str(w.message)) for w in seen], len(z.comment))
warnings.simplefilter("ignore", UserWarning)
with zipfile.ZipFile("m.zip") as z: print(z.namelist(), z.read("a"), z.read(z.infolist()[0]), len(z.comment)); r(z.writestr, "x", "y"); r(z.write, "f1"); r(z.mkdir, "q"); r(z.open, "a", "w"); r(z.open, "a", "x"); r(z.open, "none"); r(z.read, "none"); r(z.open, "a", "w", pwd=b"x"); s = io.StringIO(); z.printdir(s); print(s.getvalue())
print(show(zipfile.ZipFile("m.zip")), [zipfile.is_zipfile(x) for x in ("m.zip", "f1", "none", io.BytesIO(b"PK"), io.BytesIO(raw))])
for a, k in ((("none.zip",), {}), (("f1",), {}), (("m.zip", "q"), {}), (("m.zip", "x"), {}), ((io.BytesIO(),), {}), (("m.zip", "r", 77), {}), (("y.zip", "w", 77), {}), (("y.zip", "w", 8), {"allowZip64": False}), (("m.zip", "a"), {"metadata_encoding": "cp437"}), (("m.zip",), {"metadata_encoding": "utf-8"}), (("folder",), {})): r(zipfile.ZipFile, *a, **k)
with zipfile.ZipFile(io.BytesIO(), "w") as z:
    f = z.open("w1", "w"); r(z.open, "w2", "w"); r(z.writestr, "w2", ""); r(z.close); r(z.read, "w1"); f.write(b"1"); f.close(); r(f.write, b"2"); r(z.mkdir, 5); r(z.mkdir, "e", 0o1000000)
    z.writestr(info("nocomp"), b"q"); f = z.open("nocomp"); r(z.writestr, "ok while reading", b""); f.close()
r(zipfile.ZipFile(io.BytesIO(), "w", allowZip64=False).writestr, info("n", file_size=1), b"zz")

# damage
good = io.BytesIO()
with zipfile.ZipFile(good, "w") as z: z.writestr(info("a"), b"AAAA"); z.writestr(info("b"), b"BBBB")
good = good.getvalue(); bad = good.replace(b"AAAA", b"AAxA", 1); z = zipfile.ZipFile(io.BytesIO(bad)); print(z.testzip()); r(z.read, "a"); print(z.read("b")); r(zipfile.ZipFile, io.BytesIO(good[:-30])); print(zipfile.ZipFile(io.BytesIO(b"junk" * 9 + good)).read("b")); r(zipfile.ZipFile(io.BytesIO(good.replace(b"PK\3\4", b"PK\3\5", 1))).read, "a"); x = bytearray(good); x[30] = 67; r(zipfile.ZipFile(io.BytesIO(bytes(x))).read, "a"); x = bytearray(good); p = x.index(b"PK\1\2"); x[p + 10] = 5; r(zipfile.ZipFile(io.BytesIO(bytes(x))).read, "a"); x = bytearray(good); x[p + 6] = 99; r(zipfile.ZipFile, io.BytesIO(bytes(x))); x = bytearray(good); x[p + 8] = 0x20; r(zipfile.ZipFile(io.BytesIO(bytes(x))).read, "a"); x = bytearray(good); x[p + 8] = 0x40; r(zipfile.ZipFile(io.BytesIO(bytes(x))).read, "a"); x = bytearray(good); x[p:p + 2] = b"XX"; r(zipfile.ZipFile, io.BytesIO(bytes(x)))

# the old encryption
key = zipfile._ZipDecrypter(b"secret")
def encrypt(password, plain):
    keys = [0x12345678, 0x23456789, 0x34567890]
    def feed(c): keys[0] = zlib.crc32(bytes([c]), keys[0] ^ 0xFFFFFFFF) ^ 0xFFFFFFFF; keys[1] = ((keys[1] + (keys[0] & 255)) * 134775813 + 1) & 0xFFFFFFFF; keys[2] = zlib.crc32(bytes([keys[1] >> 24]), keys[2] ^ 0xFFFFFFFF) ^ 0xFFFFFFFF
    for c in password: feed(c)
    out = bytearray()
    for c in plain: k = keys[2] | 2; out.append(c ^ ((k * (k ^ 1)) >> 8 & 255)); feed(c)
    return bytes(out)
plain = b"classified"; crc = zlib.crc32(plain); hidden = encrypt(b"secret", bytes(11) + bytes([crc >> 24]) + plain); print(key(hidden)[12:])
local = struct.pack("<4s5H3L2H", b"PK\3\4", 20, 1, 0, 0, 33, crc, len(hidden), len(plain), 1, 0) + b"e" + hidden; central = struct.pack("<4s4B4H3L5H2L", b"PK\1\2", 20, 3, 20, 0, 1, 0, 0, 33, crc, len(hidden), len(plain), 1, 0, 0, 0, 0, 0, 0) + b"e"; whole = local + central + struct.pack("<4s4H2LH", b"PK\5\6", 0, 0, 1, 1, len(central), len(local), 0)
z = zipfile.ZipFile(io.BytesIO(whole)); r(z.read, "e"); r(z.read, "e", b"wrong"); print(z.read("e", b"secret"), z.read("e", pwd=b"secret")); r(z.setpassword, "str"); z.setpassword(b"secret"); print(z.read("e"), z.testzip()); r(z.read, "e", "str"); z.setpassword(None)

# extraction
b = io.BytesIO()
with zipfile.ZipFile(b, "w") as z:
    for n in ("ok/a", "/abs/b", "../up/c", "x/../../d", "dir/", "./e"): z.writestr(info(n), n)
z = zipfile.ZipFile(b); r(z.extract, "../up/c", "out"); r(z.extractall, "out2"); print(tree("out2")); r(z.extractall, "out3", ["ok/a", "none"]); r(z.extract, z.getinfo("dir/"), "out4"); r(z.extractall, "out5", members=z.infolist()[:1]); print(tree("out5"), os.path.exists("d"))

# Path
b = io.BytesIO()
with zipfile.ZipFile(b, "w") as z:
    for n in ("a.txt", "b/c.txt", "b/d/e.txt", "b/d/f.py", "g/h/i.txt", "j/"): z.writestr(info(n), "content of " + n + "\nline")
z = zipfile.ZipFile(b); p = zipfile.Path(z); print(p, [str(x) for x in p.iterdir()], [x.name for x in sorted(p.iterdir(), key=str)]); a, q, g, j = sorted(p.iterdir(), key=str); print(a.is_file(), a.is_dir(), q.is_dir(), q.exists(), a.exists(), (p / "none").exists(), a.read_text("utf-8"), a.read_bytes(), a.read_text(encoding="utf-8")[:4], a.suffix, a.stem, a.suffixes, a.parent, (q / "d" / "e.txt").at, q.joinpath("d", "e.txt").name, q.joinpath("d").parent.name, a.is_symlink(), a == zipfile.Path(z, "a.txt"), hash(a) == hash(zipfile.Path(z, "a.txt")), repr(q / "c.txt"), str(a)); r(lambda: (q / "c.txt").filename); r(lambda: p.name); print(str((zipfile.Path("m.zip") / "a").filename), zipfile.Path("m.zip").name, zipfile.Path("m.zip").parent)
with a.open(encoding="utf-8") as f: print(type(f).__name__, f.readline())
with a.open("rb") as f: print(type(f).__name__, f.read(4))
r(a.open, "q"); r((p / "none").open); r(q.open); r(a.open, "rb", "utf-8"); r(lambda: list(a.iterdir())); r((p / "none").read_text)
print(sorted(map(str, p.glob("*.txt"))), sorted(map(str, p.glob("**/*.txt"))), sorted(map(str, p.rglob("*.py"))), sorted(map(str, q.glob("[c-d]*"))), sorted(map(str, p.glob("b/?.txt")))); r(p.glob, ""); r(lambda: list(p.glob("**x"))); print((q / "d/e.txt").relative_to(q), a.match("*.txt"), a.match("*.py")); r(a.relative_to, q)
w = zipfile.Path(zipfile.ZipFile(io.BytesIO(), "w"))
with (w / "new.txt").open("w", encoding="utf-8") as f: f.write("fresh")
print((w / "new.txt").exists(), (w / "new.txt").read_text("utf-8")); r(zipfile.Path, "none.zip"); print(zipfile.Path("m.zip", "a").read_text("utf-8")); r(zipfile.Path, b""); print(isinstance(zipfile.CompleteDirs(b).namelist(), list), zipfile.CompleteDirs.make(zipfile.ZipFile(b)).resolve_dir("b"))
print(zipfile.PyZipFile.__mro__[1].__name__, zipfile.PyZipFile(io.BytesIO(), "w", optimize=0)._optimize)

# the command line
def main(*a):
    old = sys.stdout, sys.stderr; sys.stdout = sys.stderr = io.StringIO()
    try:
        try: zipfile.main(a)
        except SystemExit as e: print("exit", e.code)
        except Exception as e: print(type(e).__name__, e)
        text = sys.stdout.getvalue()
    finally: sys.stdout, sys.stderr = old
    print(a, text.replace(root, "<root>"))
os.utime("folder/in", (10 ** 9,) * 2); main("-c", "cli.zip", "f1", "folder", "none"); main("-t", "cli.zip"); main("-t", "f1"); main("-e", "cli.zip", "cli"); print(tree("cli")); print(zipfile.ZipFile("cli.zip").namelist()); main("-l", "cli.zip", "--metadata-encoding", "ascii"); main("-c", "cli.zip", "--metadata-encoding", "ascii")
os.chdir(old_folder); shutil.rmtree(root)
