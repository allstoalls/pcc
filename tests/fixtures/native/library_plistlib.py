import plistlib, datetime, io, platform, sys, copy, pickle
d = {"a": 1, "b": [1.5, True, False, "x<y"], "c": b"\x00\x01data" * 12, "d": datetime.datetime(2020, 1, 2, 3, 4, 5), "e": {"n": "\u4e2d", "m": {}}, "f": [], "neg": -5, "big": 1 << 63}
x = plistlib.dumps(d); print(x.decode()); print(plistlib.loads(x) == d, plistlib.loads(x, dict_type=lambda: {"z": 0})["z"], plistlib.dumps(d, sort_keys=False)[-60:])
b = plistlib.dumps(d | {"u": plistlib.UID(5), "s": "\u4e2d" * 20, "t": ["same", "same"]}, fmt=plistlib.FMT_BINARY); print(b); print(plistlib.loads(b)["u"], plistlib.loads(b)["s"], plistlib.loads(b, fmt=plistlib.FMT_BINARY)["d"])
f = io.BytesIO(); plistlib.dump([1, 2], f); f.seek(0); print(plistlib.load(f), plistlib.FMT_XML, plistlib.UID(1) == plistlib.UID(1), copy.copy(plistlib.UID(3)), pickle.loads(pickle.dumps(plistlib.UID(4))), hash(plistlib.UID(2)) == hash(plistlib.UID(2)))
print(plistlib.loads("<plist><array><integer>0x10</integer><integer> -7 </integer><real>1e3</real><data> AAE= </data><date>2020-01-02T03:04:05Z</date><true/><string/><string>&#65;</string></array></plist>"))
print(plistlib.loads("<?xml version='1.0' encoding='utf-16'?><plist><string>\u4e2d</string></plist>".encode("utf-16")))
aware = datetime.datetime(2020, 1, 2, 3, 4, 5, tzinfo=datetime.timezone(datetime.timedelta(hours=2))); print(plistlib.loads(plistlib.dumps(aware, aware_datetime=True), aware_datetime=True), plistlib.dumps(aware, aware_datetime=True)[-60:])
for bad in (b"", b"<plist><dict><key>a</key></dict></plist>", b"junk", b"<plist><integer>x</integer></plist>", b"<plist version='1.0'><dict><string>x</string></dict></plist>", b"bplist00zz", b"<!DOCTYPE plist [<!ENTITY e 'x'>]><plist><string>&e;</string></plist>", b"<plist><dict><key>a</key><key>b</key></dict></plist>", b"<plist><nope/></plist>", b"<plist><date>x</date></plist>", b"bplist00" + b"\xff" * 40):
    try: print(plistlib.loads(bad))
    except Exception as e: print(type(e).__name__, e)
for value in ({1: 2}, {"a": None}, [object], plistlib.UID, 1 << 64, "a\x00b"):
    for fmt in (plistlib.FMT_XML, plistlib.FMT_BINARY):
        try: print(plistlib.dumps(value, fmt=fmt))
        except Exception as e: print(type(e).__name__, e)
print(plistlib.dumps({1: 2, "a": 3}, skipkeys=True))
if sys.platform == "darwin":
    with open("/System/Library/CoreServices/SystemVersion.plist", "rb") as f: print(plistlib.load(f)["ProductName"])
print(platform.mac_ver(), platform.platform().partition("-with-")[0])  # a static program names no glibc
