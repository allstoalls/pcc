"""sqlite3: connections, statements, types, rows, functions, hooks, blobs, errors."""
import datetime, gc, os, sqlite3, sys, tempfile, threading, warnings
warnings.simplefilter("ignore", DeprecationWarning)


def r(f, *a, **k):
    try: print(repr(f(*a, **k)))
    except sqlite3.Error as e: print(type(e).__name__, e, getattr(e, "sqlite_errorcode", None), getattr(e, "sqlite_errorname", None))
    except Exception as e: print(type(e).__name__, e)


print(sqlite3.apilevel, sqlite3.paramstyle, sqlite3.sqlite_version_info >= (3, 15, 2), sqlite3.threadsafety in (0, 1, 3), sqlite3.PARSE_DECLTYPES, sqlite3.PARSE_COLNAMES, sqlite3.LEGACY_TRANSACTION_CONTROL)
print([(n, getattr(sqlite3, n)) for n in ("SQLITE_OK", "SQLITE_DENY", "SQLITE_IGNORE", "SQLITE_CREATE_TABLE", "SQLITE_CONSTRAINT_UNIQUE", "SQLITE_LIMIT_SQL_LENGTH", "SQLITE_DBCONFIG_ENABLE_FKEY", "SQLITE_BUSY_SNAPSHOT")])
print([(c.__name__, c.__mro__[1].__name__, c.__module__) for c in (sqlite3.Error, sqlite3.Warning, sqlite3.InterfaceError, sqlite3.DatabaseError, sqlite3.InternalError, sqlite3.OperationalError, sqlite3.ProgrammingError, sqlite3.IntegrityError, sqlite3.DataError, sqlite3.NotSupportedError)])
print([(c.__name__, c.__module__, c.__doc__) for c in (sqlite3.Connection, sqlite3.Cursor, sqlite3.Row, sqlite3.Blob, sqlite3.PrepareProtocol)], sqlite3.Binary, sqlite3.Date, sqlite3.DateFromTicks(0).year in (1969, 1970))
con = sqlite3.connect(":memory:"); cur = con.cursor(); print(con.isolation_level == "", con.in_transaction, con.total_changes, con.row_factory, con.text_factory, con.autocommit, cur.description, cur.rowcount, cur.lastrowid, cur.arraysize, cur.connection is con)
print(cur.execute("create table t(id integer primary key, name text, score real, data blob, big)") is cur, cur.rowcount, cur.description, con.in_transaction)
cur.execute("insert into t values(1, ?, ?, ?, ?)", ("one", 1.5, b"\0\1", None)); print(cur.lastrowid, cur.rowcount, con.in_transaction, con.total_changes)
cur.executemany("insert into t(name, score, data, big) values(:n, :s, :d, :b)", ({"n": n * "é", "s": n / 4, "d": bytes(n), "b": 2 ** (n * 15)} for n in range(1, 5))); print(cur.rowcount, con.total_changes, cur.lastrowid); con.commit(); print(con.in_transaction)
print(cur.execute("select * from t order by id").fetchone(), cur.description); print(cur.fetchmany(), cur.fetchmany(2), cur.fetchall(), cur.fetchone(), cur.fetchmany(3)); print([row for row in con.execute("select name, typeof(big), typeof(score) from t")])
print(con.execute("select 9223372036854775807, -9223372036854775808, 1e999, -0.0, 'a' || char(0) || 'b', x'', '', null, 1.0, 12345678901234567890").fetchone())
for a in ((1 << 63,), (-(1 << 63) - 1,), ("\ud800",), (object,), ([],), ("a", "b"), (), ({},)): r(con.execute, "select ?", a)
print(con.execute("select ?, ?, ?, ?, ?", (True, bytearray(b"ba"), memoryview(b"mv"), 1.25, float("nan"))).fetchone(), con.execute("select ?2, ?1", (1, 2)).fetchone(), con.execute("select :a, @b, $c", {"a": 1, "b": 2, "c": 3}).fetchone())
for sql, a in (("select :a", {}), ("select :a", {"b": 1}), ("select 1; select 2", ()), ("", ()), ("  -- only a comment", ()), ("select", ()), ("select nothing", ()), ("select 1 \0", ()), ("insert into t(id) values(1)", ()), ("select ?", 5), ("select ?", "x"), (5, ()), ("select 1;  -- after", ()), ("select 1; /* x */ ;", ())):
    r(lambda: con.execute(sql, a).fetchall())
r(con.executemany, "select ?", [(1,)]); r(con.executemany, "insert into t(name) values(?)", 5); r(con.executemany, "insert into t(name) values(?)", [5])


class Mapping(dict):
    def __missing__(self, key): return "missing " + key


print(con.execute("select :x", Mapping()).fetchone())
# scripts, transactions, context managers
print(con.executescript("create table u(a unique, b not null, check(a < 100)); insert into u values(1, 2); insert into u values(3, 4);").fetchall(), con.in_transaction); r(con.executescript, "select 1; bad"); r(con.executescript, 5); r(con.executescript, "select 1\0")
for sql in ("insert into u values(1, 1)", "insert into u values(5, null)", "insert into u values(100, 1)", "insert into missing values(1)", "create table u(x)"): r(con.execute, sql)
with con: con.execute("insert into u values(10, 10)")
print(con.in_transaction, con.execute("select count(*) from u").fetchone())
try:
    with con: con.execute("insert into u values(11, 11)"); raise KeyError("out")
except KeyError as e: print(repr(e), con.execute("select count(*) from u").fetchone())
con.execute("begin"); con.execute("insert into u values(12, 12)"); con.rollback(); print(con.execute("select max(a) from u").fetchone(), con.in_transaction); con.isolation_level = None; con.execute("insert into u values(13, 13)"); print(con.in_transaction, con.isolation_level); con.isolation_level = "IMMEDIATE"; con.execute("delete from u where a = 13"); print(con.in_transaction, con.isolation_level); con.commit()
for v in ("bad", 5, "exclusive", "Deferred", b"x"):
    try: con.isolation_level = v
    except Exception as e: print(type(e).__name__, e)
    else: print(con.isolation_level)
try: del con.isolation_level
except Exception as e: print(type(e).__name__, e)
con.isolation_level = ""
auto = sqlite3.connect(":memory:", autocommit=False); print(auto.in_transaction, auto.autocommit); auto.execute("create table a(b)"); auto.commit(); print(auto.in_transaction); auto.autocommit = True; print(auto.in_transaction, auto.autocommit); auto.commit(); auto.rollback()
try: auto.autocommit = 5
except Exception as e: print(type(e).__name__, e)
auto.close(); r(auto.execute, "select 1"); r(auto.commit); r(lambda: auto.in_transaction); r(lambda: auto.total_changes); r(auto.cursor); auto.close()
for k in ({"autocommit": 7}, {"isolation_level": "no"}, {"timeout": "a"}, {"detect_types": "a"}, {"factory": 5}, {"cached_statements": "a"}): r(sqlite3.connect, ":memory:", **k)
r(sqlite3.connect, 5); r(sqlite3.connect, "a\0b"); r(sqlite3.connect, "/no such folder/x.db")
# rows
con.row_factory = sqlite3.Row; row = con.execute("select 1 as A, 'x' as b, 2.5 as \"C d\"").fetchone(); print(tuple(row), row.keys(), row["a"], row["B"], row["c D"], row[-1], row[0:2], len(row), list(row), row == con.execute("select 1 as A, 'x' as b, 2.5 as \"C d\"").fetchone(), hash(row) == hash(row), dict(row), row != 5); r(lambda: row["zz"]); r(lambda: row[7]); r(lambda: row[1.5]); r(lambda: row[1 << 70]); r(sqlite3.Row, 5, ()); r(sqlite3.Row, cur, 5); print(isinstance(row, sqlite3.Row), sorted([5, 3]))
con.row_factory = lambda c, values: {d[0]: v for d, v in zip(c.description, values)}; print(con.execute("select 1 as p, 2 as q").fetchall()); con.row_factory = None; cur = con.cursor(); cur.row_factory = lambda c, v: v[0]; print(cur.execute("select 5").fetchone(), cur.row_factory is not None)
con.text_factory = bytes; print(con.execute("select 'é'").fetchone()); con.text_factory = bytearray; print(con.execute("select 'é'").fetchone()); con.text_factory = lambda b: b.decode("latin-1"); print(con.execute("select 'é'").fetchone()); con.text_factory = str; r(lambda: con.execute("select cast(x'ff41' as text)").fetchone())
# cursors
cur = con.cursor(); cur.arraysize = 2; print(cur.execute("select id from t").fetchmany(), cur.arraysize, cur.setinputsizes([1]), cur.setoutputsize(1), cur.setoutputsize(1, 2)); r(cur.fetchmany, "a"); r(cur.fetchmany, -1); r(cur.fetchmany, 1 << 40)
for v in (-1, 1 << 40, "a"):
    try: cur.arraysize = v
    except Exception as e: print(type(e).__name__, e)
cur.close(); r(cur.execute, "select 1"); r(cur.fetchone); r(sqlite3.Cursor, 5); r(con.cursor, 5); r(con.cursor, lambda c: 5)


class Counted(sqlite3.Cursor):
    def total(self): return sum(row[0] for row in self)


class Own(sqlite3.Connection):
    def cursor(self): return super().cursor(Counted)
    def __init__(self, *a, **k): super().__init__(*a, **k); self.extra = "kept"


own = sqlite3.connect(":memory:", factory=Own); print(type(own).__name__, own.extra, own.cursor().execute("values(1),(2),(4)").total(), type(own.execute("select 1")).__name__); own.close()
c = con.cursor(); c.execute("update t set score = 0 where id > 2"); print(c.rowcount); c.execute("delete from t where id = 5"); print(c.rowcount); print(c.execute("insert into t(name) values('back') returning id, name").fetchall(), c.rowcount, c.lastrowid); con.rollback()
# functions
con.create_function("add_all", -1, lambda *a: sum(a)); con.create_function("kind", 1, lambda v: type(v).__name__ + repr(v)); con.create_function("fixed", 0, lambda: 7, deterministic=True); print(con.execute("select add_all(), add_all(1, 2.5, 3), fixed(), kind(null), kind('é'), kind(x'00ff'), kind(1 << 40), kind(2.0)").fetchone())
for i, v in enumerate((None, 5, 2.5, "té", b"by", bytearray(b"ba"), True, 1 << 62)): con.create_function(f"give{i}", 0, lambda v=v: v); print(con.execute(f"select give{i}(), typeof(give{i}())").fetchone())
for i, v in enumerate((1 << 63, object(), [], "\ud800")): con.create_function(f"wrong{i}", 0, lambda v=v: v); r(lambda: con.execute(f"select wrong{i}()").fetchone())
def failing(): raise ZeroDivisionError("inside")
con.create_function("failing", 0, failing); r(con.execute, "select failing()"); r(lambda: con.execute("select failing()").fetchone()); sqlite3.enable_callback_tracebacks(True); hook, sys.unraisablehook = sys.unraisablehook, lambda u: print("unraisable", type(u.exc_value).__name__, u.exc_value, u.object is None); r(lambda: con.execute("select failing()").fetchone()); sys.unraisablehook = hook; sqlite3.enable_callback_tracebacks(False)
con.create_function("fixed", 0, None); r(con.execute, "select fixed()"); r(con.create_function, "f", "a", len); r(con.create_function, 5, 1, len)


class Mean:
    def __init__(self): self.total = self.count = 0
    def step(self, value): self.total += value; self.count += 1
    def finalize(self): return self.total / self.count if self.count else None


class Window(Mean):
    def inverse(self, value): self.total -= value; self.count -= 1
    def value(self): return self.finalize()


class Bad:
    def __init__(self): raise ValueError
class BadStep:
    def step(self, v): raise ValueError
    def finalize(self): return 1
class BadFinal:
    def step(self, v): pass
    def finalize(self): raise ValueError
class NoFinal:
    def step(self, v): pass


con.create_aggregate("mean", 1, Mean); print(con.execute("select mean(id), mean(null + 1) from (select 1 as id where 0)").fetchall() if 0 else con.execute("select mean(id) from t").fetchone(), con.execute("select mean(id) from t where 0").fetchone())
for c in (Bad, BadStep, BadFinal, NoFinal): con.create_aggregate("bad" + c.__name__, 1, c); r(lambda: con.execute(f"select bad{c.__name__}(id) from t").fetchone())
if sqlite3.sqlite_version_info >= (3, 25): con.create_window_function("wmean", 1, Window); print(con.execute("select wmean(id) over (order by id rows between 1 preceding and current row) from t").fetchall(), con.execute("select wmean(id) from t").fetchone()); con.create_window_function("wmean", 1, None); r(con.execute, "select wmean(id) over () from t")
con.create_collation("backwards", lambda a, b: (a < b) - (a > b)); print(con.execute("select column1 from (values('a'),('c'),('b')) order by column1 collate backwards").fetchall()); con.create_collation("backwards", None); r(con.execute, "select 'a' order by 1 collate backwards"); r(con.create_collation, "x", 5); r(con.create_collation, 5, len); con.create_collation("raises", lambda a, b: 1 / 0); r(lambda: len(con.execute("select column1 from (values('a'),('c'),('b')) order by column1 collate raises").fetchall()))
# hooks
def authorize(*a): calls.append(a); return sqlite3.SQLITE_DENY if a[1] == "u" else sqlite3.SQLITE_OK
calls = []; con.set_authorizer(authorize); print(con.execute("select name from t where id = 1").fetchone(), calls); r(con.execute, "select a from u"); con.set_authorizer(lambda *a: 1 / 0); r(con.execute, "select 1"); con.set_authorizer(lambda *a: "text"); r(con.execute, "select 1"); con.set_authorizer(None); print(con.execute("select max(a) from u").fetchone())
steps = []; con.set_progress_handler(lambda: steps.append(1), 100); long = "with recursive c(x) as (select 1 union all select x + 1 from c where x < 5000) select count(*) from c"; print(con.execute(long).fetchone(), len(steps) > 10); con.set_progress_handler(lambda: 1, 100); r(lambda: con.execute(long).fetchone()); con.set_progress_handler(None, 0); print(con.execute(long).fetchone())
seen = []; con.set_trace_callback(seen.append); con.execute("select ?, 'é'", (5,)).fetchall(); con.execute("insert into u values(50, 50)"); con.rollback(); con.set_trace_callback(None); con.execute("select 2"); print(seen); con.interrupt()
# dump, backup, serialize
print(list(con.iterdump())); print(list(con.iterdump(filter="u%"))); other = sqlite3.connect(":memory:"); log = []; con.backup(other, pages=1, progress=lambda status, left, total: log.append((status, left, total)), sleep=0); print(log[-1], len(log) >= 2, other.execute("select count(*) from t").fetchone()); r(con.backup, con); r(con.backup, 5); r(con.backup, other, name="nothing"); r(con.backup, other, progress=5); r(con.backup, other, sleep="a"); con.backup(other); con.backup(other, pages=-5)
if hasattr(con, "serialize"): data = con.serialize(); print(type(data), data[:15]); copy = sqlite3.connect(":memory:"); copy.deserialize(data); print(copy.execute("select count(*) from u").fetchone()); copy.deserialize(bytearray(data)); r(copy.serialize, name="nothing"); r(copy.deserialize, "text"); r(lambda: (copy.deserialize(b"x" * 100), copy.execute("select * from t"))); copy.close()
# limits and configuration
print(con.getlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER) > 100, con.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 50) > 1000, con.getlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH)); r(con.execute, "select '" + "x" * 60 + "'"); con.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 1000000); r(con.getlimit, 1111); r(con.setlimit, 1111, 1); print(con.getconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_FKEY)); con.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_FKEY); print(con.getconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_FKEY)); con.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_FKEY, False); print(con.getconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_FKEY)); r(con.getconfig, -1); r(con.setconfig, -1)
# blobs
con.execute("create table b(d)"); con.execute("insert into b values(zeroblob(10))"); con.commit(); blob = con.blobopen("b", "d", 1); print(len(blob), blob.read(3), blob.tell(), blob.write(b"abc"), blob.tell(), blob.seek(0), blob.read(), blob.read()); blob[0] = 65; blob[1:3] = b"BC"; blob[4:10:2] = b"xyz"; print(blob[0], blob[-1], blob[0:4], blob[::3], blob.seek(-2, 2), blob.tell(), blob.seek(1, os.SEEK_CUR), blob.tell(), blob[5:5])
def put(i, v): blob[i] = v
def drop(i): del blob[i]
for f, a in ((put, (99, 1)), (put, (0, 256)), (put, (0, -1)), (put, (0, "a")), (put, (0, b"a")), (put, (slice(0, 2), b"abc")), (put, ("a", 1)), (put, (slice(0, 2), 5)), (drop, (0,)), (drop, (slice(0, 1),)), (lambda i: blob[i], (99,)), (lambda i: blob[i], ("a",)), (blob.seek, (99,)), (blob.seek, (0, 9)), (blob.seek, (-1,)), (blob.write, (b"x" * 11,)), (blob.write, (5,)), (blob.read, ("a",)), (sqlite3.Blob, ())): r(f, *a)
blob.close(); r(blob.read); r(len, blob)
with con.blobopen("b", "d", 1, readonly=True, name="main") as blob: r(blob.write, b"a"); print(blob.read(4))
r(blob.read); r(con.blobopen, "b", "d", 9); r(con.blobopen, "b", "none", 1); r(con.blobopen, "none", "d", 1); blob = con.blobopen("b", "d", 1); con.execute("delete from b"); r(blob.read); con.commit()
# types: adapters, converters, declared types
class Point:
    def __init__(self, x, y): self.x, self.y = x, y
    def __repr__(self): return f"Point({self.x}, {self.y})"
class Conforming(Point):
    def __conform__(self, protocol): return f"{self.x};{self.y}" if protocol is sqlite3.PrepareProtocol else None
sqlite3.register_adapter(Point, lambda p: f"{p.x},{p.y}"); sqlite3.register_converter("point", lambda b: Point(*map(int, b.split(b",")))); typed = sqlite3.connect(":memory:", detect_types=sqlite3.PARSE_DECLTYPES | sqlite3.PARSE_COLNAMES); typed.execute("create table p(a point, b timestamp, c date, d number(10))"); typed.execute("insert into p values(?, ?, ?, ?)", (Point(4, 5), datetime.datetime(2026, 1, 2, 3, 4, 5, 600), datetime.date(2026, 1, 2), 5)); print(typed.execute("select * from p").fetchone(), typed.execute('select a as "a [point]", a as "x [nothing]", 5 as "n [none]" from p').description, typed.execute("select ?", (Conforming(1, 2),)).fetchone()); typed.execute("insert into p(a) values(null)"); print(typed.execute("select a from p").fetchall()); r(sqlite3.adapt, 5.5); r(sqlite3.adapt, object()); r(sqlite3.adapt, object(), sqlite3.PrepareProtocol, "alt"); r(sqlite3.adapt, Point(1, 2)); r(sqlite3.register_converter, 5, len); typed.close()
print(sqlite3.complete_statement("select 1;"), sqlite3.complete_statement("select 1"), type(sqlite3.PrepareProtocol()).__name__); r(sqlite3.complete_statement, 5)
# reentrance, threads
c = con.cursor();


def nested():
    yield (1,); c.execute("select 1"); yield (2,)


r(c.executemany, "insert into u values(?, 5)", nested()); con.rollback(); box = []


def from_thread(f):
    try: f()
    except Exception as e: text = str(e); box.append((type(e).__name__, text[:text.index("The object")] if "The object" in text else text))


for f in (lambda: con.execute("select 1"), con.commit, con.close, lambda: c.fetchone()): t = threading.Thread(target=from_thread, args=(f,)); t.start(); t.join()
print(box); folder = tempfile.mkdtemp(); path = os.path.join(folder, "x.db"); shared = sqlite3.connect(path, check_same_thread=False, timeout=20); shared.execute("create table n(v)"); shared.create_function("twice", 1, lambda v: v * 2); lock = threading.Lock()


def insert(base):
    for i in range(50):
        with lock: shared.execute("insert into n values(twice(?))", (base + i,)); [bytes(100) for j in range(10)]
        if i % 20 == 0: gc.collect()


threads = [threading.Thread(target=insert, args=(n * 100,)) for n in range(4)]; [t.start() for t in threads]; [t.join() for t in threads]; shared.commit(); print(shared.execute("select count(*), sum(v) from n").fetchone())
# files, uris, locks
second = sqlite3.connect(path, timeout=0.01); print(second.execute("select count(*) from n").fetchone()); shared.execute("begin exclusive"); r(second.execute, "insert into n values(1)"); shared.rollback(); second.close(); ro = sqlite3.connect(f"file:{path}?mode=ro", uri=True); r(ro.execute, "insert into n values(1)"); print(ro.execute("select 1").fetchone()); ro.close(); r(sqlite3.connect, f"file:{path}.none?mode=ro", uri=True); shared.close(); first = sqlite3.connect(os.fsencode(path)); print(first.execute("select max(v) from n").fetchone()); first.close(); os.remove(path); open(path, "wb").write(b"not a database" * 100); damaged = sqlite3.connect(path); r(damaged.execute, "select * from t"); damaged.close(); os.remove(path); os.rmdir(folder)
print(hasattr(con, "nothing"), hasattr(con, "__dict__")); r(con, "select 1; select 2"); r(lambda: type(con("select 1")).__name__); print(repr(con).startswith("<sqlite3.Connection object at"), repr(cur).startswith("<sqlite3.Cursor object at"))
con.close(); r(con.execute, "select 1"); r(cur.execute, "select 1"); r(con.close); sys.stdout.flush()
