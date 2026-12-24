"""What the methods and attributes of open, closed and detached files answer."""
import io, os, sys
p = "messages.txt"
def t(label, f):
    try: r = f()
    except BaseException as e: print(label, "!", type(e).__module__, type(e).__name__, e, getattr(e, "errno", None), getattr(e, "filename", None))
    else: print(label, "=", r if not isinstance(r, io.IOBase) else type(r).__name__)
open(p, "w").write("ab\r\ncd\re\n")
for nl in ("x", 3, b"\n", "\n\r"):
    t(f"newline {nl!r}", lambda: open(p, newline=nl))
t("bin nl", lambda: open(p, "rb", newline="\n"))
r = open(p); w = open("messages2.txt", "w"); rb = open(p, "rb"); wb = open("messages3.txt", "wb"); rr = open(p, "rb", 0); wr = open("messages4.txt", "wb", 0); rw = open(p, "r+b")
for n, f in dict(r=r, w=w, rb=rb, wb=wb, rr=rr, wr=wr, rw=rw).items():
    print(n, repr(f))
    for m, a in (("read", ()), ("read", (-2,)), ("readline", ()), ("readline", ("x",)), ("readlines", ()), ("write", ("x",)), ("write", (b"x",)), ("write", (3,)),
                 ("read1", ()), ("readinto", (bytearray(2),)), ("readinto1", (bytearray(2),)), ("readinto", (b"xx",)), ("peek", ()), ("readall", ()), ("truncate", ()), ("truncate", (-1,)), ("truncate", ("x",)),
                 ("seek", (-1,)), ("seek", (1, 1)), ("seek", (1, 2)), ("seek", (0, 9)), ("seek", ("x",)), ("seek", ()), ("seek", (1.5,)), ("tell", ()), ("tell", (1,)), ("seekable", ()), ("isatty", ()), ("writelines", (3,)), ("writelines", ([3],)), ("flush", (1,)), ("fileno", ()), ("detach", (1,)), ("reconfigure", ())):
        if m == "seek" and n in ("r", "w") and a in (("x",), (1.5,)):
            continue  # a text file of CPython compares the offset with 0 first
        def go():
            f.seek(0); return getattr(f, m)(*a)
        t(f"  {m}{a}", go)
    for a in ("name", "mode", "encoding", "errors", "newlines", "line_buffering", "write_through", "buffer", "raw", "closefd", "closed", "nope"):
        t(f"  .{a}", lambda: getattr(f, a))
for n, f in dict(r=r, w=w, rb=rb, wb=wb, rr=rr, wr=wr).items():
    f.close(); print(n, repr(f))
    for m, a in (("read", ()), ("readline", ()), ("readlines", ()), ("write", (b"x",)), ("write", ("x",)), ("read1", ()), ("readinto", (bytearray(2),)), ("peek", ()), ("readall", ()), ("truncate", ()), ("seek", (0,)), ("tell", ()), ("seekable", ()), ("readable", ()), ("writable", ()), ("isatty", ()), ("writelines", ([],)), ("flush", ()), ("fileno", ()), ("close", ()), ("__enter__", ()), ("__exit__", (None, None, None)), ("detach", ()), ("reconfigure", ()), ("__iter__", ()), ("__next__", ())):
        t(f"  {m}{a}", lambda: getattr(f, m)(*a))
    for a in ("name", "mode", "encoding", "errors", "newlines", "line_buffering", "write_through", "buffer", "raw", "closefd", "closed"):
        t(f"  .{a}", lambda: getattr(f, a))
f = open(p); b = f.detach(); print(repr(f) if 0 else "", b)
for m, a in (("read", ()), ("readline", ()), ("write", ("x",)), ("seek", (0,)), ("tell", ()), ("seekable", ()), ("readable", ()), ("fileno", ()), ("flush", ()), ("close", ()), ("detach", ()), ("reconfigure", ()), ("__enter__", ())):
    t(f"  {m}{a}", lambda: getattr(f, m)(*a))
for a in ("name", "mode", "encoding", "errors", "newlines", "line_buffering", "buffer", "closed"):
    t(f"  .{a}", lambda: getattr(f, a))
t("repr", lambda: repr(f))
r = b.detach(); print(r)
for m, a in (("read", ()), ("readline", ()), ("peek", ()), ("seek", (0,)), ("tell", ()), ("seekable", ()), ("readable", ()), ("fileno", ()), ("flush", ()), ("close", ()), ("detach", ()), ("__enter__", ())):
    t(f"  {m}{a}", lambda: getattr(b, m)(*a))
for a in ("name", "mode", "raw", "closed"):
    t(f"  .{a}", lambda: getattr(b, a))
t("repr", lambda: repr(b))
r.close(); print(r)
