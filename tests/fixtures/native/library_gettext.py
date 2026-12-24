import gettext, io, struct, os, tempfile
def mo(entries):
    ids = b""; strs = b""; off = []
    for k, v in sorted(entries.items()):
        off.append((len(ids), len(k), len(strs), len(v))); ids += k + b"\0"; strs += v + b"\0"
    n = len(off); ks = 28 + 16 * n; vs = ks + len(ids); o1 = []; o2 = []
    for a, b, c, e in off: o1 += [b, a + ks]; o2 += [e, c + vs]
    return struct.pack("<Iiiiiii", 0x950412de, 0, n, 28, 28 + n * 8, 0, 0) + struct.pack("<%di" % (4 * n), *(o1 + o2)) + ids + strs
data = mo({b"": b"Content-Type: text/plain; charset=UTF-8\nPlural-Forms: nplurals=3; plural=(n==1 ? 0 : n%10>=2 && n%10<=4 && (n%100<10 || n%100>=20) ? 1 : 2);\nX-N: v\n", b"hello": "ahój".encode(), b"file\0files": b"soubor\0soubory\0souboru", b"menu\x04open": b"otevrit", b"c\x04d\0ds": b"1\x002\x003"})
t = gettext.GNUTranslations(io.BytesIO(data))
print(t.gettext("hello"), t.gettext("nope"), [t.ngettext("file", "files", n) for n in (1, 2, 5, 22, 12)], t.pgettext("menu", "open"), t.npgettext("c", "d", "ds", 3), t.ngettext("a", "b", 2), t.info(), t.charset())
print([gettext.c2py("n>1")(k) for k in range(3)], [gettext.c2py("(n%2 != 1) ? 3 : !n")(k) for k in range(3)])
for bad in ("n+", "x", "n ? 1", "(n", "n" * 3, "1 2"):
    try: print(gettext.c2py(bad)(1))
    except ValueError as e: print(e)
with tempfile.TemporaryDirectory() as d:
    os.makedirs(d + "/cs/LC_MESSAGES"); open(d + "/cs/LC_MESSAGES/app.mo", "wb").write(data)
    print(gettext.find("app", d, ["cs_CZ.UTF-8", "de"]).replace(d, ""), gettext.find("zz", d, ["cs"]), gettext.translation("app", d, ["cs"]).gettext("hello"), gettext.translation("zz", d, ["cs"], fallback=True).gettext("hello"))
    try: gettext.translation("zz", d, ["cs"])
    except FileNotFoundError as e: print(e)
    gettext.bindtextdomain("app", d); gettext.textdomain("app"); os.environ["LANGUAGE"] = "cs"; print(gettext.gettext("hello"), gettext.dgettext("app", "hello"), gettext.textdomain(), gettext.ngettext("file", "files", 3), gettext.pgettext("menu", "open"))
try: gettext.GNUTranslations(io.BytesIO(b"123456789012345678901234567890"))
except OSError as e: print(e)
f = gettext.NullTranslations(); f.add_fallback(t); print(f.gettext("hello"), f.ngettext("x", "y", 1), f.info())
