import struct
for f in ("F", "D", "Zf", "Zd", "G", "<Zd", "<D", "2Zd", "2D", "Z", "Zi", "Z d", "ZfZd", "zD", "cD", "cF", "=cD", ">hF2D", "0D", "3"):
    try: print(f, struct.calcsize(f), struct.Struct(f).format)
    except Exception as e: print(f, type(e).__name__, e)
for f in ("Zd", ">D", "<2F", "!Zfh", "cD"):
    a = [1.5 - 2j] if f != "<2F" else [2, 0.5]
    if f == "!Zfh": a.append(7)
    if f == "cD": a.insert(0, b"x")
    data = struct.pack(f, *a); print(f, data, struct.unpack(f, data), list(struct.iter_unpack(f, data * 2)), struct.unpack_from(f, bytearray(data)))
class C:
    def __complex__(self): return 3 + 4j
for v in ("a", None, 1, 1.5, True, "1", C(), 1e300, b"a"):
    try: print(struct.pack("<F", v))
    except Exception as e: print(type(e).__name__, e)
class S(str): pass
class R:
    def __complex__(self): raise ValueError("no")
class I:
    def __index__(self): return 9
class Fl:
    def __float__(self): return 2.5
for v in (S("1"), R(), I(), Fl(), -1 + 0j, 10 ** 400, float("nan")):
    try: print(struct.pack("D", v))
    except Exception as e: print(type(e).__name__, e)
for f in ("F", "@F", "=F", "<F", ">F", "Zf", ">2Zf"):
    try: print(f, struct.pack(f, *[1e300] * (2 if "2" in f else 1)))
    except Exception as e: print(f, type(e).__name__, e)
b = bytearray(40); struct.pack_into("cZd", b, 3, b"q", 1j); print(b, struct.unpack_from("cZd", b, 3))
print(struct.unpack("2F", struct.pack("2F", 1, 2j)), struct.pack("bF", 1, 1j), struct.calcsize("bFbD"))
