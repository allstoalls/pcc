"""str.encode and bytes.decode through codecs and handlers without native code."""
s = "aé€\U0001f600ł"
for e in ("utf-16", "utf-32", "utf-16-le", "utf-32-be", "utf-7", "cp1252", "cp437", "koi8-r", "iso8859-15", "mac-roman", "utf-8-sig", "U8", "windows-1251", "hp-roman8", "tis-620"):
    for h in ("strict", "ignore", "replace", "backslashreplace", "xmlcharrefreplace", "namereplace"):
        try: b = s.encode(e, h); print(e, h, b, b.decode(e))
        except Exception as x: print(e, h, type(x).__name__, x, getattr(x, "__notes__", None))
for e in ("nope", "hex", "rot13", "undefined", "utf-16"):
    for d in (b"", b"\xff\xfea", b"ab"):
        try: print(e, d.decode(e))
        except Exception as x: print(e, type(x).__name__, x, getattr(x, "__notes__", None))
    try: print(e, "".encode(e), "a".encode(e))
    except Exception as x: print(e, type(x).__name__, x)
print(str(b"\x80a", "cp1252"), bytes("ł", "iso8859-2"), bytearray("€", "cp1252"), str(bytearray(b"\xa4"), "iso8859-15"), str(memoryview(b"\xa4"), "iso8859-15"))
import sys
def f(s, e): return s.encode(e), s.encode(e).decode(e)
print(f("é", "cp437"), f("é", "utf-8"), sys.getdefaultencoding())
