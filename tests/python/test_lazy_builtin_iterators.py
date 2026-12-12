"""map, filter, zip, enumerate and reversed are lazy builtin types, as in
CPython 3.15.

Each name is the class itself: calling it checks its arguments as CPython's
constructor does and returns an iterator of that class, which computes one
item per next() and ends as CPython's does (a strict zip or map raises on
unequal lengths, a reversed list follows the list as it shrinks, a zip polls
again after it ends). The classes carry CPython's names, module, repr,
isinstance and vars() behaviour; reversed() finds __reversed__ and
__getitem__ in a class built by type(). pcc once left map and filter
unbound, built zip, enumerate and reversed results eagerly as lists, and had
no zip() with no arguments. The program must print CPython 3.15's output.

The second program pins the map and filter shapes the compiler once walked
by index: any(map(lambda ...)) and list(map(...)) / list(filter(...)) over a
generator, set, dict or iterator printed False or [] (the walk read a length
of 0), and any(map(lambda ...)) did not compile. A list source is still
walked by index, its length read on every step as the list iterator does.
"""

import os
import subprocess

import pytest

from pcc.frontends.python.pipeline import compile_python


_PROGRAM = '''def check(label, fn):
    try:
        print(label, fn())
    except Exception as error:
        print(label, "EXC", type(error).__name__, error)


check("map0", lambda: map())
check("map1", lambda: map(str))
check("map-kw", lambda: map(str, [1], x=1))
check("map-strict", lambda: list(map(lambda a, b: a + b, [1, 2], [3], strict=True)))
check("map-strict2", lambda: list(map(lambda a, b: a + b, [1], [3, 4], strict=True)))
check("map-noniter", lambda: map(str, 5))
check("filter1", lambda: filter(None))
check("filter-kw", lambda: filter(None, [], x=1))
check("filter-noniter", lambda: filter(None, 5))
check("zip-kw", lambda: zip([1], x=1))
check("zip-noniter", lambda: zip([1], 5))
check("zip-strict3", lambda: list(zip([1, 2], [3, 4], [5], strict=True)))
check("zip-strict-long", lambda: list(zip([1], [3, 4], strict=True)))
check("enum0", lambda: enumerate())
check("enum-kw", lambda: list(enumerate(iterable="ab", start=3)))
check("enum-badstart", lambda: enumerate("ab", "x"))
check("enum-big", lambda: list(enumerate("ab", 2**64)))
check("enum3", lambda: enumerate("a", 1, 2))
check("enum-kwbad", lambda: enumerate("a", foo=1))
check("rev0", lambda: reversed())
check("rev2", lambda: reversed([1], [2]))
check("rev-kw", lambda: reversed([1], x=1))
check("rev-int", lambda: reversed(5))
check("rev-set", lambda: reversed({1}))
check("rev-types", lambda: [type(reversed(v)).__name__ for v in ([1], (1,), "ab", b"ab", {1: 2}, bytearray(b"a"))])
check("rev-dict", lambda: list(reversed({1: 2, 3: 4})))
check("rev-str", lambda: list(reversed("abc")))


class R:
    def __reversed__(self):
        return iter([9, 8])


class S:
    def __len__(self):
        return 3

    def __getitem__(self, i):
        return i * 10


check("rev-dunder", lambda: list(reversed(R())))
check("rev-seq", lambda: list(reversed(S())))
check("repr", lambda: [repr(o).split(" at ")[0] for o in (map(str, []), filter(None, []), zip(), enumerate([]), reversed([]), reversed(()))])
check("module", lambda: [t.__module__ for t in (map, filter, zip, enumerate, reversed)])
check("qualname", lambda: [t.__qualname__ for t in (map, filter, zip, enumerate, reversed)])
check("setattr", lambda: setattr(map(str, []), "x", 1))
check("dunder-next", lambda: (map(str, [1]).__next__(), hasattr(zip(), "__iter__"), hasattr(zip(), "__next__")))
check("callable", lambda: [callable(t) for t in (map, filter, zip, enumerate, reversed)])
check("is-type", lambda: [isinstance(t, type) for t in (map, filter, zip, enumerate, reversed)])
l = [1, 2, 3]
r = reversed(l)
l.append(4)
check("rev-list-grow", lambda: list(r))
l2 = [1, 2, 3]
r2 = reversed(l2)
next(r2)
l2.clear()
check("rev-list-shrink", lambda: list(r2))
check("lazy", lambda: next(map(lambda x: 1 // x, [1, 0])))
check("filter-fn", lambda: list(filter(lambda x: x % 2, range(6))))
check("zip-exhausted-repoll", lambda: (lambda z: (list(z), list(z)))(zip([1], [2])))
check("join", lambda: "-".join(map(str, [1, 2])))
check("dict-zip", lambda: dict(zip("ab", [1, 2])))
check("sorted", lambda: sorted(zip([2, 1], "ba")))
check("unpack", lambda: (lambda a, b: (a, b))(*zip(*[(1, 2), (3, 4)])))


check("e-dup", lambda: enumerate("a", iterable="b"))
check("e-dup2", lambda: enumerate("a", 1, start=2))
check("e-start-only", lambda: enumerate(start=2))
check("e-4", lambda: enumerate("a", 1, 2, 3))
check("e-kw3", lambda: enumerate(iterable="a", start=1, foo=2))
check("e-bool", lambda: list(enumerate("ab", True)))
check("e-neg", lambda: list(enumerate("ab", -5)))
check("e-float", lambda: enumerate("ab", 1.5))
check("z-strict-only", lambda: list(zip(strict=True)))
check("z-two-kw", lambda: zip([1], strict=True, x=1))
check("m-strict-only", lambda: map(str, strict=True))
check("m-strict-noargs", lambda: map(strict=True))
check("rev-none-dunder", lambda: reversed(type("T", (), {"__reversed__": None})()))
check("rev-getitem-nolen", lambda: reversed(type("T", (), {"__getitem__": lambda s, i: i})()))
check("rev-cls", lambda: type(reversed([]))([]))
check("rev-cls2", lambda: type(reversed({}))({}))
check("len-map", lambda: len(map(str, [])))
check("vars", lambda: vars(map(str, [])))
check("dict-attr", lambda: map(str, []).__dict__)


check("t-map", lambda: type(map(str, [1])).__name__)
check("t-filter", lambda: type(filter(None, [1])).__name__)
check("t-zip", lambda: type(zip([1])).__name__)
check("t-enum", lambda: type(enumerate([1])).__name__)
check("t-rev", lambda: type(reversed([1])).__name__)
check("zip0", lambda: list(zip()))
check("isinst-map", lambda: isinstance(map(str, []), map))
check("names", lambda: (map.__name__, zip.__name__, enumerate.__name__, reversed.__name__, filter.__name__))
m = map(lambda x: x * 2, [1, 2, 3])
check("map-next", lambda: (next(m), list(m), list(m)))
z = zip([1, 2], "ab")
check("zip-next", lambda: (next(z), list(z)))
e = enumerate("xy", 5)
check("enum-next", lambda: (next(e), list(e)))
r = reversed([1, 2, 3])
check("rev-next", lambda: (next(r), list(r)))
f = filter(None, [0, 1, 2])
check("filter-next", lambda: (next(f), list(f)))
check("zip-strict-false", lambda: list(zip([1, 2], [3], strict=False)))
check("zip-strict", lambda: list(zip([1, 2], [3], strict=True)))
m2 = map(str, [1])
z2 = zip([1])
check("iter-self", lambda: (iter(m2) is m2, iter(z2) is z2))
fns = [map, filter, zip, enumerate, reversed, slice]
check("fn-list", lambda: [fn.__name__ for fn in fns])
check("map-direct", lambda: list(map(str, [1, 2])))

class A:
    def __getitem__(self, i):
        return i


T = type("T", (), {"__getitem__": lambda s, i: i})
U = type("U", (), {"__getitem__": lambda s, i: i * 10, "__len__": lambda s: 3})
check("rev-class-nolen", lambda: reversed(A()))
check("rev-type-nolen", lambda: reversed(T()))
check("rev-type-len", lambda: list(reversed(U())))
check("iter-type-getitem", lambda: list(zip(iter(U()), "abc")))
check("vars-slice", lambda: vars(slice(1)))
check("dict-slice", lambda: slice(1).__dict__)
check("slice-module", lambda: (slice.__module__, slice.__qualname__))
check("isinstance-tuple", lambda: isinstance(zip(), (map, zip)))
check("type-is", lambda: (type(map(str, [])) is map, type(enumerate([])) is enumerate))
'''

_EXPECTED = """map0 EXC TypeError map() must have at least two arguments.
map1 EXC TypeError map() must have at least two arguments.
map-kw EXC TypeError map() got an unexpected keyword argument 'x'
map-strict EXC ValueError map() argument 2 is shorter than argument 1
map-strict2 EXC ValueError map() argument 2 is longer than argument 1
map-noniter EXC TypeError 'int' object is not iterable
filter1 EXC TypeError filter expected 2 arguments, got 1
filter-kw EXC TypeError filter() takes no keyword arguments
filter-noniter EXC TypeError 'int' object is not iterable
zip-kw EXC TypeError zip() got an unexpected keyword argument 'x'
zip-noniter EXC TypeError 'int' object is not iterable
zip-strict3 EXC ValueError zip() argument 3 is shorter than arguments 1-2
zip-strict-long EXC ValueError zip() argument 2 is longer than argument 1
enum0 EXC TypeError enumerate() missing required argument 'iterable'
enum-kw [(3, 'a'), (4, 'b')]
enum-badstart EXC TypeError 'str' object cannot be interpreted as an integer
enum-big [(18446744073709551616, 'a'), (18446744073709551617, 'b')]
enum3 EXC TypeError enumerate() takes at most 2 arguments (3 given)
enum-kwbad EXC TypeError 'foo' is an invalid keyword argument for enumerate()
rev0 EXC TypeError reversed expected 1 argument, got 0
rev2 EXC TypeError reversed expected 1 argument, got 2
rev-kw EXC TypeError reversed() takes no keyword arguments
rev-int EXC TypeError 'int' object is not reversible
rev-set EXC TypeError 'set' object is not reversible
rev-types ['list_reverseiterator', 'reversed', 'reversed', 'reversed', 'dict_reversekeyiterator', 'reversed']
rev-dict [3, 1]
rev-str ['c', 'b', 'a']
rev-dunder [9, 8]
rev-seq [20, 10, 0]
repr ['<map object', '<filter object', '<zip object', '<enumerate object', '<list_reverseiterator object', '<reversed object']
module ['builtins', 'builtins', 'builtins', 'builtins', 'builtins']
qualname ['map', 'filter', 'zip', 'enumerate', 'reversed']
setattr EXC AttributeError 'map' object has no attribute 'x' and no __dict__ for setting new attributes
dunder-next ('1', True, True)
callable [True, True, True, True, True]
is-type [True, True, True, True, True]
rev-list-grow [3, 2, 1]
rev-list-shrink []
lazy 1
filter-fn [1, 3, 5]
zip-exhausted-repoll ([(1, 2)], [])
join 1-2
dict-zip {'a': 1, 'b': 2}
sorted [(1, 'a'), (2, 'b')]
unpack ((1, 3), (2, 4))
e-dup EXC TypeError 'iterable' is an invalid keyword argument for enumerate()
e-dup2 EXC TypeError enumerate() takes at most 2 arguments (3 given)
e-start-only EXC TypeError 'start' is an invalid keyword argument for enumerate()
e-4 EXC TypeError enumerate() takes at most 2 arguments (4 given)
e-kw3 EXC TypeError enumerate() missing required argument 'iterable'
e-bool [(1, 'a'), (2, 'b')]
e-neg [(-5, 'a'), (-4, 'b')]
e-float EXC TypeError 'float' object cannot be interpreted as an integer
z-strict-only []
z-two-kw EXC TypeError zip() takes at most 1 keyword argument (2 given)
m-strict-only EXC TypeError map() must have at least two arguments.
m-strict-noargs EXC TypeError map() must have at least two arguments.
rev-none-dunder EXC TypeError 'T' object is not reversible
rev-getitem-nolen EXC TypeError object of type 'T' has no len()
rev-cls EXC TypeError cannot create 'list_reverseiterator' instances
rev-cls2 EXC TypeError cannot create 'dict_reversekeyiterator' instances
len-map EXC TypeError object of type 'map' has no len()
vars EXC TypeError vars() argument must have __dict__ attribute
dict-attr EXC AttributeError 'map' object has no attribute '__dict__'
t-map map
t-filter filter
t-zip zip
t-enum enumerate
t-rev list_reverseiterator
zip0 []
isinst-map True
names ('map', 'zip', 'enumerate', 'reversed', 'filter')
map-next (2, [4, 6], [])
zip-next ((1, 'a'), [(2, 'b')])
enum-next ((5, 'x'), [(6, 'y')])
rev-next (3, [2, 1])
filter-next (1, [2])
zip-strict-false [(1, 3)]
zip-strict EXC ValueError zip() argument 2 is shorter than argument 1
iter-self (True, True)
fn-list ['map', 'filter', 'zip', 'enumerate', 'reversed', 'slice']
map-direct ['1', '2']
rev-class-nolen EXC TypeError object of type 'A' has no len()
rev-type-nolen EXC TypeError object of type 'T' has no len()
rev-type-len [20, 10, 0]
iter-type-getitem [(0, 'a'), (10, 'b'), (20, 'c')]
vars-slice EXC TypeError vars() argument must have __dict__ attribute
dict-slice EXC AttributeError 'slice' object has no attribute '__dict__'
slice-module ('builtins', 'slice')
isinstance-tuple True
type-is (True, True)
"""


@pytest.fixture(scope="module")
def lazy_program(tmp_path_factory):
    work = tmp_path_factory.mktemp("lazy_builtin_iterators")
    path = work / "lazy_builtin_iterators.py"
    path.write_text(_PROGRAM, encoding="utf-8")
    executable = work / "lazy_builtin_iterators.out"
    compile_python(str(path), str(executable), backend="self",
                   ir_scaffold_mode="on")
    return executable


def test_lazy_builtin_iterators_match_cpython(lazy_program):
    run = subprocess.run(
        [str(lazy_program)], capture_output=True, text=True, timeout=60,
        env=dict(os.environ, PATH="/nonexistent"),
    )
    assert (run.returncode, run.stderr) == (0, "")
    assert run.stdout == _EXPECTED


_MAP_FILTER_PROGRAM = '''def check(label, fn):
    try:
        print(label, fn())
    except Exception as error:
        print(label, "EXC", type(error).__name__, error)


def gen():
    yield 1
    yield 2
    yield 3


def double(x):
    return x * 2


def odd(x):
    return x % 2 == 1


def main():
    nums = [0, 1, 2]
    check("any-map-list", lambda: any(map(lambda x: x > 1, nums)))
    check("all-map-list", lambda: all(map(lambda x: x < 3, nums)))
    print("any-map-gen", any(map(lambda x: x > 2, gen())))
    print("all-map-set", all(map(lambda x: x > 5, {1, 2})))
    print("list-map-gen", list(map(double, gen())))
    print("list-map-lam-gen", list(map(lambda v: v + 1, gen())))
    print("list-filter-gen", list(filter(odd, gen())))
    print("list-filter-none-set", sorted(list(filter(None, {0, 1, 2}))))
    print("list-filter-lam-dict", list(filter(lambda k: k != "b", {"a": 1, "b": 2})))
    print("list-map-str-gen", list(map(str, gen())))
    print("list-map-chr-gen", list(map(chr, (65 + i for i in range(2)))))
    print("next-filter-gen", next(filter(odd, gen())))
    print("next-filter-default", next(filter(lambda v: v > 9, gen()), "none"))
    print("list-map-iter", list(map(double, iter([5, 6]))))
    grow = [1, 2]

    def append_and_double(x):
        if len(grow) < 4:
            grow.append(x + 10)
        return x * 2
    print("list-map-grow", list(map(append_and_double, grow)))
    shrink = [1, 2, 3, 4]

    def pop_and_keep(x):
        shrink.pop()
        return True
    print("list-filter-shrink", list(filter(pop_and_keep, shrink)))
    print("list-map-str-list", list(map(str, [1, 2])))


main()
GROW = [1, 2]
SHRINK = [1, 2, 3, 4]


def grow_and_double(x):
    if len(GROW) < 4:
        GROW.append(x + 10)
    return x * 2


def pop_and_keep(x):
    SHRINK.pop()
    return True


print("top-map-grow", list(map(grow_and_double, GROW)))
print("top-filter-shrink", list(filter(pop_and_keep, SHRINK)))
print("top-map-str-tuple", tuple(map(str, (1, 2))))
print("top-filter-none-str", list(filter(None, "ab")))
'''

_MAP_FILTER_EXPECTED = """any-map-list True
all-map-list True
any-map-gen True
all-map-set False
list-map-gen [2, 4, 6]
list-map-lam-gen [2, 3, 4]
list-filter-gen [1, 3]
list-filter-none-set [1, 2]
list-filter-lam-dict ['a']
list-map-str-gen ['1', '2', '3']
list-map-chr-gen ['A', 'B']
next-filter-gen 1
next-filter-default none
list-map-iter [10, 12]
list-map-grow [2, 4, 22, 24]
list-filter-shrink [1, 2]
list-map-str-list ['1', '2']
top-map-grow [2, 4, 22, 24]
top-filter-shrink [1, 2]
top-map-str-tuple ('1', '2')
top-filter-none-str ['a', 'b']
"""


def test_map_filter_special_forms_match_cpython(tmp_path):
    path = tmp_path / "map_filter_forms.py"
    path.write_text(_MAP_FILTER_PROGRAM, encoding="utf-8")
    executable = tmp_path / "map_filter_forms.out"
    compile_python(str(path), str(executable), backend="self",
                   ir_scaffold_mode="on")
    run = subprocess.run(
        [str(executable)], capture_output=True, text=True, timeout=60,
        env=dict(os.environ, PATH="/nonexistent"),
    )
    assert (run.returncode, run.stderr) == (0, "")
    assert run.stdout == _MAP_FILTER_EXPECTED
