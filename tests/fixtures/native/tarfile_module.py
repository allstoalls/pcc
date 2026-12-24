"""tarfile: every format and compression, headers, extraction filters, errors."""
import io, os, re, shutil, stat, sys, tarfile, tempfile, zlib


root = os.path.realpath(tempfile.mkdtemp()); old_folder = os.getcwd(); os.chdir(root); os.umask(0o022)


def show(value):
    return re.sub("0x[0-9a-f]+", "0x", repr(value).replace(root, "<root>"))


def r(f, *a, **k):
    try: print(show(f(*a, **k)))
    except Exception as e: print(type(e).__module__, type(e).__qualname__, str(e).replace(root, "<root>"), getattr(e, "errno", None))


def info(name, data=b"", **k):
    t = tarfile.TarInfo(name); t.size = len(data); t.mtime = 1700000000
    for n, v in k.items(): setattr(t, n, v)
    return t


def add(tar, name, data=b"", **k):
    tar.addfile(info(name, data, **k), io.BytesIO(data) if data else None)


def fields(t):
    return (t.name, t.mode, t.uid, t.gid, t.size, t.mtime, t.type, t.linkname, t.uname, t.gname, t.devmajor, t.devminor, t.offset, t.offset_data, sorted(t.pax_headers.items()), t.sparse)


def tree(folder):
    out = []
    for top, folders, files in os.walk(folder):
        folders.sort()
        for n in sorted(files + folders):
            p = os.path.join(top, n); st = os.lstat(p)
            out.append((p, stat.filemode(st.st_mode), os.readlink(p) if stat.S_ISLNK(st.st_mode) else st.st_size if stat.S_ISREG(st.st_mode) else None))
    return out


print(tarfile.__all__, sorted(n for n in dir(tarfile) if getattr(getattr(tarfile, n), "__module__", None) == "tarfile"), [(n, getattr(tarfile, n)) for n in sorted(dir(tarfile)) if n.isupper() and isinstance(getattr(tarfile, n), (int, bytes, str, tuple))], tarfile.DEFAULT_FORMAT, tarfile.ENCODING)
for n in tarfile.__all__:
    v = getattr(tarfile, n)
    if isinstance(v, type) and issubclass(v, Exception): print(v, [c.__name__ for c in v.__mro__], v.__doc__)

# headers
t = tarfile.TarInfo("a"); print(show(t), fields(t), t.isfile(), t.isreg(), t.isdir(), t.issym(), t.islnk(), t.ischr(), t.isblk(), t.isfifo(), t.issparse(), t.isdev(), t.path, t.linkpath); r(t.get_info)
t.path = "b"; t.linkpath = "c"; print(t.name, t.linkname, t.replace(name="z", mode=0o600, deep=False).name, t.name); r(t.replace, nothing=1); r(tarfile.TarInfo, 5)
for fmt in (tarfile.USTAR_FORMAT, tarfile.GNU_FORMAT, tarfile.PAX_FORMAT, 9):
    for t in (info("plain", b"12345", mode=0o640, uid=501, gid=20, uname="me", gname="staff"), info("n" * 101), info("d/" * 60 + "x"), info("link", type=tarfile.SYMTYPE, linkname="t" * 120), info("caf\xe9"), info("big", uid=0o10000000, size=8 ** 11), info("neg", mtime=-1.5), info("float", mtime=1.25), info("dir", type=tarfile.DIRTYPE), info("sur\udcff"), info("dev", type=tarfile.CHRTYPE, devmajor=3, devminor=4)):
        try: b = t.tobuf(fmt, "utf-8", "surrogateescape"); print(fmt, ascii(t.name[:9]), len(b), zlib.crc32(b)); back = tarfile.TarInfo.frombuf(b[-512:], "utf-8", "surrogateescape"); print(ascii(back.name[:12]), back.size, back.chksum, back.type)
        except Exception as e: print(fmt, ascii(t.name[:9]), type(e).__name__, e)
for b in (b"", b"x" * 100, bytes(512), b"x" * 512): r(tarfile.TarInfo.frombuf, b, "ascii", "strict")
r(info("caf\xe9").tobuf, tarfile.GNU_FORMAT, "ascii", "strict"); r(info("a", uid=-5).tobuf, tarfile.USTAR_FORMAT); r(info("a", mtime=8 ** 11).tobuf, tarfile.USTAR_FORMAT)

# writing and reading, every mode
def fill(tar):
    add(tar, "one.txt", b"1" * 1000, mode=0o600); add(tar, "dir", type=tarfile.DIRTYPE, mode=0o755); add(tar, "dir/two", b"two\nlines\nhere"); add(tar, "dir/ln", type=tarfile.SYMTYPE, linkname="two"); add(tar, "hard", type=tarfile.LNKTYPE, linkname="one.txt"); add(tar, "fifo", type=tarfile.FIFOTYPE); add(tar, "long/" * 30 + "name", b"deep"); add(tar, "\u4e2d\u6587", b"text")
for mode in ("", ":", "|", ":gz", "|gz", ":bz2", "|bz2", ":xz", "|xz", ":zst", "|zst"):
    b = io.BytesIO()
    with tarfile.open(mode="w" + mode, fileobj=b) as tar: fill(tar); print(mode, type(tar).__name__, tar.mode, tar.name, tar.format, len(tar.getmembers()), tar.offset)
    raw = b.getvalue()
    for reading in ("r", "r:*", "r" + (mode if mode not in ("", ":") else ":"), "r|*"):
        with tarfile.open(mode=reading, fileobj=io.BytesIO(raw)) as tar:
            print(reading, [(t.name[-12:], t.size, t.type, tar.extractfile(t).read()[:5] if t.isreg() else None) for t in tar])
with open("t.tar", "wb") as f: tarfile.open(mode="w", fileobj=f).close()
print(os.path.getsize("t.tar"), tarfile.is_tarfile("t.tar"), tarfile.is_tarfile(io.BytesIO(b"no")), tarfile.is_tarfile(io.BytesIO(raw))); r(tarfile.is_tarfile, "none")
for fmt in (tarfile.USTAR_FORMAT, tarfile.GNU_FORMAT, tarfile.PAX_FORMAT):
    b = io.BytesIO()
    with tarfile.open(mode="w", fileobj=b, format=fmt, pax_headers={"comment": "global \xe9"}) as tar:
        add(tar, "x" * 90, b"abc", mtime=5.5 if fmt == tarfile.PAX_FORMAT else 5); add(tar, "y" * 99, type=tarfile.SYMTYPE, linkname="z" * 100)
        try: add(tar, "w" * 300, b"q")
        except ValueError as e: print(e)
    with tarfile.open(fileobj=io.BytesIO(b.getvalue())) as tar: print(fmt, [fields(t) for t in tar.getmembers()], tar.pax_headers, tar.getnames() == [t.name for t in tar])

# names, lookups, links, iteration, listing
b = io.BytesIO()
with tarfile.open(mode="w", fileobj=b) as tar: fill(tar); add(tar, "one.txt", b"second"); add(tar, "bad", type=tarfile.SYMTYPE, linkname="nowhere")
raw = b.getvalue(); tar = tarfile.open(fileobj=io.BytesIO(raw)); print(tar.next().name, tar.next().name, tar.getmember("one.txt").size, tar.getmember("dir/").name, len(tar.getmembers()), tar.next()); r(tar.getmember, "none"); print(tar.extractfile("hard").read()[:4], tar.extractfile("dir/ln").read(), tar.extractfile("dir")); r(tar.extractfile, "bad"); r(tar.extractfile, "none")
f = tar.extractfile("dir/two"); print(type(f).__name__, isinstance(f, io.BufferedReader), f.name, f.readable(), f.writable(), f.seekable(), f.readline(), f.tell(), f.seek(-4, 2), f.read(), f.seek(0), f.readlines(), f.read(1)); f.close(); r(f.read)
tar.list(); tar.list(verbose=False, members=tar.getmembers()[:3]); print(tar.closed); tar.close(); print(tar.closed); r(tar.getmembers); r(tar.next); r(tar.add, "x")
class Mine(tarfile.TarInfo): pass
tar = tarfile.open(fileobj=io.BytesIO(raw), tarinfo=Mine); print(type(tar.next()).__name__); tar.close(); tar = tarfile.TarFile.taropen("t.tar"); print(tar.getmembers(), tar.name == os.path.join(root, "t.tar")); tar.close()

# open errors
for a, k in (((None, "r"), {}), ((None, "z"), {"fileobj": io.BytesIO()}), (("none.tar",), {}), (("t.tar", "q"), {}), (("t.tar", "r:rar"), {}), (("t.tar", "r|rar"), {}), (("t.tar", "r:gz"), {}), (("t.tar", "r:bz2"), {}), (("t.tar", "r:xz"), {}), (("t.tar", "r:zst"), {}), (("t.tar", "r|gz"), {}), ((None, "r"), {"fileobj": io.BytesIO(b"junk" * 300)}), ((None, "r:"), {"fileobj": io.BytesIO(b"")}), ((None, "r"), {"fileobj": io.BytesIO(raw[:700])}), (("t.tar", "x"), {}), (("t.tar", "w|gz"), {"compresslevel": 12}), (("t.tar", "rw"), {}), ((None, "w:xz"), {"fileobj": io.BytesIO(), "preset": 77})): r(tarfile.open, *a, **k)
bad = bytearray(raw); bad[1600] ^= 1; tar = tarfile.open(fileobj=io.BytesIO(bytes(bad))); r(tar.getnames); tar = tarfile.open(fileobj=io.BytesIO(bytes(bad)), ignore_zeros=True); print(len(tar.getnames())); cut = tarfile.open(fileobj=io.BytesIO(raw[:3000])); r(cut.getnames); cut = tarfile.open(fileobj=io.BytesIO(raw[:900])); r(lambda: cut.extractfile("one.txt").read())

# adding from the file system
os.makedirs("src/sub"); open("src/a", "w").write("alpha"); os.chmod("src/a", 0o640); os.utime("src/a", (5, 6)); os.link("src/a", "src/h"); os.symlink("a", "src/s"); os.mkfifo("src/p"); open("src/sub/b", "w").write("beta"); os.chmod("src/sub/b", 0o4755)
def keep(t): print("filter", t.name, t.type); t.uid = t.gid = 7; t.uname = t.gname = "u"; t.mtime = 9; return None if t.name.endswith("p") else t
with tarfile.open("s.tar", "w") as tar: tar.add("src", filter=keep); tar.add("src/a", "again", recursive=False); r(tar.add, "none"); r(tar.gettarinfo, "none"); t = tar.gettarinfo("src/sub/b", "/abs/b"); print(t.name, oct(t.mode), t.size); t = tar.gettarinfo(fileobj=open("src/a", "rb")); print(t.name, t.uid == os.getuid(), t.mtime); r(tar.addfile, info("x", b"12"))
with tarfile.open("s.tar") as tar: print([(t.name, t.type, oct(t.mode), t.size, t.linkname) for t in tar])
with tarfile.open("s.tar", "a") as tar: add(tar, "more", b"m"); r(tar.getmember, "none")
with tarfile.open("d.tar", "w", dereference=True) as tar: tar.add("src/s", "s"); tar.add("src/h", "h"); print([(t.name, t.type, t.size) for t in tar.getmembers()])
r(tarfile.open, "d.tar", "x"); r(tarfile.open, "z.tar.gz", "a:gz")

# extraction and its filters
with tarfile.open("s.tar") as tar: tar.extractall("o1", filter="data"); tar.extractall("o2", filter="tar"); tar.extractall("o3", filter="fully_trusted"); tar.extractall("o4", members=[tar.getmember("src/a")]); tar.extract("src/sub/b", "o5", filter="data"); tar.extract("src/a", "o6", set_attrs=False); r(tar.extract, "none"); r(tar.extractall, "o7", filter="odd"); r(tar.extractall, "o8", filter=lambda t, p: None)
for n in ("o1", "o2", "o3", "o4", "o5", "o6", "o8"): print(tree(n))
print(os.stat("o1/src/a").st_mtime, os.path.samefile("o1/src/a", "o1/src/h"))
cases = [info("/abs/x", b"1"), info("../up", b"1"), info("a/../../up"), info("ok", mode=0o7777), info("ok", mode=0o200), info("l", type=tarfile.SYMTYPE, linkname="/etc/passwd"), info("l", type=tarfile.SYMTYPE, linkname="../x"), info("d/l", type=tarfile.SYMTYPE, linkname="../x"), info("d/l", type=tarfile.SYMTYPE, linkname="../../x"), info("h", type=tarfile.LNKTYPE, linkname="../x"), info("h", type=tarfile.LNKTYPE, linkname="a/../b"), info("c", type=tarfile.CHRTYPE), info("f", type=tarfile.FIFOTYPE), info("dir", type=tarfile.DIRTYPE, mode=0o700), info("own", uid=5, gid=6, uname="u", gname="g")]
for t in cases:
    for f in (tarfile.fully_trusted_filter, tarfile.tar_filter, tarfile.data_filter):
        try: v = f(t, os.path.join(root, "dest")); print(f.__name__, v.name, v.mode, v.uid, v.gid, v.uname, v.gname, v.linkname)
        except tarfile.FilterError as e: print(f.__name__, type(e).__name__, str(e).replace(root, "<root>"), e.tarinfo is t)
b = io.BytesIO()
with tarfile.open(mode="w", fileobj=b) as tar: add(tar, "good", b"g"); add(tar, "../evil", b"e"); add(tar, "last", b"l"); add(tar, "badlink", type=tarfile.LNKTYPE, linkname="missing")
for level in (0, 1, 2):
    with tarfile.open(fileobj=io.BytesIO(b.getvalue()), errorlevel=level) as tar: r(tar.extractall, "e%d" % level, filter="data"); print(sorted(os.listdir("e%d" % level)), os.path.exists("evil"))
class Own(tarfile.TarFile): extraction_filter = staticmethod(lambda t, p: print("own", t.name) or t.replace(mode=0o600, deep=False))
with Own.open("s.tar") as tar: tar.extract("src/a", "o9"); print(tree("o9"))
print(tarfile.TarFile.extraction_filter, tarfile.TarFile.errorlevel, tarfile.TarFile.debug, tarfile.TarFile.OPEN_METH)

# old formats: GNU sparse, long names by hand, extended headers
sparse = tarfile.TarInfo("sp"); sparse.type = tarfile.GNUTYPE_SPARSE; sparse.size = 512; h = bytearray(sparse.tobuf(tarfile.GNU_FORMAT)); h[386:410] = b"%011o\0%011o\0" % (1024, 512); h[483:495] = b"%011o\0" % 1536; h[148:156] = b" " * 8; h[148:156] = b"%06o\0 " % sum(h)
raw = bytes(h) + b"D" * 512 + bytes(1024)
with tarfile.open(fileobj=io.BytesIO(raw)) as tar: t = tar.next(); print(t.name, t.size, t.sparse, t.issparse()); d = tar.extractfile(t).read(); print(len(d), d.count(b"D"), d[:1024].count(0)); tar.extractall("sp", filter="data"); print(os.path.getsize("sp/sp"))
b = io.BytesIO()
with tarfile.open(mode="w", fileobj=b, format=tarfile.PAX_FORMAT) as tar: t = info("p", b"xy"); t.pax_headers = {"SCHILY.xattr.user.k": "v", "atime": "1.5", "size": "2", "uid": "77"}; tar.addfile(t, io.BytesIO(b"xy"))
with tarfile.open(fileobj=io.BytesIO(b.getvalue())) as tar: t = tar.next(); print(t.uid, t.size, sorted(t.pax_headers.items()), tar.extractfile(t).read())

# the command line
def main(*a):
    old = sys.argv, sys.stdout, sys.stderr; sys.argv = ["tarfile", *a]; sys.stdout = sys.stderr = io.StringIO()
    try:
        try: tarfile.main()
        except SystemExit as e: print("exit", e.code)
        text = sys.stdout.getvalue()
    finally: sys.argv, sys.stdout, sys.stderr = old
    print(a, re.sub("0x[0-9a-f]+", "0x", text.replace(root, "<root>")))
main("-c", "cli.tgz", "src/a", "src/sub"); main("-l", "cli.tgz"); main("-t", "cli.tgz"); main("-v", "-t", "cli.tgz"); main("-v", "-e", "cli.tgz", "cli"); print(tree("cli")); main("-t", "src/a"); main("--filter", "data", "-l", "cli.tgz")
os.chdir(old_folder); shutil.rmtree(root)
