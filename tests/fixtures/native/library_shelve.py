import dbm, dbm.dumb, shelve, os, tempfile, shutil, io
d = tempfile.mkdtemp(); p = os.path.join(d, "one")
with dbm.dumb.open(p, "c") as db:
    db[b"a"] = b"1"; db["b"] = "two"; db["key é"] = b"\0\xff"; print(len(db), sorted(db.keys()), db["b"], db.get("zz"), db.get("zz", b"d"), "a" in db, b"q" in db, [k for k in sorted(db)])
    del db["a"]; print(sorted(db.items())); db.sync()
print(sorted(os.listdir(d)), dbm.whichdb(p), dbm.whichdb(os.path.join(d, "none")), dbm.whichdb(__file__))
with dbm.dumb.open(p, "r") as db:
    print(sorted(db.items()))
    for c in (lambda: db.__setitem__("x", "y"), lambda: db["nope"], lambda: db.__delitem__("b")):
        try: print(c())
        except Exception as e: print(type(e).__name__, e)
try: db["b"]
except Exception as e: print(type(e).__name__, e, isinstance(e, dbm.dumb.error))
for c in (lambda: dbm.dumb.open(os.path.join(d, "none"), "r"), lambda: dbm.dumb.open(p, "x"), lambda: dbm.open(os.path.join(d, "none"), "r"), lambda: dbm.open(__file__, "r")):
    try: print(c())
    except Exception as e: print(type(e).__name__, str(e).replace(d, "D").replace(__file__, "F"), isinstance(e, dbm.error))
print(dbm.error[0].__name__, OSError in dbm.error)
s = shelve.Shelf(dbm.dumb.open(os.path.join(d, "two"), "n")); s["k"] = [1, {"a": (2, 3)}]; s["m"] = None; print(sorted(s), s["k"], len(s), "k" in s, s.get("q", 5)); s["k"].append(9); print(s["k"]); s.close()
try: s["k"]
except ValueError as e: print(e)
s = shelve.Shelf({}, writeback=True, protocol=2); s["l"] = [1]; s["l"].append(2); print(s["l"], s.cache); s.sync(); print(s.cache, s["l"], list(s.items())); del s["l"]; print(len(s))
b = shelve.BsdDbShelf({}); print(type(b).__mro__[1].__name__)
with shelve.open(p + "3", flag="n") as t: t["x"] = {"deep": [1.5, "é"]}; print(dict(t))
with shelve.open(p + "3", flag="r") as t: print(dict(t), type(t).__name__)
with shelve.open(p + "4", serializer=lambda o, p: repr(o).encode(), deserializer=lambda b: eval(b)) as t: t["n"] = (1, 2); print(t["n"], t.dict["n"] if hasattr(t.dict, "keys") else None)
shutil.rmtree(d)
