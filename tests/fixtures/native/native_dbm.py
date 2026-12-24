import _dbm, dbm.ndbm, os, tempfile
d = tempfile.mkdtemp(); p = os.path.join(d, "x")


def show(call):
    try:
        print(call())
    except Exception as error:
        print(type(error).__name__, str(error).replace(d, "D").replace("_dbm.dbm", "dbm"), getattr(error, "errno", None), getattr(error, "filename", "").__class__.__name__)


print(_dbm.library, _dbm.error, _dbm.error.__bases__, dbm.ndbm.open is _dbm.open, dbm.ndbm.error is _dbm.error)
with _dbm.open(p, "c") as db:
    print(type(db), len(db), bool(db), os.listdir(d))
    db["a"] = "1"; db[b"b"] = b"\0\xff"; db["é"] = "ü"; db[b""] = b""; db["big"] = b"x" * 1000
    print(len(db), bool(db), sorted(db.keys()), db["a"], db[b"b"], db["é"], db[""], len(db["big"]))
    print("a" in db, b"q" in db, db.get("a"), db.get("q"), db.get("q", 5), db.setdefault("a", "z"), db.setdefault("new"), db.setdefault("new2", b"v"), db["new"], db["new2"])
    del db["a"]; print(len(db), "a" in db, type(db.keys()))
    show(lambda: db.__setitem__("mv", memoryview(b"mv"))); show(lambda: db[memoryview(b"mv")]); show(lambda: db.get(memoryview(b"mv")))
    show(lambda: db.__setitem__(bytearray(b"ba"), b"")); show(lambda: db[bytearray(b"ba")]); show(lambda: db.get(bytearray(b"ba"))); show(lambda: db.__setitem__("ba", bytearray(b"x"))); show(lambda: db["\ud800"]); show(lambda: "\ud800" in db); show(lambda: db.get("\ud800"))
    show(lambda: db["none"]); show(lambda: db.__delitem__("none")); show(lambda: db[5]); show(lambda: db.__setitem__(5, "a")); show(lambda: db.__setitem__("a", 5))
    show(lambda: 5 in db); show(lambda: db.get(5)); show(lambda: db.setdefault("zz", 5)); show(lambda: iter(db)); show(lambda: db.get(b"zz")); show(lambda: bytearray(b"a") in db)
    show(lambda: db.setdefault("zz", None)); show(lambda: db.__setitem__("huge", b"x" * 100000))
    many = [str(i) for i in range(500)]
    for name in many: db[name] = name * 3
    print(len(db), all(db[name] == (name * 3).encode() for name in many), len(set(db.keys())))
for call in (lambda: db["a"], lambda: len(db), lambda: "a" in db, lambda: db.keys(), lambda: db.get("a"), lambda: bool(db), db.clear, db.close, lambda: db.__enter__() is db, lambda: db.__setitem__("a", "b")):
    show(call)
with _dbm.open(p) as db:
    print(len(db), db["new2"]); show(lambda: db.__setitem__("a", "b")); show(lambda: db.__delitem__("new2")); show(lambda: db.__delitem__("nope"))
with _dbm.open(p.encode(), "w") as db: db.clear(); print(len(db), db.keys(), bool(db))
with _dbm.open(p, "n", 0o600) as db: db["k"] = "v"; print(db.keys(), oct(os.stat(p + ".db").st_mode & 0o777))
for call in (lambda: _dbm.open(os.path.join(d, "none"), "r"), lambda: _dbm.open(p, "x"), lambda: _dbm.open(5), lambda: _dbm.open("a\0b", "c"), lambda: _dbm.open(p, 5), lambda: _dbm.open(p, "r", "s"), lambda: _dbm.open(p, "rw\0"), lambda: type(db)()):
    show(call)
print(dbm.whichdb(p))
try:
    class Sub(type(db)): pass
except TypeError as error: print(error)
class Name:
    def __fspath__(self): return p
_dbm.open(Name(), "r").close()
for name in os.listdir(d): os.unlink(os.path.join(d, name))
os.rmdir(d)
