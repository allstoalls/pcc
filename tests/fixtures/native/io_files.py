"""Files: line ends, reading ahead, the layers below them and reconfigure()."""
import io, os
p = "lines.txt"
open(p, "wb").write("α\r\nbéta\rγ\nδ\r".encode())
for nl in (None, "", "\n", "\r", "\r\n"):
    with open(p, newline=nl) as f:
        print(repr(nl), list(f), f.newlines)
    with open(p, newline=nl) as f:
        # tell() of a text file is opaque: only seek() can tell what it means.
        print(repr(nl), f.readline(), f.readline(3), f.read(2), end=" ")
        at = f.tell(); rest = f.read(); f.seek(at); print(rest == f.read(), rest)
    with open(p + "w", "w", newline=nl) as f:
        print(f.write("a\nb\r\nc\r"), f.tell())
    print(open(p + "w", "rb").read())
with open(p, "rb") as f:
    print(f.readline(), f.peek(2)[:2], f.read1(3), f.read(2), f.tell(), f.raw.tell(), f.read())
with open(p, "r+b") as f:
    print(f.read(3), f.write(b"XY"), f.tell(), f.read(), f.seek(0), f.read())
    b = bytearray(4); f.seek(1); print(f.readinto(b), b, f.readinto1(memoryview(b)[:2]), b)
    print(f.truncate(5), f.tell(), f.seek(0, 2))
with open(p, "rb", buffering=0) as f:
    print(type(f).__name__, f.read(3), f.readall(), f.read(1), f.tell(), f.readline())

import sys
f = open("layers.txt", "w+", encoding="utf-8")
print(f, f.buffer, f.buffer.raw, f.buffer.raw.fileno() == f.fileno())
print(isinstance(f, io.TextIOBase), isinstance(f, io.TextIOWrapper), isinstance(f.buffer, io.BufferedRandom), isinstance(f.buffer, io.BufferedIOBase), isinstance(f.buffer.raw, io.RawIOBase), isinstance(f, io.IOBase), isinstance(f.buffer, io.TextIOBase))
print(type(f), type(f.buffer), type(f.buffer.raw), type(f).__mro__)
print(f.write("héllo\nworld\n"), f.flush(), f.buffer.write(b"raw\n"), f.flush(), f.seek(0), f.readlines())
print(f.buffer is f.buffer, f.buffer.raw is f.buffer.raw)
b = f.buffer
f.close(); print(b.closed, b.raw.closed, f.closed)
g = open("layers.txt")
g.buffer.close(); print(g.closed)
try: g.read()
except ValueError as e: print(e)
h = open("layers.txt", encoding="ascii", errors="replace", newline="")
print(h.encoding, h.errors, h.newlines, h.line_buffering, h.write_through, h.name, h.mode)
print(h.read()); d = h.detach(); print(d, d.read(), d.seek(0), io.TextIOWrapper(d, "utf-8").read())
print(sys.stdout, sys.stdin, sys.stderr, sys.stdout.buffer, sys.stdout.buffer.raw)
print(sys.stdout.mode, sys.stdout.errors, sys.stderr.errors, sys.stdin.buffer.mode, sys.stdout.newlines)

sys.stdout.reconfigure(line_buffering=True); print(sys.stdout.line_buffering)
sys.stdout.reconfigure(encoding="latin-1", errors="replace"); print("e", sys.stdout.encoding)
sys.stdout.reconfigure(encoding="utf-8", newline="\r\n"); print("é€", sys.stdout.errors)
sys.stdout.reconfigure(newline="\n", errors="strict"); print("done")
try: sys.stdout.reconfigure(1)
except TypeError: print("keywords only")
sys.stdout.write("w\n"); sys.stdout.buffer.write(b"b\n"); sys.stdout.flush()
old = sys.stdout; sys.stdout = io.StringIO(); print("captured"); s = sys.stdout.getvalue(); sys.stdout = old; print(repr(s))
f = open("changed.txt", "w"); f.reconfigure(newline="\r\n", encoding="utf-16-le"); f.write("a\n"); f.close(); print(open("changed.txt", "rb").read())
f = open("changed.txt"); f.readline()
try: f.reconfigure(encoding="ascii")
except io.UnsupportedOperation as e: print(type(e), e, type(e).__mro__)
