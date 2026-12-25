"""py_compile, compileall and marshal write the code of source files, and
imports read it. The name and the contents of a cache file are the
implementation's own; what is done with it is not."""
import compileall
import contextlib
import importlib.util
import io
import marshal
import os
import py_compile
import re
import struct
import sys
import tempfile
import types

TAG = sys.implementation.cache_tag
sys.dont_write_bytecode = False
os.chdir(tempfile.mkdtemp())
sys.path.insert(0, os.getcwd())


def write(name, text):
    if os.path.dirname(name):
        os.makedirs(os.path.dirname(name), exist_ok=True)
    with open(name, "w", encoding="utf-8") as file:
        file.write(text)


def shown(path):
    return None if path is None else path.replace(TAG, "TAG")


def files(folder="."):
    found = []
    for root, _, names in os.walk(folder):
        found += [shown(os.path.relpath(os.path.join(root, name))) for name in names]
    return sorted(found)


def head(path):
    with open(path, "rb") as file:
        data = file.read(16)
    return data[:4] == importlib.util.MAGIC_NUMBER, data[2:4], struct.unpack("<I", data[4:8])[0]


def attempt(call, *args, **kwargs):
    try:
        result = call(*args, **kwargs)
    except Exception as error:
        text = str(error).replace(os.getcwd(), "CWD").replace(TAG, "TAG")
        print(type(error).__name__, text)
        return error
    print(shown(result) if isinstance(result, str) else result)
    return result


SOURCE = '''\
"""The module."""
import sys
LIMITS = (1, 2.5, -0.0, 1e300, 3j, b"\\xff", "\u00e9\u4e2d", None, ..., True, 10 ** 30, -(2 ** 70), "\\ud800")

def fib(n: int = 3, *rest, key="k", **more) -> "int":
    """Numbers."""
    return n if n < 2 else fib(n - 1) + fib(n - 2)

class Shape:
    size: float = 1.5
    def area(self, by=2):
        def times(x):
            nonlocal by
            by += x
            return self.size * by
        return times
    @property
    def kind(self):
        return __class__.__name__ if self.size in {1.5, 2.5} else [y for x in ((1,), (2,)) for y in x]

def numbers(limit):
    try:
        for i in range(limit):
            got = yield i
            if got: print("got", got)
    finally:
        print("closed")

def fails(value):
    match value:
        case [first, *_]: return first
        case {"a": 1, **rest}: return rest
    raise LookupError(f"{value!r:>5}")

asserted = 0
try: assert False
except AssertionError: asserted = 1
'''


def use(module):
    print(module.__name__, module.__doc__, module.LIMITS, module.fib(10), module.fib.__defaults__, module.asserted)
    print(module.fib.__annotations__, module.fib.__doc__, module.Shape().area()(3), module.Shape().kind)
    steps = module.numbers(3)
    print(next(steps), steps.send("sent"), steps.close(), module.fails([5]), module.fails({"a": 1, "b": 2}))
    try:
        module.fails(7)
    except LookupError as error:
        trace = error.__traceback__.tb_next
        print(error, trace.tb_lineno, os.path.basename(trace.tb_frame.f_code.co_filename))


write("made.py", SOURCE)
print("== py_compile")
path = attempt(py_compile.compile, "made.py")
print(head(path), files())
attempt(py_compile.compile, "made.py", cfile="flat.pyc", dfile="shown/made.py", optimize=1)
print(head("flat.pyc"))
for mode in py_compile.PycInvalidationMode:
    attempt(py_compile.compile, "made.py", cfile="hashed.pyc", invalidation_mode=mode)
    print(mode, head("hashed.pyc"))
for level in (0, 1, 2):
    attempt(py_compile.compile, "made.py", optimize=level)
attempt(py_compile.compile, "absent.py")
write("bad.py", "x = (1,\ny = 2\n")
error = attempt(py_compile.compile, "bad.py", doraise=True)
print(error.exc_type_name, error.file, repr(error.exc_value.text), len(error.args))
attempt(py_compile.compile, "bad.py", doraise=False, quiet=2)
os.symlink("made.py", "link.pyc")
attempt(py_compile.compile, "made.py", cfile="link.pyc")
print(files())

print("== import from the cache")
import made

use(made)
print(shown(os.path.relpath(made.__cached__)) if hasattr(made, "__cached__") else None)
print(shown(os.path.relpath(made.__spec__.cached)))
times = os.stat("made.py")
write("made.py", SOURCE.replace("The module.", "New module."))
os.utime("made.py", ns=(times.st_atime_ns, times.st_mtime_ns))
sys.modules.pop("made", None)
import made

print("same time and size:", made.__doc__)
os.utime("made.py", (1, 1))
sys.modules.pop("made", None)
importlib.invalidate_caches()
import made

print("another time:", made.__doc__)
cached = made.__spec__.cached
with open(cached, "rb") as file:
    good = file.read()
for label, data in (("empty", b""), ("short", good[:10]), ("magic", b"\0\0\r\n" + good[4:]), ("flags", good[:4] + b"\x04" + good[5:])):
    with open(cached, "wb") as file:
        file.write(data)
    sys.modules.pop("made", None)
    importlib.invalidate_caches()
    import made

    with open(cached, "rb") as file:
        print(label, made.__doc__, file.read(16) == good[:16])
for label, data in (("no code", good[:16]), ("cut", good[:200]), ("not code", good[:16] + marshal.dumps([1]))):
    with open(cached, "wb") as file:
        file.write(data)
    sys.modules.pop("made", None)
    try:
        import made
    except Exception as error:
        # Which of three messages a cut code object gives depends on the byte
        # where it ends, and the two formats differ there.
        text = "" if label == "cut" else shown(str(error)).replace(os.getcwd(), "CWD")
        print(label, type(error).__name__, text)
sys.dont_write_bytecode = True
os.remove(cached)
sys.modules.pop("made", None)
import made

print("not written:", os.path.exists(cached))
sys.dont_write_bytecode = False

print("== without the source")
os.makedirs("bare")
py_compile.compile("made.py", cfile="bare/alone.pyc")
sys.path.insert(0, os.path.abspath("bare"))
import alone

use(alone)
print(os.path.basename(alone.__file__), type(alone.__loader__).__name__, alone.__loader__.get_source("alone"))

print("== marshal")
code = compile(SOURCE, "text.py", "exec")
data = marshal.dumps(code)
again = marshal.loads(data)
print(again == code, isinstance(again, types.CodeType), again.co_filename, again.co_name, again.co_names)
print([c.co_qualname for c in again.co_consts if isinstance(c, types.CodeType)])
names = {"__name__": "loaded"}
exec(again, names)
use(types.SimpleNamespace(**names))
print(eval(marshal.loads(marshal.dumps([compile("a * 2.5", "e", "eval"), 0.1]))[0], {"a": 3}))
for call in (lambda: marshal.dumps(code, allow_code=False), lambda: marshal.loads(data, allow_code=False),
             lambda: marshal.loads(data[:-20]), lambda: marshal.loads(b"c")):
    attempt(call)
moved = code.replace(co_filename="other.py")
print(marshal.loads(marshal.dumps(moved)).co_filename, moved == code)

print("== compileall")
write("tree/a.py", "A = 1\n")
write("tree/sub/b.py", "B = 2\n")
write("tree/sub/deep/c.py", "C = 3\n")
write("tree/sub/wrong.py", "def :\n")
write("tree/notes.txt", "no source")
print(compileall.compile_dir("tree", quiet=2), files("tree"))
print(compileall.compile_dir("tree", maxlevels=0), compileall.compile_dir("tree", maxlevels=1, force=True, quiet=1, rx=re.compile("wrong")))
print(compileall.compile_file("tree/sub/wrong.py"))
print(compileall.compile_file("tree/a.py", legacy=True), compileall.compile_file("tree/absent.py"), compileall.compile_file("tree/notes.txt"))
print(compileall.compile_dir("tree/sub/deep", ddir="shown", force=True, optimize=[0, 1, 2], hardlink_dupes=True, quiet=1))
print([os.stat(importlib.util.cache_from_source("tree/sub/deep/c.py", optimization=level)).st_nlink for level in ("", 1, 2)])
print(compileall.compile_dir("tree/none"), compileall.compile_dir("tree/none", quiet=2))
print(files("tree"))
with open(importlib.util.cache_from_source("tree/sub/deep/c.py"), "rb") as file:
    print(marshal.loads(file.read()[16:]).co_filename)
path = sys.path[:]
sys.path[:] = ["tree/sub/deep"]
print(compileall.compile_path(skip_curdir=True, maxlevels=0, quiet=1))
sys.path[:] = path
for arguments in (["-q", "tree/sub/deep"], ["-q", "-f", "-x", "wrong", "tree"], ["-qq", "tree/sub/wrong.py"], ["-o", "1", "-o", "2", "tree/a.py"]):
    sys.argv = ["compileall", *arguments]
    print(arguments, compileall.main())
sys.argv = ["py_compile", "made.py", "bad.py"]
with contextlib.redirect_stderr(io.StringIO()) as told:
    try:
        py_compile.main()
    except SystemExit as error:
        print("exit", error.code)
print(told.getvalue())
