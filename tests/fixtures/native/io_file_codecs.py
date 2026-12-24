"""Text files whose codec or error handler the runtime has no native code for."""
p = "coded.txt"
for enc in ("utf-16", "utf-16-le", "utf-32", "cp1252", "utf-7", "shift_jis", "gb18030"):
    for nl in (None, "\r\n"):
        with open(p, "w", encoding=enc, newline=nl) as f:
            f.write("aé\nz\n" if enc != "shift_jis" else "a日\nz\n"); print(enc, f.encoding, f.tell(), end=" ")
        with open(p, "a", encoding=enc) as f: f.write("more")
        with open(p, encoding=enc) as f: print(repr(f.readline()), f.tell(), repr(f.read()), f)
        print(open(p, "rb").read())
import codecs
codecs.register_error("dots", lambda e: ("...", e.end))
with open(p, "w", encoding="ascii", errors="dots") as f: f.write("aé€b")
print(open(p).read())
with open(p, "wb") as f: f.write(b"a\xffb")
with open(p, encoding="utf-8", errors="dots") as f: print(f.read(), f.errors)
