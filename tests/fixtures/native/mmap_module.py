"""mmap: files and anonymous memory, every method, buffers, errors."""
import gc, mmap, os, re, struct, sys, tempfile, threading, weakref


def r(f, *a, **k):
    try: print(repr(f(*a, **k)))
    except Exception as e: print(type(e).__name__, e, getattr(e, "errno", None))


names = [n for n in dir(mmap) if not n.startswith("_")]
print([(n, getattr(mmap, n)) for n in names if isinstance(getattr(mmap, n), int)]); print(mmap.error, mmap.mmap, mmap.mmap.__doc__)
print([n for n in ("close", "find", "flush", "madvise", "move", "read", "read_byte", "readline", "resize", "rfind", "seek", "seekable", "set_name", "size", "tell", "write", "write_byte", "closed") if hasattr(mmap.mmap, n)])
folder = tempfile.mkdtemp(); path = os.path.join(folder, "data"); page = mmap.PAGESIZE
with open(path, "wb") as f: f.write(b"first line\nsecond line\n" + bytes(range(256)) + b"tail" * 3 + b"x" * (2 * page))
size = os.path.getsize(path)
with open(path, "r+b") as f:
    m = mmap.mmap(f.fileno(), 0); print(m, len(m) == size, m.size() == size, m.tell(), m.closed, m.seekable(), bool(m))
    print(m.readline(), m.readline(), m.tell(), m.read(4), m.read_byte(), m.read(0), m.seek(-5, 2), m.read(None), m.read(), m.readline()); r(m.read_byte)
    print(m[0], m[-1], m[0:5], m[5:0:-1], m[0:20:3], m[5:5], m[size:], m[-4:], m[:0:-size])
    print(m.find(b"line"), m.find(b"line", 7), m.find(b"line", 0, 10), m.rfind(b"line"), m.rfind(b"line", 0, 12), m.find(b"absent"), m.find(b""), m.rfind(b""), m.find(b"tail", -2 * page - 20), m.find(bytearray(b"tail")), m.find(memoryview(b"second")))
    m.seek(0); print(m.write(b"FIRST"), m.tell(), m.write_byte(33), m[:12]); m[0] = 102; m[1:4] = b"irs"; m[4:10:2] = bytearray(b"-+*"); print(m[:12]); m.flush(); m.flush(0, page); m.flush(flags=mmap.MS_ASYNC)
    m.move(20, 0, 5); m.move(1, 0, 10); print(m[:30], b"x" in m, 120 in m, b"\xfe" in m, m.seek(3), m.seek(2, 1), m.seek(0))
    with open(path, "rb") as g: print(g.read(30))
    for bad in (lambda: m[size], lambda: m[-size - 1], lambda: m["a"], lambda: m[1.5], lambda: m[1 << 70], lambda: m.__setitem__(size, 1), lambda: m.__setitem__(0, 256), lambda: m.__setitem__(0, -1), lambda: m.__setitem__(0, b"a"), lambda: m.__setitem__(slice(0, 2), b"abc"), lambda: m.__setitem__(slice(0, 2), "ab"), lambda: m.__setitem__("a", 1), lambda: m.__delitem__(0), lambda: m.__delitem__(slice(0, 1)),
                lambda: m.seek(-1), lambda: m.seek(size + 1), lambda: m.seek(0, 7), lambda: m.seek("a"), lambda: m.write_byte(256), lambda: m.write_byte("a"), lambda: m.write("text"), lambda: m.write(bytes(size + 1)), lambda: m.move(0, 0, size + 1), lambda: m.move(-1, 0, 1), lambda: m.flush(1, size), lambda: m.flush(-1), lambda: m.madvise(0, size), lambda: m.madvise(0, 0, -1), lambda: m.madvise(0, 1, 1 << 63), lambda: m.read("a"), lambda: m.find("a"), lambda: m.find(b"a", "b"), lambda: m.find(5), lambda: m.set_name("n"), lambda: m.set_name(3)): r(bad)
    r(m.madvise, mmap.MADV_NORMAL); r(m.madvise, mmap.MADV_RANDOM, 0, page); r(m.madvise, mmap.MADV_SEQUENTIAL, 0, 10 * size)
    view = memoryview(m); print(view.readonly, view.nbytes == size, view.format, view.obj is m, view[:5].tobytes()); view[0:2] = b"ab"; print(m[:4], m.find(b"ab")); r(m.close); part = view[2:4]; view.release(); r(m.close); del part; gc.collect()
    print(bytes(m)[:4], bytearray(m)[:4], b"".join([m[:2], memoryview(m)[2:4]]), struct.unpack_from("<HB", m, 1), re.search(rb"f.rs", m).span(), re.findall(rb"tail", m)); struct.pack_into(">I", m, 4, 0x41424344); print(m[:10]); gc.collect()
    m.close(); print(m, m.closed); m.close()
    for bad in (m.read, m.tell, m.size, m.flush, m.readline, lambda: m[0], lambda: m.__setitem__(0, 1), lambda: len(m), lambda: m.find(b"a"), lambda: memoryview(m), lambda: list(m), m.__enter__, lambda: m.write(b"a"), lambda: m.seek(0)): r(bad)
    with mmap.mmap(f.fileno(), 40, access=mmap.ACCESS_READ) as ro:
        print(ro, memoryview(ro).readonly, ro[:5])
        for bad in (lambda: ro.__setitem__(0, 1), lambda: ro.write(b"a"), lambda: ro.write_byte(1), lambda: ro.move(0, 1, 1), lambda: ro.__delitem__(0)): r(bad)
        try: struct.pack_into("B", ro, 0, 1)
        except TypeError: print("read-only", ro[0])
        ro.flush(); gc.collect()
    print(ro)
    with mmap.mmap(f.fileno(), page, mmap.MAP_PRIVATE, mmap.PROT_READ) as c: print(c)
    with mmap.mmap(f.fileno(), page, prot=mmap.PROT_WRITE) as c: print(c)
    with mmap.mmap(f.fileno(), page, access=mmap.ACCESS_COPY) as c: c[0:3] = b"ZZZ"; print(c, c[:4]); c.flush()
    with mmap.mmap(f.fileno(), page, access=mmap.ACCESS_WRITE, offset=page) as c: print(c, c[:4]); c[:2] = b"!!"
    with open(path, "rb") as g: g.seek(page); print(g.read(4))
    c = mmap.mmap(f.fileno(), 100, trackfd=False); r(c.size); print(len(c)); c.close()
    for bad in ((f.fileno(), size + 1), (f.fileno(), 0, 1, 3, 0, 10 * page), (f.fileno(), 10, 1, 3, 9), (f.fileno(), 10, 2, 3, 1), (f.fileno(), -1), (f.fileno(), 10, 1, 3, 0, -1), (f.fileno(), 10, 1, 3, 0, 5), ("a", 1), (1.5, 1), (-1, "a"), (999, 10), (-1, 0)):
        r(lambda: mmap.mmap(*bad))
open(os.path.join(folder, "empty"), "wb").close()
with open(os.path.join(folder, "empty"), "r+b") as f: r(mmap.mmap, f.fileno(), 0)


class Named(mmap.mmap):
    def __new__(cls, size, label): return super().__new__(cls, -1, size)
    def __init__(self, size, label): self.label = label


n = Named(3 * 100000, "memory"); print(repr(n), n.label, n.size(), n[:3], n.find(b"\1"), isinstance(n, mmap.mmap)); n[199999:200003] = b"abcd"; n[65535:65538] = b"abc"
print(n.find(b"abcd"), n.rfind(b"abc"), n.rfind(b"abc", 0, 200001), n.find(b"abc", 65536), n.find(b"a", 199999, 200000), len(n.readline())); w = weakref.ref(n); del n; gc.collect(); print(w())
a = mmap.mmap(-1, 5); a[:] = b"hello"; print(list(a), list(reversed(a)), a == a, hash(a) == hash(a), sorted(a)[0], [x for x in a if x > b"g"])
m = mmap.mmap(-1, page); child = os.fork()
if not child: m[:5] = b"child"; os._exit(0)
os.waitpid(child, 0); print(m[:7]); total = [0]


def add(first):
    for i in range(first, page, 4): m[i] = i & 255


threads = [threading.Thread(target=add, args=(k,)) for k in range(4)]; [t.start() for t in threads]; [t.join() for t in threads]; print(m[:] == bytes(i & 255 for i in range(page)))
m.seek(0); rd = open(path, "rb"); print(rd.readinto(m) == page, m[:5]); rd.close(); v = memoryview(m).cast("I"); v[1] = 7; print(m[4:8], v.shape == (page // 4,)); v.release(); m.close()
sys.stdout.flush(); os.remove(path); os.remove(os.path.join(folder, "empty")); os.rmdir(folder)
