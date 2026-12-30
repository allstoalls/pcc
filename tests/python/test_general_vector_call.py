"""Calls that are not exactly positional run through the vector entry too.

`obj.name(x)` where the method also has `y=1`, `f(x, z=3)`, a bound method and
a class called as a value used to build `(self, x)`, bind the signature into a
second tuple and unpack that again. The runtime now fills the vector frame
itself: the values given, then the keyword of each formal's name or its plain
default. A default is borrowed from the function's own pair of captures and
signature. That is written once, when the function is made, and the caller owns
the function until the call has returned, also when the body takes the function
out of its class. A keyword's value is owned, for the callee may reach the
mapping. What does not fit is left to the binder, which reports it.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python


SEMANTIC_PROGRAM = '''import gc

log = []


class Noisy:
    def __init__(self, name):
        self.name = name

    def __del__(self):
        log.append("gone " + self.name)


class Box:
    def __init__(self, value=3):
        self.value = value

    def one(self, x, y=1):
        return self.value, x, y

    def three(self, x, a=0, b=None, c="q"):
        return self.value, x, a, b, c

    def only(self, a=7):
        return a

    def seven(self, a, b=2, c=3, d=4, e=5, f=6, g=7):
        return [a, b, c, d, e, f, g]

    def shared(self, x, seen=[]):
        seen.append(x)
        return list(seen)

    def suspended(self, n, step=2):
        for i in range(n):
            yield i * step

    def boom(self, x, y="default"):
        raise ValueError(y + str(x))

    def __call__(self, x, y="called"):
        return x, y

    @property
    def view(self, extra="property default"):
        return extra


class Removing:
    def drop(self, x, y=Noisy("dropped")):
        del Removing.drop
        gc.collect()
        log.append("in call")
        return y.name, x

    def fail(self, x, y=Noisy("failed")):
        del Removing.fail
        gc.collect()
        raise KeyError(y.name)

    def keep(self, x, y=Noisy("returned")):
        del Removing.keep
        return y


def plain(x, y="plain"):
    return x, y


def two(x="first", y="second"):
    return x, y


def nested(depth, acc=()):
    if depth == 0:
        return len(acc)
    call = [nested][0]
    return call(depth - 1, acc + (depth,)) + call(0)


def maker(offset):
    def inner(x, scale=10, extra=offset):
        return x * scale + offset + extra
    return inner


def message(call):
    try:
        return call()
    except (TypeError, ValueError, KeyError) as error:
        return type(error).__name__ + ": " + str(error)


class Holder:
    """Empties the mapping that its caller passed with ``**``."""

    def take(self, options, x, y=None, z=None):
        options.clear()
        gc.collect()
        log.append("cleared")
        return x, y.name, z

    def lose(self, options, x, y=None):
        options.clear()
        gc.collect()
        raise ValueError("lost " + y.name)


class Point:
    def __init__(self, x, y=2, label="p"):
        self.values = x, y, label

    def show(self):
        return self.values


class Refusing:
    def __init__(self, x):
        if x < 0:
            raise ValueError("negative")
        self.x = x


class Returning:
    def __init__(self, x=1):
        return x


class Named(str):
    pass


def positional_only(x, y=1, /):
    return x, y


def positional_then(x, /, y=1):
    return x, y


def keyword_only(x, *, y=1):
    return x, y


def collecting(x, *rest, y=1, **options):
    return x, rest, y, sorted(options.items())


def keywords(box, functions):
    plain_value, two_value = functions[0], functions[1]
    print(box.one(1, y=5), box.one(x=1), box.one(y=2, x=1), box.three(1, c=3), box.three(1, b=2, a=1), box(y=1, x=2))
    print(box.seven(0, g=1), box.seven(a=0, b=1, c=1, d=1, e=1, f=1, g=1), list(box.suspended(2, step=7)))
    print(plain_value(y=1, x=2), two_value(y=3), two_value(**{}), two_value(**{"x": 1}), two_value(*(1,), **{"y": 2}))
    print(plain_value(*(1, 2)), plain_value(*[1]), two_value(*()), two_value(*range(2)), two_value(*"ab"))
    print(plain_value(**{Named("x"): 1, Named("y"): 2}))
    bound = [box.one, box.three, box.shared]
    print(bound[0](1), bound[0](1, 2), bound[0](1, y=3), bound[0](x=4), bound[1](1, c=2), bound[1](*(1, 2, 3)))
    print(sorted("bca", key=[box.one][0]), list(map(bound[0], [1, 2])), bound[2](3), box.shared(4))
    wrong = [
        lambda: box.one(1, 2, y=3), lambda: box.one(1, w=3), lambda: box.one(y=3), lambda: plain_value(1, x=2),
        lambda: plain_value(w=1), lambda: plain_value(), lambda: bound[0](), lambda: bound[0](1, 2, 3),
        lambda: bound[0](1, x=2), lambda: bound[1](1, w=2), lambda: two_value(1, 2, 3), lambda: two_value(*(1, 2, 3)),
        lambda: two_value(**{"x": 1, "w": 2}), lambda: two_value(**{1: 2}), lambda: box.boom(1, y="k"),
    ]
    for call in wrong:
        print(message(call))
    others = [positional_only, positional_then, keyword_only, collecting]
    print([f(1) for f in others], [message(lambda: f(1, y=2)) for f in others], [message(lambda: f(x=1)) for f in others])
    print(collecting(1, 2, 3, y=4, z=5, a=6))

    holder = [Holder(), 1][0]
    options = {"x": 1, "y": Noisy("keyword"), "z": 3}
    print(holder.take(options, **options), options, log)
    options = {"x": 1, "y": Noisy("raised")}
    print(message(lambda: holder.lose(options, **options)), options, log)
    log.clear()

    classes = [Point, Refusing, Returning, Named]
    print(classes[0](1).show(), classes[0](1, 3).show(), classes[0](x=1, label="q").show(), classes[0](*(1, 2, 3)).show())
    print(classes[1](2).x, message(lambda: classes[1](-1)), message(lambda: classes[1]()), message(lambda: classes[1](1, 2)))
    print(message(lambda: classes[1](y=2)), message(lambda: classes[2]()), message(lambda: classes[2](x=2)), classes[3]("n"))
    print([type(c(1)).__name__ for c in classes[:2]], message(lambda: classes[1](**{2: 3})))


def main():
    box = [Box(), 1][0]
    print(box.one(2), box.one(2, 9), box.three(1), box.three(1, 2), box.three(1, 2, 3), box.three(1, 2, 3, 4))
    print(box.only(), box.only(None), box.seven(0), box.seven(0, 1, 1, 1), box.shared(1), box.shared(2))
    print(list(box.suspended(3)), list(box.suspended(3, 5)), box(1), box(1, 2), box.view)
    print(message(lambda: box.boom(4)), message(lambda: box.boom(4, "given")))
    print(message(lambda: box.one()), message(lambda: box.one(1, 2, 3)), message(lambda: box.seven()))
    functions = [plain, two, maker(1), lambda x, y=4: (x, y)]
    print([f(1) for f in functions], functions[1](), [f(1, 2) for f in functions])
    print(list(map(functions[0], "ab")), sorted([3, 1, 2], key=[lambda v, sign=-1: v * sign][0]))
    print(nested(6))
    keywords(box, functions)

    item = [Removing(), 1][0]
    print(item.drop(1), log)
    print(message(lambda: item.fail(1)), log)
    kept = item.keep(1)
    print(kept.name, log)
    del kept
    print(log, hasattr(item, "drop"), hasattr(item, "fail"), hasattr(item, "keep"))
    total = 0
    for i in range(20000):
        total += len(box.three(i)) + box.only()
    print(total)


main()
'''


KEYWORD_ONLY_PROGRAM = '''class Box:
    def one(self, x, *, y="plain"):
        return x, y

    def need(self, x, y=2, *, z, w=4):
        return x, y, z, w

    def only(self, *, a=1, b=2, c=3):
        return a, b, c


def free(x=1, *, y=2, z):
    return x, y, z


def outer(step):
    def add(x, *, scale=1):
        return x * scale + step
    return add


def message(call):
    try:
        return call()
    except Exception as error:
        return type(error).__name__ + ": " + str(error)


def main():
    box = [Box()][0]
    f = [free][0]
    add = [outer(5)][0]
    one = box.one
    need = box.need
    only = [box.only][0]
    print(box.one(1), box.one(1, y=2), box.one(x=1, y=3), box.one(y=4, x=1))
    print(one(1), one(1, y=2), one(x=1, y=3), one(*(1,)), one(*(1,), **{"y": 5}))
    print(box.need(1, z=3), box.need(1, 5, z=3), box.need(1, w=8, z=3, y=9), need(1, z=3), need(z=3, x=0))
    print(box.only(), box.only(c=9), only(), only(b=7), only(c=1, a=2, b=3))
    print(f(z=3), f(0, z=3), f(z=1, x=2, y=3), add(2), add(2, scale=10), add(x=2, scale=3))
    print(message(lambda: box.one(1, 2)), message(lambda: one(1, 2)), message(lambda: one()))
    print(message(lambda: box.need(1)), message(lambda: need(1)), message(lambda: need(1, 2, 3, z=4)))
    print(message(lambda: only(1)), message(lambda: box.only(d=1)), message(lambda: f()), message(lambda: f(1, 2, z=3)))
    print(message(lambda: one(1, x=2)), message(lambda: add(1, scale=2, more=3)))
    print([one(i) for i in range(3)], list(map(one, "ab")), sorted([3, 1, 2], key=add))


main()
'''


STAR_PROGRAM = '''def ident(*rest):
    return rest
def two(x="first", y="second"):
    return x, y
class Seq:
    def __iter__(self):
        return iter([1, 2])
class Old:
    def __getitem__(self, i):
        if i > 1:
            raise IndexError
        return i * 10
def message(call):
    try:
        return call()
    except Exception as error:
        return type(error).__name__ + ": " + str(error)
def bad():
    yield 1
    raise ValueError("in the generator")
def main():
    f = [ident][0]
    g = [two][0]
    a = (1, 2)
    l = [3, 4]
    print(f(*a), f(*a) is a, (*a,) == a, f(*l), f(*Seq()), f(*Old()), f(*"xy"), f(*{5: 6}), f(*range(3)), f(*bad.__name__))
    print(g(*a), g(*()), g(*Seq()), g(*(i for i in l)), g(*a, **{}), g(*(7,), y=8))
    print(message(lambda: f(*5)), message(lambda: f(*None)), message(lambda: f(*bad())), message(lambda: g(*(1, 2, 3))))
    print(message(lambda: f(*object())))
    kept = f(*l)
    l.append(9)
    print(kept, l)
    shown = (*a,)
    print(shown, shown is a)
main()
'''


NAMED_PROGRAM = '''import collections
import dataclasses
import functools
import gc
import textwrap

log = []


class Noisy:
    def __init__(self, name, tail=""):
        self.name = name + tail

    def __del__(self):
        log.append("gone " + self.name)


class Box:
    def __init__(self, value=3, *, unit="m"):
        self.value = value
        self.unit = unit

    def put(self, value, scale=1, *, shift=0):
        return self.value, value, scale, shift

    def many(self, a, b, c, d, e, f, g, h=8):
        return a, b, c, d, e, f, g, h

    def raising(self, value, other=None):
        del Box.raising
        gc.collect()
        raise ValueError(value.name + other.name)

    @classmethod
    def made(cls, value, unit="k"):
        return cls(value, unit=unit)

    @staticmethod
    def fixed(value, unit="s"):
        return value, unit

    def __call__(self, value, *, shift=1):
        return value, shift


class Hook(Box):
    @property
    def put(self):
        return lambda value, scale=5: (value, scale)


class Dynamic:
    def __getattr__(self, name):
        return lambda **options: (name, sorted(options.items()))


class Made:
    def __new__(cls, value, extra=2):
        self = super().__new__(cls)
        self.values = value, extra
        return self


class Meta(type):
    def __call__(cls, *args, **options):
        return cls.__name__, args, options


class Metered(metaclass=Meta):
    pass


@dataclasses.dataclass
class Record:
    x: int
    y: list = dataclasses.field(default_factory=list)
    z: str = "z"


Pair = collections.namedtuple("Pair", "left right", defaults=[4])


class Broken(Exception):
    pass


def message(call):
    try:
        return call()
    except Exception as error:
        return type(error).__name__ + ": " + str(error)


def echo(x, y="echo"):
    return x, y


def swap(obj):
    obj.put = lambda value, scale: ("swapped", value, scale)
    return 6


def fail(text):
    raise KeyError(text)


def locals_and_constants(box, x, y):
    print(box.put(x, scale=y), box.put(value=x, scale=y), box.put(x, y, shift=x), box.put(shift=y, value=x))
    print(box.put(1, scale=2.5), box.put(value="v", scale=None), box.put(x, scale=True), box(x, shift=y), box(value=1))
    print(box.put(x, scale=(x := 50)), x, box.put(value=x, shift=[x, y][1]), box.put(x + 1, scale=y * 2))
    print(box.many(1, 2, 3, 4, 5, 6, 7, h=x), box.many(1, 2, 3, 4, 5, 6, h=8, g=7), box.many(a=1, b=2, c=3, d=4, e=5, f=6, g=7))
    print(box.made(x, unit="u").unit, box.fixed(x, unit=y), box.made(value=1).unit)


def others(values):
    fill, pair, record, box, made, metered, partial = values
    print(fill("aa bb cc", width=5), pair(1, right=2), pair(left=1), record(x=1), record(1, z="w"), record(1, y=[2]))
    print(box(value=1, unit="q").unit, box(2, unit="r").value, box(unit="t").value, made(value=1).values, made(1, extra=3).values)
    print(metered(1, a=2), partial(y=2), partial(x=1, y=3), message(lambda: partial(1, y=3)))
    print(message(lambda: record(y=1)), message(lambda: box(1, 2, unit=3)), message(lambda: box(size=1)), message(lambda: made(extra=1)))


def builtins(values, text, numbers):
    order, number, words, joined = values
    print(order(numbers, reverse=True), order(numbers, key=lambda v: -v), number("17", base=8), joined("a", "b", sep="-"))
    print(words(sep=","), text.split(sep=","), text.split(",", maxsplit=1), text.encode(encoding="ascii"))
    print(message(lambda: order(numbers, down=True)), message(lambda: text.split(by=",")), message(lambda: number("1", radix=2)))


def problems(box, function):
    wrong = [
        lambda: box.put(1, value=2), lambda: box.put(scale=2), lambda: box.put(1, size=2), lambda: box.put(1, 2, 3, shift=4),
        lambda: function(1, x=2), lambda: function(y=2), lambda: function(1, 2, y=3), lambda: function(1, z=3),
        lambda: box.missing(x=1), lambda: box.put(fail("first"), scale=fail("second")), lambda: box.put(1, scale=fail("second")),
        lambda: [None][0](x=1), lambda: Broken(x=1), lambda: box.many(1, 2, 3, 4, 5, 6, 7, 8, h=9),
    ]
    for call in wrong:
        print(message(call))


def lifetimes(box, function):
    print(function(Noisy("a"), y=Noisy("b"))[1].name, log)
    print(message(lambda: box.raising(Noisy("c"), other=Noisy("d", tail="e"))), log, hasattr(Box, "raising"))
    print(message(lambda: function(Noisy("f"), w=Noisy("g"))), log)
    print(message(lambda: function(Noisy("h"), y=fail("i"))), log)
    log.clear()


def main():
    locals_and_constants([Box(), 1][0], 7, 9)
    locals_and_constants([Box(value=4), 1][0], 2.5, 3)
    hook, dynamic, ordered = [Hook(), Dynamic(), Box(2)]
    print(hook.put(1, scale=2), hook.put(value=3), dynamic.any(b=1, a=2), ordered.put(1, scale=swap(ordered)), ordered.put(1, scale=2))
    others([textwrap.fill, Pair, Record, Box, Made, Metered, functools.partial(echo, x=5)])
    builtins([sorted, int, "a,b,c".split, "{0}{1}{sep}".format], "a,b,c", [2, 3, 1])
    problems([Box(), 1][0], [echo][0])
    lifetimes([Box(), 1][0], [echo][0])
    box, function, total = [Box(1), 1][0], [echo][0], 0
    for i in range(20000):
        total += box.put(i, scale=2)[1] + function(i, y=i)[1] + box.put(value=i, shift=i + 1)[3] + len(function(str(i), y="n"))
    print(total)


main()
'''


ALLOCATION_PROGRAM = '''from pcc.extern import c_int64, extern

allocation_count = extern("pcc_gc_metric_allocation_count", (), c_int64)


class Box:
    def __init__(self, value):
        self.value = value

    def mix(self, a, b=1, c=None):
        return self.value + a + b


def add(a, b=1, c=None):
    return a + b


def methods(item, rounds):
    total = 0
    for r in range(rounds):
        total += item.mix(r)
    return total


def values(function, rounds):
    total = 0
    for r in range(rounds):
        total += function(r)
    return total


def starred(function, rounds):
    total = 0
    for r in range(rounds):
        values = (r,)
        total += function(*values)
    return total


def named(function, rounds):
    total = 0
    for r in range(rounds):
        total += function(r, b=1)
    return total


def main():
    box = [Box(0), 1][0]
    for name, run, target in (
        ("method", methods, box), ("value", values, add), ("bound", values, box.mix), ("star", starred, add), ("keyword", named, add),
        ("bound keyword", named, box.mix),
    ):
        run(target, 10)
        before = allocation_count()
        total = run(target, 5000)
        print(name, total, (allocation_count() - before) / 5000.0, sep=",")


main()
'''


def _run(tmp_path, program, archive):
    source = tmp_path / "defaults.py"
    source.write_text(program)
    binary = tmp_path / "defaults"
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on", runtime_archive=str(archive))
    result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60,
                            env=dict(os.environ, PATH="/nonexistent"))
    assert result.returncode == 0, result.stdout + result.stderr
    return source, result


def test_a_function_keeps_its_captures_pair():
    """The vector frame borrows from the pair, so nothing but new defaults replaces it.

    A call that takes a default holds the pair until it ends.
    """
    runtime = Path(__file__).resolve().parents[2] / "pcc" / "runtime" / "py"
    writes = re.compile(r"(?:pcc_gc_store_(?:field_)?ptr\w*\([^\n]*ptr_add\((?:fn|func|function|method|original), 64\)"
                        r"|store_ptr\((?:fn|func|function|method|original), 64,)[^\n]*")
    found = {line for path in sorted(runtime.glob("py_*.py")) for line in writes.findall(path.read_text())}
    assert found == {"store_ptr(fn, 64, null())", "pcc_gc_store_ptr(fn, ptr_add(fn, 64), captures)",
                     "pcc_gc_store_ptr(func, ptr_add(func, 64), pair)"}


@pytest.mark.integration
@pytest.mark.parametrize("program", (SEMANTIC_PROGRAM, KEYWORD_ONLY_PROGRAM, STAR_PROGRAM, NAMED_PROGRAM),
                         ids=("shapes", "keyword only", "star", "keywords from slots"))
def test_calls_of_every_shape_match_cpython(tmp_path, pcc_runtime_archive, program):
    source, result = _run(tmp_path, program, pcc_runtime_archive)
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    assert result.stdout.splitlines() == expected.stdout.splitlines()
    assert result.stderr == ""


@pytest.mark.integration
def test_calls_of_every_shape_make_no_bound_tuple(tmp_path, pcc_runtime_archive):
    _source, result = _run(tmp_path, ALLOCATION_PROGRAM, pcc_runtime_archive)
    # At most what the caller's own arguments take: a splat's tuple.
    most = {"method": 1.1, "value": 1.1, "bound": 1.1, "star": 1.1, "keyword": 0.1, "bound keyword": 0.1}
    rows = [line.split(",") for line in result.stdout.splitlines()]
    assert [name for name, _total, _count in rows] == list(most)
    for name, total, count in rows:
        assert int(total) == sum(r + 1 for r in range(5000)), name
        assert float(count) <= most[name], result.stdout
