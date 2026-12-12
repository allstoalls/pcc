"""range is a builtin type, as in CPython 3.15.

range(...) returns a range object, an instance of the class the name range
evaluates to: its start, stop and step are the Python ints the call was
given (through __index__), read-only, and every int operation on it (len,
in, count, index, [], slicing, ==, hash, bool, repr, iter, reversed) works
for bounds of any size, as CPython's rangeobject does. The arguments are
checked as range_new checks them, when the call runs. pcc once returned a
list: type(range(3)) printed list, range(3)[1:] was a list, range(3)
compared equal to [0, 1, 2], and range(stop=3) was rejected at compile
time.

The loop program pins the native counting loops that `for x in range(...)`
and comprehensions keep: a zero step raises ValueError (it ran no
iterations), and a call the native loop cannot count (keywords, an unpacked
argument, no argument) makes the range object, which raises range()'s
TypeError when the loop starts.

The native counter is 64-bit. A bound beyond it raises OverflowError instead
of counting values it cannot hold (CPython counts them). pcc used to clamp
a bound it had not typed as int, so range(n, n + 2) ran no iterations. The
range object itself has no such limit, as the last program line shows.
"""

import os
import subprocess

from pcc.frontends.python.pipeline import compile_python


_OBJECT_PROGRAM = '''def check(label, fn):
    try:
        print(label, fn())
    except Exception as error:
        print(label, "EXC", type(error).__name__, error)


r = range(3)
check("type", lambda: (type(r).__name__, type(r) is range, isinstance(r, range), range.__name__))
check("repr", lambda: (repr(r), repr(range(1, 10, 2)), str(range(-5, -1)), repr(range(0, -10, -3))))
check("attrs", lambda: (r.start, r.stop, r.step, range(1, 9, 2).step))
check("len", lambda: (len(r), len(range(10, 0, -3)), len(range(5, 1)), len(range(0, 10, 3))))
check("list", lambda: (list(range(5)), list(range(10, 0, -3)), tuple(range(2, 4))))
check("index", lambda: (r[0], r[-1], range(10, 0, -3)[2]))
check("index-err", lambda: r[3])
check("index-type", lambda: r["a"])
check("slice", lambda: (range(10)[2:8:2], range(10)[::-1], range(0, 20, 3)[1:4], range(10)[5:2]))
check("contains", lambda: (2 in r, 3 in r, -1 in r, 4 in range(0, 10, 2), 5 in range(0, 10, 2), 2.0 in r, "a" in r, True in r))
check("count", lambda: (r.count(1), r.count(7), r.count(1.0)))
check("index-m", lambda: (range(0, 20, 5).index(15), r.index(2)))
check("index-miss", lambda: r.index(9))
check("index-miss2", lambda: r.index("x"))
check("eq", lambda: (range(0) == range(2, 2), range(0, 3) == range(3), range(0, 1, 5) == range(0, 1, 7), range(3) == [0, 1, 2], range(3) != range(4)))
check("hash", lambda: (hash(range(3)) == hash(range(0, 3, 1)), hash(range(0)) == hash(range(5, 5)), hash(range(3))))
check("bool", lambda: (bool(range(0)), bool(range(1)), "yes" if range(2) else "no"))
check("iter", lambda: (type(iter(r)).__name__, next(iter(r)), list(iter(range(4)))))
check("reversed", lambda: (type(reversed(r)).__name__, list(reversed(range(1, 10, 3))), list(reversed(range(0)))))
check("sum", lambda: (sum(range(101)), min(range(3, 9)), max(range(3, 9)), sorted(range(3), reverse=True)))
check("args0", lambda: range())
check("args4", lambda: range(1, 2, 3, 4))
check("kw", lambda: range(stop=3))
check("float", lambda: range(1.5))
check("zero-step", lambda: range(1, 2, 0))
check("index-proto", lambda: list(range(True, 4)))
check("setattr", lambda: setattr(r, "start", 1))
check("setattr2", lambda: setattr(r, "foo", 1))
check("vars", lambda: vars(r))
check("dict", lambda: r.__dict__)
check("module", lambda: (range.__module__, range.__qualname__))
check("order", lambda: range(1) < range(2))
check("call-value", lambda: (lambda f: list(f(2, 5)))(range))
check("enum-zip", lambda: (list(enumerate(range(2))), list(zip(range(3), "ab"))))
check("dict-from", lambda: dict.fromkeys(range(3)))
check("star", lambda: [*range(3), *range(2)])
saved = range


def gen():
    for i in range(3):
        yield i * 10


check("gen", lambda: list(gen()))
check("saved", lambda: list(saved(2)))
check("ri-repr", lambda: repr(iter(range(3))).split(" at ")[0])
check("ri-create", lambda: type(iter(range(3)))())
m = range(5)
check("in-loop", lambda: [i * 2 for i in m])
check("neg-index", lambda: range(10)[-11])
check("big-step", lambda: list(range(0, 100, 33)))
'''

_OBJECT_EXPECTED = """type ('range', True, True, 'range')
repr ('range(0, 3)', 'range(1, 10, 2)', 'range(-5, -1)', 'range(0, -10, -3)')
attrs (0, 3, 1, 2)
len (3, 4, 0, 4)
list ([0, 1, 2, 3, 4], [10, 7, 4, 1], (2, 3))
index (0, 2, 4)
index-err EXC IndexError range object index out of range
index-type EXC TypeError range indices must be integers or slices, not str
slice (range(2, 8, 2), range(9, -1, -1), range(3, 12, 3), range(5, 2))
contains (True, False, False, True, False, True, False, True)
count (1, 0, 1)
index-m (3, 2)
index-miss EXC ValueError range.index(x): x not in range
index-miss2 EXC ValueError sequence.index(x): x not in sequence
eq (True, True, True, False, True)
hash (True, True, -8338477496398685190)
bool (False, True, 'yes')
iter ('range_iterator', 0, [0, 1, 2, 3])
reversed ('range_iterator', [7, 4, 1], [])
sum (5050, 3, 8, [2, 1, 0])
args0 EXC TypeError range expected at least 1 argument, got 0
args4 EXC TypeError range expected at most 3 arguments, got 4
kw EXC TypeError range() takes no keyword arguments
float EXC TypeError 'float' object cannot be interpreted as an integer
zero-step EXC ValueError range() arg 3 must not be zero
index-proto [1, 2, 3]
setattr EXC AttributeError readonly attribute
setattr2 EXC AttributeError 'range' object has no attribute 'foo' and no __dict__ for setting new attributes
vars EXC TypeError vars() argument must have __dict__ attribute
dict EXC AttributeError 'range' object has no attribute '__dict__'
module ('builtins', 'range')
order EXC TypeError '<' not supported between instances of 'range' and 'range'
call-value [2, 3, 4]
enum-zip ([(0, 0), (1, 1)], [(0, 'a'), (1, 'b')])
dict-from {0: None, 1: None, 2: None}
star [0, 1, 2, 0, 1]
gen [0, 10, 20]
saved [0, 1]
ri-repr <range_iterator object
ri-create EXC TypeError cannot create 'range_iterator' instances
in-loop [0, 2, 4, 6, 8]
neg-index EXC IndexError range object index out of range
big-step [0, 33, 66, 99]
"""

_LOOP_PROGRAM = '''def check(label, fn):
    try:
        print(label, fn())
    except Exception as error:
        print(label, "EXC", type(error).__name__, error)


def loop_zero():
    out = []
    for i in range(1, 5, 0):
        out.append(i)
    return out


def loop_float():
    out = []
    for i in range(2.5):
        out.append(i)
    return out


def loop_index():
    class Two:
        def __index__(self):
            return 2
    out = []
    for i in range(Two()):
        out.append(i)
    return out


def loop_neg():
    out = []
    for i in range(5, 0, -2):
        out.append(i)
    return out


def gen_zero():
    for i in range(1, 5, 0):
        yield i


check("loop-zero", loop_zero)
check("loop-float", loop_float)
check("loop-index", loop_index)
check("loop-neg", loop_neg)
check("comp-zero", lambda: [i for i in range(1, 5, 0)])
check("comp-float", lambda: [i for i in range(2.5)])
check("comp-str", lambda: [i for i in range("3")])
check("gen-zero", lambda: list(gen_zero()))
check("len-big", lambda: len(range(2 ** 70)))
check("big-value", lambda: range(2 ** 70)[5])
check("big-repr", lambda: repr(range(2 ** 70, 2 ** 71, 2 ** 60)))


def loop_kw():
    out = []
    for i in range(stop=3):
        out.append(i)
    return out


def loop_star():
    bounds = (2, 8, 3)
    out = []
    for i in range(*bounds):
        out.append(i)
    return out


def loop_none():
    out = []
    for i in range():
        out.append(i)
    return out


check("loop-kw", loop_kw)
check("loop-star", loop_star)
check("loop-none", loop_none)
check("comp-kw", lambda: [i for i in range(stop=2)])
check("comp-star", lambda: [i for i in range(*(1, 4))])
B = 2 ** 70
check("big-list", lambda: list(range(B, B + 3)))
check("big-rev", lambda: list(reversed(range(B, B + 3))))
check("big-in", lambda: (B + 1 in range(B, B + 3), B + 5 in range(B, B + 3), 3 in range(0, B, 3)))
check("big-index", lambda: (range(0, B, 3).index(B - 1 - (B - 1) % 3), range(B).index(7)))
check("big-slice", lambda: (range(B)[B - 3:], range(B)[::B // 2], range(-B, B)[-2:]))
check("big-bool", lambda: (bool(range(B)), bool(range(B, B))))
check("big-eq", lambda: (range(B) == range(0, B), hash(range(B)) == hash(range(0, B, 1)), range(B, B + 1) == range(B, B + 1, 7)))
check("big-neg-index", lambda: range(B)[-1])
check("big-count", lambda: (range(B).count(B - 1), range(B).count(B)))
check("big-attrs", lambda: (range(B, 2 * B, B // 4).step, range(-B).stop))
check("slice-step0", lambda: range(5)[::0])
check("slice-bad", lambda: range(5)["a":])
check("slice-neg", lambda: (range(10)[-3:-1], range(10)[8:2:-2], range(10, 0, -1)[::-3], range(10)[-100:100]))
check("index-big-key", lambda: range(5)[B])
check("index-bool", lambda: (range(5)[True], range(3).index(True), range(3).count(False)))
check("index-float-key", lambda: range(5)[1.0])
check("contains-float", lambda: (1.0 in range(3), 1.5 in range(3)))
'''

_LOOP_EXPECTED = """loop-zero EXC ValueError range() arg 3 must not be zero
loop-float EXC TypeError 'float' object cannot be interpreted as an integer
loop-index [0, 1]
loop-neg [5, 3, 1]
comp-zero EXC ValueError range() arg 3 must not be zero
comp-float EXC TypeError 'float' object cannot be interpreted as an integer
comp-str EXC TypeError 'str' object cannot be interpreted as an integer
gen-zero EXC ValueError range() arg 3 must not be zero
len-big EXC OverflowError Python int too large to convert to C ssize_t
big-value 5
big-repr range(1180591620717411303424, 2361183241434822606848, 1152921504606846976)
loop-kw EXC TypeError range() takes no keyword arguments
loop-star [2, 5]
loop-none EXC TypeError range expected at least 1 argument, got 0
comp-kw EXC TypeError range() takes no keyword arguments
comp-star [1, 2, 3]
big-list [1180591620717411303424, 1180591620717411303425, 1180591620717411303426]
big-rev [1180591620717411303426, 1180591620717411303425, 1180591620717411303424]
big-in (True, False, True)
big-index (393530540239137101141, 7)
big-slice (range(1180591620717411303421, 1180591620717411303424), range(0, 1180591620717411303424, 590295810358705651712), range(1180591620717411303422, 1180591620717411303424))
big-bool (True, False)
big-eq (True, True, True)
big-neg-index 1180591620717411303423
big-count (1, 0)
big-attrs (295147905179352825856, -1180591620717411303424)
slice-step0 EXC ValueError slice step cannot be zero
slice-bad EXC TypeError slice indices must be integers or None or have an __index__ method
slice-neg (range(7, 9), range(8, 2, -2), range(1, 11, 3), range(0, 10))
index-big-key EXC IndexError range object index out of range
index-bool (1, 1, 1)
index-float-key EXC TypeError range indices must be integers or slices, not float
contains-float (True, False)
"""

_BIG_LOOP_PROGRAM = '''def check(label, fn):
    try:
        print(label, fn())
    except Exception as error:
        print(label, "EXC", type(error).__name__, error)


def loop_big():
    out = []
    for i in range(2 ** 70, 2 ** 70 + 3):
        out.append(i)
    return out


def loop_dyn_big():
    n = int("1" + "0" * 25)
    out = []
    for i in range(n, n + 2):
        out.append(i)
    return out


def loop_untyped(n):
    out = []
    for i in range(n, n + 2):
        out.append(i)
    return out


def comp_untyped(n):
    return [i for i in range(n, n + 2)]


check("loop-big", loop_big)
check("comp-big", lambda: [i - 2 ** 70 for i in range(2 ** 70, 2 ** 70 + 2)])
check("loop-dyn-big", loop_dyn_big)
check("loop-untyped", lambda: loop_untyped(2 ** 70))
check("comp-untyped", lambda: comp_untyped(2 ** 70))
check("object-big", lambda: list(iter(range(2 ** 70, 2 ** 70 + 2))))
'''

_BIG_LOOP_EXPECTED = """loop-big EXC OverflowError Python int too large to convert to C int64
comp-big EXC OverflowError Python int too large to convert to C int64
loop-dyn-big EXC OverflowError Python int too large to convert to C int64
loop-untyped EXC OverflowError Python int too large to convert to C int64
comp-untyped EXC OverflowError Python int too large to convert to C int64
object-big [1180591620717411303424, 1180591620717411303425]
"""


def _run(tmp_path, name, program):
    path = tmp_path / (name + ".py")
    path.write_text(program, encoding="utf-8")
    executable = tmp_path / (name + ".out")
    compile_python(str(path), str(executable), backend="self",
                   ir_scaffold_mode="on")
    run = subprocess.run(
        [str(executable)], capture_output=True, text=True, timeout=60,
        env=dict(os.environ, PATH="/nonexistent"),
    )
    assert (run.returncode, run.stderr) == (0, "")
    return run.stdout


def test_range_object_matches_cpython(tmp_path):
    assert _run(tmp_path, "range_object", _OBJECT_PROGRAM) == _OBJECT_EXPECTED


def test_range_loops_match_cpython(tmp_path):
    assert _run(tmp_path, "range_loops", _LOOP_PROGRAM) == _LOOP_EXPECTED


def test_native_range_loop_refuses_bounds_beyond_its_counter(tmp_path):
    assert _run(tmp_path, "range_big_loops", _BIG_LOOP_PROGRAM) == _BIG_LOOP_EXPECTED
