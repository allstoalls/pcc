"""The codec registry, incremental and stream codecs, and encodings."""
import codecs
def h(e):
    if isinstance(e, UnicodeEncodeError): return ("<" + e.object[e.start:e.end] + ">" if e.object[e.start] < "\xff" else b"[]", e.end)
    return ("{" + e.object[e.start:e.end].hex() + "}", e.end)
codecs.register_error("mine", h)
print("aé€b".encode("ascii", "mine") if False else "a€b".encode("ascii", "mine"), b"a\xffb".decode("utf-8", "mine"), "x\u20ac".encode("cp437", "mine"), codecs.lookup_error("mine") is h)
print(codecs.encode(b"ab", "hex"), codecs.decode("6162", "hex"), codecs.encode("Hello", "rot13"), codecs.encode(b"abc", "base64"), codecs.decode(b"YWJj\n", "base64"))
for f in (lambda: codecs.lookup("nope"), lambda: "a".encode("ascii", "nohandler"), lambda: "é".encode("ascii", "nohandler"), lambda: codecs.lookup_error("nohandler"), lambda: "a".encode("hex"), lambda: b"a".decode("hex"), lambda: codecs.decode("zz", "hex"), lambda: codecs.register_error("x", 3)):
    try: print(f())
    except Exception as x: print(type(x).__name__, x, getattr(x, "__notes__", None))
i = codecs.lookup("UTF-16"); print(i.name, repr(i).partition(" at ")[0], i._is_text_encoding, len(i), codecs.lookup("latin1").name)
d = codecs.getincrementaldecoder("utf-8")(); print([d.decode(bytes([b])) for b in "é€".encode()], d.decode(b"", True))
d = codecs.getincrementaldecoder("utf-16")("replace"); print([d.decode(bytes([b])) for b in "é€".encode("utf-16")])
e = codecs.getincrementalencoder("utf-16")(); print(e.encode("a"), e.encode("b"), list(codecs.iterencode(["a", "é"], "utf-8-sig")), list(codecs.iterdecode([b"\xff\xfe", b"a", b"\0"], "utf-16")))
def search(n):
    if n == "my-codec" or n == "my_codec": return codecs.CodecInfo(lambda s, e="strict": (s.upper().encode(), len(s)), lambda b, e="strict": (bytes(b).decode().lower(), len(b)), name="my")
codecs.register(search); print("abc".encode("my-codec"), b"ABC".decode("my codec") if False else b"ABC".decode("my-codec")); codecs.unregister(search)
try: "a".encode("my-codec")
except LookupError as x: print(x)
import codecs, io, os
p = "/tmp/pcc_codecs_test.txt"
with codecs.open(p, "w", "utf-16") as f: f.write("aé\n"); f.write("b€\n")
print(open(p, "rb").read()); 
with codecs.open(p, "r", "utf-16") as f: print(f.readline(), f.read())
with codecs.open(p, encoding="utf-16") as f: print(list(f))
r = codecs.getreader("cp1252")(io.BytesIO(b"\x80a\nb")); print(r.read(1), r.readlines())
w = io.BytesIO(); codecs.getwriter("cp1252")(w).write("€"); print(w.getvalue()); os.remove(p)
print(codecs.escape_decode(b"a\\n\\x41"), codecs.BOM_UTF8, codecs.charmap_build("abc"), codecs.unicode_escape_decode("\\u20ac\\N{DIGIT ONE}"), codecs.utf_8_decode(b"a\xc3"))
s = codecs.EncodedFile(io.BytesIO("é".encode("latin-1")), "utf-8", "latin-1"); print(s.read())
import encodings, encodings.aliases
print(encodings.normalize_encoding("UTF 8"), encodings.aliases.aliases["u8"], "bücher".encode("punycode"), b"bcher-kva".decode("punycode"))
print("bücher.example".encode("idna"), b"xn--bcher-kva.example".decode("idna"), "faß".encode("idna"))
print(encodings.search_function("utf-8").name)
