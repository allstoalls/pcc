"""Library modules taken from CPython, compiled.

The modules are CPython 3.15's own files; what CPython writes in C, such as
``_csv`` or ``_lzma``, is a Python port. Each program prints the same under
CPython and compiled with pcc's self backend. ``_csv`` is also compared with
CPython's directly, over random dialects, lines and rows.
"""
from __future__ import annotations

import _csv as reference
import importlib.util
import random
import subprocess
import sys
from pathlib import Path

import pytest

_STDLIB = Path(__file__).resolve().parents[2] / "pcc" / "stdlib"
_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "native"
_UNCHANGED = (
    "__hello__", "__phello__/__init__", "__phello__/spam", "_aix_support", "_android_support",
    "_apple_support", "_ast_unparse", "_colorize", "_ios_support", "_markupbase", "_missing_stdlib_info",
    "_opcode_metadata", "_osx_support", "_py_abc", "_pydatetime", "_pydecimal", "_pyio",
    "_pylong", "_pyrepl/__init__", "_pyrepl/pager", "_sitebuiltins", "_strptime", "_threading_local",
    "_weakrefset", "abc", "antigravity", "argparse", "ast", "base64", "bdb", "bz2", "cProfile", "calendar",
    "cmd", "code", "codecs", "codeop", "colorsys", "compileall", "configparser", "difflib", "dis",
    "doctest", "filecmp", "fileinput", "fnmatch", "ftplib", "getopt", "getpass", "gettext", "glob",
    "graphlib", "gzip", "heapq", "hmac", "html/__init__", "html/entities", "html/parser", "http/__init__",
    "http/client", "http/cookiejar", "http/cookies", "http/server", "imaplib", "io", "json/__main__",
    "json/tool", "keyword", "locale", "logging/config", "lzma", "mailbox", "mimetypes", "netrc",
    "nturl2path", "numbers", "opcode", "optparse", "pdb", "pickletools", "pkgutil", "plistlib",
    "poplib", "pprint", "profile", "profiling/__init__", "profiling/tracing/__init__",
    "profiling/tracing/__main__", "profiling/tracing/_utils", "pstats", "pty", "py_compile", "pyclbr",
    "pydoc", "pydoc_data/__init__", "pydoc_data/module_docs", "pydoc_data/topics", "quopri", "reprlib",
    "rlcompleter", "sched", "secrets",
    "selectors", "shelve", "shlex", "shutil", "signal", "site", "smtplib", "socket", "socketserver", "ssl",
    "statistics", "string/__init__", "string/templatelib", "stringprep", "subprocess", "symtable",
    "tabnanny", "tempfile", "textwrap", "this", "timeit", "tokenize", "trace", "tracemalloc",
    "tty", "types", "urllib/error", "urllib/parse", "urllib/request", "urllib/response",
    "urllib/robotparser", "uuid", "warnings", "wave", "weakref", "webbrowser", "wsgiref/__init__",
    "wsgiref/handlers", "wsgiref/headers", "wsgiref/simple_server", "wsgiref/types", "wsgiref/util",
    "wsgiref/validate", "xmlrpc/__init__", "xmlrpc/client", "xmlrpc/server", "zipapp", "zipimport",
) + tuple(sorted(
    path.relative_to(_STDLIB).with_suffix("").as_posix()
    for folder in ("multiprocessing", "xml")
    for path in (_STDLIB / folder).rglob("*.py") if path.name != "saxutils.py"))

_PROGRAMS = {
    "random": r'''
import random
random.seed(5)
print(random.random(), random.getrandbits(200), random.randint(1, 100), random.choice("abcdef"), random.sample(range(100), 5), random.gauss(0, 1))
random.seed("text"); print(random.random()); random.seed(b"b"); print(random.random()); random.seed(-7); print(random.random()); random.seed(2 ** 100); print(random.random()); random.seed(1.5); print(random.random())
r = random.Random(3); s = r.getstate(); a = [r.random() for _ in range(700)]; r.setstate(s); print(a == [r.random() for _ in range(700)], sum(a))
x = list(range(10)); r.shuffle(x); print(x, r.choices([1, 2, 3], [5, 1, 1], k=6), r.uniform(1, 2), r.triangular(0, 1, 0.5), r.betavariate(1, 2), r.expovariate(2), r.gammavariate(2, 3), r.lognormvariate(0, 1), r.normalvariate(0, 1), r.vonmisesvariate(0, 1), r.paretovariate(3), r.weibullvariate(1, 2), r.binomialvariate(10, 0.3), r.randbytes(5))
try: r.getrandbits(-1)
except ValueError as e: print(e)
try: r.setstate((3, (1,), None))
except ValueError as e: print(e)
print(random.randrange(0, 10 ** 30), random.getrandbits(0))
print(random.SystemRandom().random() < 1)
r = random.Random(5)
for bits in (33, 64, 65, 96, 97): print(r.getrandbits(bits))
data = r.randbytes(5 << 20); print(len(data), data[:8], data[-8:], sum(data))
''',
    "marshal": r'''
import marshal, io
vals = [None, True, 5, -5, 2 ** 40, -2 ** 70, 1.5, float("inf"), 3 - 2j, "abc", "é" * 3, "x" * 300, b"ab", (1, 2), [1, [2]], {"a": 1, 2: (3,)}, {1, 2, 3}, frozenset("ab"), ..., slice(1, None, 2), (), "", tuple(range(300)), bytearray(b"q"), frozendict(a=1)]
for v in vals:
    d = marshal.dumps(v); print(marshal.loads(d) == v, len(d) if not isinstance(v, (set, frozenset)) else 0, marshal.loads(marshal.dumps(v, 1)) == v if not isinstance(v, (slice, frozendict)) else "-")
f = io.BytesIO(); marshal.dump([1, 2], f); marshal.dump("z", f); f.seek(0); print(marshal.load(f), marshal.load(f))
for b in (b"", b"i\1", b"q", b"r\0\0\0\0", b"0", b"[\xff\xff\xff\xff"):
    try: print(marshal.loads(b))
    except (EOFError, ValueError, TypeError) as e: print(type(e).__name__, e)
try: marshal.dumps(object())
except ValueError as e: print(e)
print(marshal.loads(b'\xdb\x02\x00\x00\x00\xda\x01ar\x01\x00\x00\x00'), marshal.version)
''',
    "ipaddress": r'''
import ipaddress as ip
for text in ("127.0.0.1", "10.1.2.3", "8.8.8.8", "::1", "2001:db8::ff00:42:8329", "::ffff:1.2.3.4"):
    a = ip.ip_address(text)
    print(a, repr(a), a.version, int(a), a.packed, a.exploded, a.reverse_pointer)
    print(a.is_private, a.is_private, a.is_global, a.is_loopback, a.is_link_local, a.is_multicast, a.is_reserved)
print(ip.ip_address("fe80::1%en0"), ip.ip_address("fe80::1%en0").scope_id)
n = ip.ip_network("192.168.0.0/22")
print(n, n.num_addresses, n.netmask, n.hostmask, n.broadcast_address, n.with_netmask, ip.ip_address("192.168.3.9") in n)
print(list(n.subnets(new_prefix=24)), n.supernet(), list(ip.ip_network("10.0.0.0/30").hosts()))
print(list(ip.collapse_addresses([ip.ip_network("10.0.0.0/25"), ip.ip_network("10.0.0.128/25")])))
print(list(ip.summarize_address_range(ip.ip_address("10.0.0.1"), ip.ip_address("10.0.0.6"))))
i = ip.ip_interface("10.0.0.5/8")
print(i, i.network, i.ip, hash(i) == hash(ip.ip_interface("10.0.0.5/8")))
print(sorted([ip.ip_address("10.0.0.2"), ip.ip_address("10.0.0.1")]), ip.ip_address("1.1.1.1") + 3)
for bad in ("256.1.1.1", "1.2.3", "10.0.0.1/8", ":::", "abc", "1.2.3.04"):
    for make in (ip.ip_address, ip.ip_network):
        try: print(make(bad))
        except ValueError as e: print(type(e).__name__, e)
try: ip.ip_address("1.1.1.1") < ip.ip_address("::1")
except TypeError as e: print(e)
''',
    "csv": r'''
import csv, io
print(list(csv.reader(['a,"b ""q""",c\r\n', '1,,"x\n', 'y"\r\n'])))
out = io.StringIO()
w = csv.writer(out)
print(w.writerow(["a", 1, 2.5, None, 'he said "hi"', "x,y", "two\nlines"]))
w.writerows([[1, 2], ["", ""], [""]])
print(repr(out.getvalue()))
out = io.StringIO()
d = csv.DictWriter(out, fieldnames=["name", "n"], dialect="unix")
d.writeheader(); d.writerow({"name": "é", "n": 3})
print(repr(out.getvalue()))
for row in csv.DictReader(io.StringIO(out.getvalue())): print(row)
print(list(csv.reader(["1,'a',", "2.5,'b',''"], quotechar="'", quoting=csv.QUOTE_NONNUMERIC)))
for kw in ({"delimiter": "ab"}, {"quoting": 9}, {"quotechar": None, "quoting": 1}, {"dialect": "nope"}, {"delimiter": "\n"}):
    try: csv.reader([], **kw)
    except (TypeError, ValueError, csv.Error) as e: print(type(e).__name__, e)
try: csv.writer(io.StringIO(), quoting=csv.QUOTE_NONE).writerow(["a,b"])
except csv.Error as e: print(e)
try: csv.reader([]).dialect.delimiter = "x"
except AttributeError: print("read only")
print(csv.Sniffer().sniff("a;b;c\n1;2;3\n").delimiter, csv.list_dialects(), csv.field_size_limit())
class Semi(csv.Dialect):
    delimiter = ";"; quotechar = "'"; lineterminator = "\n"; quoting = csv.QUOTE_ALL
csv.register_dialect("semi", Semi, strict=True)
print(csv.get_dialect("semi").strict, next(csv.reader(["'a';b"], "semi")))
print(type(csv.reader([])), csv.reader([]).line_num)
''',
    "queue": r'''
import queue, threading
q = queue.Queue(2)
q.put(1); q.put(2)
print(q.full(), q.qsize())
for call in (lambda: q.put_nowait(3), lambda: q.put(3, timeout=0.01)):
    try: call()
    except queue.Full as e: print("Full", type(e).__module__)
print(q.get(), q.get_nowait(), q.empty())
try: q.get(timeout=0.01)
except queue.Empty as e: print("Empty", type(e).__module__)
p = queue.PriorityQueue()
for item in (3, 1, 2): p.put(item)
print([p.get() for _ in range(3)])
l = queue.LifoQueue(); l.put(1); l.put(2); print(l.get())
s = queue.SimpleQueue(); s.put("x"); print(s.get(), s.empty())
work, done = queue.Queue(), []
def run():
    while True:
        item = work.get()
        if item is None:
            work.task_done()
            return
        done.append(item * item)
        work.task_done()
t = threading.Thread(target=run)
t.start()
for n in range(5): work.put(n)
work.put(None)
work.join(); t.join()
print(done)
q = queue.Queue(); q.put(1); q.shutdown()
print(q.get())
try: q.get()
except queue.ShutDown: print("shut down")
''',
    "logging": r'''
import io, logging, logging.handlers, os, queue, sys, tempfile
stream = io.StringIO()
logger = logging.getLogger("app.net")
logger.setLevel(logging.INFO)
handler = logging.StreamHandler(stream)
handler.setFormatter(logging.Formatter("%(levelname)s:%(name)s:%(funcName)s:%(filename)s:%(lineno)d:%(message)s"))
logger.addHandler(handler)
logger.propagate = False
def work():
    logger.info("hello %s %d", "x", 3)
    logger.debug("hidden")
    logger.warning("%(k)s", {"k": "mapped"})
    logger.log(35, "custom", extra={"who": "me"})
work()
try: 1 / 0
except ZeroDivisionError: logger.exception("failed")
text = stream.getvalue()
print(text.splitlines()[:4], "ZeroDivisionError: division by zero" in text, "Traceback" in text)
print(logger, logger.parent, logger.getEffectiveLevel(), logger.isEnabledFor(10), logging.getLevelName(35), logging.getLevelNamesMapping()["WARN"])
child = logger.getChild("tcp")
class Only(logging.Filter):
    def filter(self, record): return record.args == (1,)
stream.truncate(0); stream.seek(0)
handler.addFilter(Only())
handler.setFormatter(logging.Formatter("{message}|{who}", style="{", defaults={"who": "nobody"}))
child.error("a %d", 1); child.error("b %d", 2)
print(stream.getvalue(), end="")
adapter = logging.LoggerAdapter(logger, {"who": "adapter"})
adapter.error("c %d", 1)
print(stream.getvalue(), end="")
with tempfile.TemporaryDirectory() as folder:
    path = os.path.join(folder, "log.txt")
    rotating = logging.handlers.RotatingFileHandler(path, maxBytes=40, backupCount=2)
    rolled = logging.getLogger("rolled"); rolled.propagate = False; rolled.addHandler(rotating)
    for n in range(8): rolled.error("line number %d", n)
    rotating.close()
    print(sorted(os.listdir(folder)), open(path).read())
records = queue.Queue()
sender = logging.getLogger("queued"); sender.propagate = False
sender.addHandler(logging.handlers.QueueHandler(records))
sender.error("over %s", "there")
print(records.get().getMessage())
memory = logging.handlers.MemoryHandler(10, target=logging.StreamHandler(sys.stdout))
sender.addHandler(memory); sender.warning("kept"); memory.flush()
logging.basicConfig(stream=sys.stdout, level=logging.DEBUG, format="%(levelname)-8s %(message)s")
logging.debug("root"); logging.critical("bad"); logging.disable(logging.ERROR); logging.error("no")
logging.disable(logging.NOTSET)
record = logging.makeLogRecord({"msg": "made %s", "args": ("up",), "levelno": 20})
print(record.getMessage(), record.levelno, logging.Formatter(datefmt="%Y").formatTime(record)[:2])
''',
}


for _name in ("small_library_modules", "hash_modules", "binascii_module", "builtin_subclass_operations", "builtin_subclass_methods", "builtin_subclass_operators", "builtin_subclass_construction", "builtin_subclass_initializers", "exception_subclass_initializers", "unicode_error_subclasses", "borrowed_method_calls", "borrowed_special_methods", "rebound_number_names", "borrowed_method_fields", "builtin_subclass_given_itself", "user_object_operations", "class_method_arguments", "keyword_method_calls", "stored_methods", "star_calls", "star_call_forms", "empty_dicts", "container_births_and_deaths", "super_stops_at_builtin_types", "super_calls_with_several_stars", "deep_nesting", "text_codecs", "codecs_module", "cjk_codecs",
              "unicode_database", "weakref_references", "weakref_containers", "io_files", "io_streams",
              "io_file_codecs", "io_file_errors", "zlib_module", "gzip_module", "bz2_module", "lzma_module",
              "zstd_module", "buffer_exporters", "shutil_module", "tarfile_module", "zipfile_module",
              "zipapp_module", "collections_module", "collections_abc_types", "contextlib_module", "copy_module", "enum_module",
              "enum_conversions", "joined_classes", "functools_module", "operator_module", "time_module",
              "builtin_docs", "complex_math", "errno_names", "float_classification", "float_signed_zeros",
              "gc_module", "opcode_module", "string_module", "struct_complex_formats", "sys_tools", "template_strings",
              "tracemalloc_module", "types_module",
              "definition_objects", "annotationlib_module", "typing_hints_module", "inspect_module",
              "descriptor_subclasses", "failed_name_members", "replaced_constructors",
              "deleted_globals", "getattr_after_descriptor_error", "called_attributes",
              "library_itertools", "warnings_module", "range_iterator_kinds", "bytes_io_views",
              "module_sys_attribute", "threading_replaced_class", "threading_native_members",
              "threading_deprecated_names", "file_state_checks", "replaced_import_function",
              "asyncgen_hooks", "running_frames", "pyexpat_module", "module_type_calls",
              "builtin_functions", "builtin_type_dir"):
    _PROGRAMS[_name] = (_FIXTURES / f"{_name}.py").read_text(encoding="utf-8")
if sys.platform != "win32":
    for _name in ("faulthandler_module", "file_control", "mmap_module", "multiprocessing_c_modules", "multiprocessing_module", "signal_module", "system_log", "terminal_control", "posix_subprocess", "logging_config_listener", "threading_fork", "fork_beside_threads", "fork_with_processes", "blocked_files"):
        _PROGRAMS[_name] = (_FIXTURES / f"{_name}.py").read_text(encoding="utf-8")
if sys.platform == "darwin":
    # A Linux program is static: it has no shared C library for ctypes, and it
    # does not open a library that needs other libraries.
    for _name in ("ctypes_module", "curses_module", "native_dbm", "readline_module", "sqlite3_module"):
        _PROGRAMS[_name] = (_FIXTURES / f"{_name}.py").read_text(encoding="utf-8")
# One program for each module that is CPython's own file.
for _path in sorted(_FIXTURES.glob("library_*.py")):
    _PROGRAMS[_path.stem] = _path.read_text(encoding="utf-8")


@pytest.mark.parametrize("name", ("gen_codec_tables", "gen_cjk_codec_tables", "gen_unicode_property_data",
                                  "gen_builtin_docs", "gen_opcode_tables"))
def test_generated_tables_are_current(name):
    checked = subprocess.run([sys.executable, str(_STDLIB.parents[1] / "scripts" / (name + ".py")), "--check"],
                             capture_output=True, text=True, timeout=300)
    assert checked.returncode == 0, checked.stdout + checked.stderr


@pytest.mark.integration
@pytest.mark.parametrize("name", sorted(_PROGRAMS))
def test_library_program_matches_cpython(name, tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / (name + "_program.py")
    program = _PROGRAMS[name]
    if name == "library_pydecimal" and importlib.util.find_spec("_decimal") is None:
        program = program.replace("for module in (p, d):", "for module in (p,):")  # d is p in this CPython
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, str(source)], capture_output=True, text=True, timeout=60, cwd=tmp_path)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / (name + "_program")
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60, cwd=tmp_path)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, expected.stdout, expected.stderr)


def _port():
    spec = importlib.util.spec_from_file_location("pcc_csv_port", _STDLIB / "_csv.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _error(error):
    return type(error).__name__, str(error)


def _read(module, lines, options):
    try:
        rows = module.reader(lines, **options)
    except Exception as error:
        return _error(error)
    out = []
    while len(out) < 10:
        try:
            out.append((next(rows), rows.line_num))
        except StopIteration:
            break
        except Exception as error:
            out.append((_error(error), rows.line_num))
    return out


def _write(module, rows, options):
    written = []

    class Sink:
        def write(self, text):
            written.append(text)
            return len(text)

    try:
        writer = module.writer(Sink(), **options)
    except Exception as error:
        return _error(error)
    results = []
    for row in rows:
        try:
            results.append(writer.writerow(row))
        except Exception as error:
            results.append(_error(error))
    return results, written


def test_csv_port_matches_the_c_module():
    port = _port()
    pick = random.Random(20261223)
    alphabet = ",; \"'\\a1.\n\r\t\xe9|"

    def text(limit):
        return "".join(pick.choice(alphabet) for _ in range(pick.randrange(limit)))

    choices = {
        "delimiter": (",", ";", " ", "a", "\t", '"'),
        "quotechar": ('"', "'", None, " ", "1"),
        "escapechar": ("\\", None, "a", " ", "'"),
        "doublequote": (True, False),
        "quoting": (0, 1, 2, 3, 4, 5),
        "skipinitialspace": (True, False),
        "strict": (True, False),
        "lineterminator": ("\n", "", "!", "ab", "1\n"),
    }
    values = ("", None, 1, 2.5, True, 1j, b"x", [])
    saved = reference.field_size_limit()
    try:
        for _ in range(4000):
            options = {name: pick.choice(values_) for name, values_ in choices.items() if pick.random() < 0.45}
            limit = pick.choice((saved, saved, 3, 0))
            reference.field_size_limit(limit)
            port.field_size_limit(limit)
            lines = [text(9) + pick.choice(("", "\n", "\r\n")) for _ in range(pick.randrange(4))]
            assert repr(_read(port, lines, options)) == repr(_read(reference, lines, options)), (options, lines)
            rows = [[pick.choice(values + (text(5), text(5))) for _ in range(pick.randrange(4))]
                    for _ in range(pick.randrange(4))] + pick.choice(([], [3], [None]))
            assert repr(_write(port, rows, options)) == repr(_write(reference, rows, options)), (options, rows)
    finally:
        reference.field_size_limit(saved)


def test_csv_port_reader_refuses_reentry():
    port = _port()

    class Lines:
        rows = None
        count = 0

        def __iter__(self):
            return self

        def __next__(self):
            self.count += 1
            if self.count == 1:
                next(self.rows)
            return "a,b"

    lines = Lines()
    lines.rows = port.reader(lines)
    with pytest.raises(port.Error, match="iterator has already advanced the reader"):
        next(lines.rows)
    for kind in (port.Reader, port.Writer):
        with pytest.raises(TypeError, match="cannot create '_csv"):
            kind()


@pytest.mark.parametrize("name", ("ipaddress.py", "queue.py", "csv.py", "logging/__init__.py", "logging/handlers.py"))
def test_copied_modules_are_cpythons(name):
    """The README's digest is the copied file's, so an edit here is seen."""
    import hashlib

    readme = (_STDLIB / (name.split("/")[0].removesuffix(".py") + ".README.md")).read_text(encoding="utf-8")
    assert hashlib.sha256((_STDLIB / name).read_bytes()).hexdigest() in readme


@pytest.mark.parametrize("name", _UNCHANGED)
def test_unchanged_modules_are_cpythons(name):
    import hashlib

    readme = (_STDLIB / "unchanged_modules.README.md").read_text(encoding="utf-8")
    digest = hashlib.sha256((_STDLIB / f"{name}.py").read_bytes()).hexdigest()
    assert f"| `Lib/{name}.py` |" in readme and digest in readme
