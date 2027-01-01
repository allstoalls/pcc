"""A tuple of constants is one object of the image, not a new one at each evaluation."""

from __future__ import annotations

from pathlib import Path
import re
import subprocess
import sys

PROGRAM = '''import gc
import threading
import weakref

def pair(): return (3, 4)
def deep(): return (1, -2, 2.5, -0.0, "a", b"b", None, True, False, 99999999999999999999, (5, (6, "c")), ())
def same(a): return a == (3, 4), (3, 4) == a, a != (3, 4), a in ((1, 2), (3, 4)), a < (3, 5)
def default(a=(1, 2), *, b=("x", None)): return a, b
def rest(*a, **k): return a, k
def star(): return rest(*(1, 2), **{"k": (7, 8)})
def grown():
    x = first = (1, 2)
    for i in (5, 6, 7): x += (i,)
    x *= 2
    return x, first
def items():
    a, (b, c) = (1, (2, 3))
    return a, b, c, (9, 8, 7)[1], (9, 8, 7)[1:], [(1, 2), (3, 4)], {(1, 2): (3, 4)}, {(1, 2), (3, 4)}
def gen():
    yield (1, 2)
    got = yield (3, 4)
    yield got, (3, 4)
class Pair:
    both = (1, 2)
    __slots__ = ("a", "b")
    def m(self, p=(5, 6)): return self.both, p, self.both + p
print(pair(), deep(), pair() is pair(), deep()[10] is deep()[10])
print([type(x).__name__ for x in deep()], hash(pair()) == hash((3,) + (4,)), str(deep()[3]))
for value in ((3, 4), (3, 4.0), [3, 4], (3,), (3, 4, 5), (4, 3), None, 3): 
    try: print(same(value))
    except TypeError as error: print(value, error)
print(default(), default((3,), b=(4,)), star(), grown(), items())
g = gen()
print(next(g), next(g), g.send((3, 4)), "%s-%s" % (1, "b"), "%s" % ((1, 2),), "alpha".startswith(("be", "al")))
gc.collect()  # CPython stops tracking such a tuple at the first collection that sees it
print(Pair().m(), Pair.__slots__, isinstance(1, (int, str)), gc.is_tracked(pair()))
def work():
    for _ in range(20000):
        a = (3, 4); b = [(1, "x"), a]; c = {"k": (a, (1, "x"))}
        assert same(a)[0] and b[0] == c["k"][1] and default() == ((1, 2), ("x", None))
threads = [threading.Thread(target=work) for _ in range(4)]
for t in threads: t.start()
for t in threads: t.join()
work()
for _ in range(3): gc.collect()
print(pair(), deep(), items(), all(x is y for x, y in zip(deep(), deep())))
try: weakref.ref(pair())
except TypeError as error: print(error)
'''


def test_the_shape_of_a_constant_tuple(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "shape.py"
    source.write_text("def pair():\n    return (3, 'x')\ndef other(a):\n    return (3, a), a == (3, 'x')\n")
    compile_python(str(source), str(tmp_path / "shape.ll"), backend="self", ir_scaffold_mode="on", emit_llvm_only=True)
    text = (tmp_path / "shape.ll").read_text()
    made = re.findall(r"^@(\.pytuple\.obj\.\d+) = internal global .*$", text, re.M)
    # One object for the two displays, registered once at the start.
    assert len(made) == 1
    pair, other = (re.search(r"^define[^\n]*@user_shape_" + name + r"\(.*?^\}", text, re.M | re.S)[0] for name in ("pair", "other"))
    assert "@" + made[0] in pair and not re.search(r"@py_tuple_|@py_static_", pair)
    assert "@" + made[0] in other and len(re.findall(r"@py_tuple_(?:new|from_owned_roots)\(", other)) == 2
    start = re.search(r"^define[^\n]*@_pcc_py_static_literals_shape\(.*?^\}", text, re.M | re.S)[0]
    assert start.count("@" + made[0]) == 1


def test_a_program_with_constant_tuples(tmp_path: Path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "constant_tuples.py"
    source.write_text(PROGRAM)
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / "constant_tuples"
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr[-2000:]
    assert result.stdout == expected.stdout
