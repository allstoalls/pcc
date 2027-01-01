"""Single Python statements for ``pcc_per_op_cost_table.py --statements``.

A group is one program. ``SETUP`` holds its definitions and ``VALUES`` the
operands by name. A statement reads operands as unannotated parameters, as
ordinary Python code does, and leaves its result in ``r``.
"""
from __future__ import annotations

SETUP = {
    "unpacking": '''
class Point:
    def __init__(self, x=1, y=2):
        self.x = x
        self.y = y

    def add(self, a, b=2):
        return a

    def rest(self, *items):
        return items

    def names(self, **items):
        return items

    @classmethod
    def made(cls, a, b=2):
        return a


class Plain:
    def __call__(self, *items, **names):
        return items


class Fixed(tuple):
    pass


def nothing():
    return 1


def one(k):
    return k


def three(a, b, c):
    return a


def defaults(a, b=2, c=3):
    return a


def only(a, *, b, c=3):
    return b


def stars(*items):
    return items


def names(**items):
    return items


def both(*items, **names):
    return items


def forward(function):
    def wrapper(*items, **names):
        return function(*items, **names)
    return wrapper


forwarded = forward(three)


def pairs():
    yield 1
    yield 2
    yield 3
''',
    "language": '''
class Empty:
    pass


class Point:
    kind = 3

    def __init__(self, x, y):
        self.x = x
        self.y = y

    def get(self):
        return self.x

    def add(self, k):
        return k

    def keyword(self, a, b=2, *, c=3):
        return a

    def rest(self, *items, **names):
        return items

    @property
    def size(self):
        return self.x

    @size.setter
    def size(self, value):
        self.x = value

    @staticmethod
    def fixed(k):
        return k

    @classmethod
    def made(cls, k):
        return k


class Child(Point):
    def __init__(self, x, y):
        super().__init__(x, y)

    def get(self):
        return super().get()


class Slotted:
    __slots__ = ("x",)

    def __init__(self, x):
        self.x = x


class Special:
    def __init__(self):
        self.items = [1, 2, 3]

    def __len__(self):
        return 3

    def __getitem__(self, key):
        return key

    def __setitem__(self, key, value):
        pass

    def __delitem__(self, key):
        pass

    def __contains__(self, item):
        return True

    def __add__(self, other):
        return other

    def __radd__(self, other):
        return other

    def __iadd__(self, other):
        return self

    def __neg__(self):
        return 1

    def __eq__(self, other):
        return True

    def __lt__(self, other):
        return True

    def __hash__(self):
        return 7

    def __bool__(self):
        return True

    def __call__(self, k):
        return k

    def __iter__(self):
        return iter(self.items)

    def __enter__(self):
        return self

    def __exit__(self, *error):
        return None

    def __str__(self):
        return "special"

    def __repr__(self):
        return "special"

    def __format__(self, spec):
        return "special"

    def __index__(self):
        return 1

    def __getattr__(self, name):
        return 5


class Descriptor:
    def __get__(self, instance, owner):
        return 4

    def __set__(self, instance, value):
        pass


class Described:
    field = Descriptor()


class Stepper:
    def __init__(self):
        self.left = 0

    def __iter__(self):
        self.left = 4
        return self

    def __next__(self):
        if self.left == 0:
            raise StopIteration
        self.left -= 1
        return self.left


class Problem(Exception):
    pass


def nothing():
    pass


def one(k):
    return k


def three(a, b, c):
    return a


def defaults(a, b=2, c=3):
    return a


def only(a, *, b, c=3):
    return a


def stars(*items):
    return items


def names(**items):
    return items


def fail(k):
    raise ValueError(k)


def fail_custom(k):
    raise Problem(k)


def count(k):
    while k:
        yield k
        k -= 1


def closure(k):
    def inner():
        return k
    return inner


def decorate(function):
    def wrapper(*items, **names):
        return function(*items, **names)
    return wrapper


@decorate
def wrapped(k):
    return k


class Number(int):
    pass


class Text(str):
    pass


class Bag(dict):
    pass


class Row(list):
    pass


GLOBAL = 4
''',
    "builtins": '''
class Point:
    def __init__(self, x):
        self.x = x


class Child(Point):
    pass


def one(k):
    return k


def less(pair):
    return pair[1]
''',
    "library": '''
import bisect
import collections
import copy
import dataclasses
import datetime
import enum
import functools
import hashlib
import heapq
import io
import itertools
import json
import math
import operator
import os.path
import random
import re
import string
import struct
import textwrap
import types
import weakref

Pair = collections.namedtuple("Pair", "x y")
PATTERN = re.compile(r"(\\w+)=(\\d+)")
WORDS = re.compile(r"\\w+")
HEAD = struct.Struct("<IHB")


@dataclasses.dataclass
class Record:
    x: int
    y: int = 2


class Color(enum.Enum):
    RED = 1
    BLUE = 2


class Target:
    pass


@functools.lru_cache(maxsize=None)
def cached(k):
    return k


def one(k):
    return k


def add(a, b):
    return a + b


partial = functools.partial(add, 1)
''',
}

VALUES = {
    "unpacking": dict(
        i="17", j="5", empty="()", tp="(1, 2, 3)", two="(1, 2)", ten="tuple(range(10))", ls="[1, 2, 3]", none="{}",
        d="{'a': 1, 'b': 2, 'c': 3}", db="{'b': 2, 'c': 3}", d8="{name: 1 for name in 'abcdefgh'}", p="Point()", call="Plain()", fn="three",
        bound="Point().add", fixed="Fixed((1, 2, 3))", pd="{'x': 3, 'y': 4}",
    ),
    "language": dict(
        i="17", j="5", neg="-9", big="2 ** 90", big2="3 ** 70", f="2.5", g="0.75", z="3 + 4j", t="True", none="None",
        s="'hello'", s2="'world'", long="'the quick brown fox ' * 20", e="''", u="'h\\u00e9llo \\u4e16'",
        b="b'hello world'", ba="bytearray(b'hello')",
        xs="[1, 2, 3, 4, 5]", ys="[6, 7]", many="list(range(100))", tp="(1, 2, 3)", tp2="(1, 2, 4)",
        d="{'a': 1, 'b': 2, 'c': 3}", di="{k: k for k in range(50)}", st="{1, 2, 3}", st2="{3, 4}", word="'b'",
        empty="[]", p="Point(1, 2)", c="Child(1, 2)", sl="Slotted(1)", sp="Special()", de="Described()", ob="Empty()",
        fn="one", bound="Point(1, 2).add", lam="lambda k: k", inner="closure(3)", step="Stepper()",
        num="Number(4)", text="Text('abc')", bag="Bag(a=1)", row="Row([1, 2, 3])", pairs="[(1, 2), (3, 4), (5, 6)]",
        call="Special()", kw="{'a': 1}", cls="Point", field="'x'",
    ),
    "builtins": dict(
        i="17", j="5", big="2 ** 90", f="2.5", s="'hello'", long="'the quick brown fox ' * 20", digits="'12345'",
        num="'3.25'", hexa="'ff'", u="'h\\u00e9llo \\u4e16'", b="b'hello world'", ba="bytearray(b'hello')", xs="[3, 1, 2, 5, 4]",
        many="[(k * 7919) % 101 for k in range(100)]", words="[str((k * 7919) % 101) for k in range(100)]",
        small="[1, 2, 3, 4, 5]", tp="(1, 2, 3)", d="{'a': 1, 'b': 2, 'c': 3}", st="{1, 2, 3}", st2="{3, 4}",
        p="Point(1)", c="Child(1)", fn="one", name="'x'", cls="Point", fl="[0.5, 1.5, 2.5, 3.5]",
        pairs="[(1, 9), (2, 8), (3, 7)]", lines="'a\\nb\\nc\\n'", csv="'a,b,c,d,e'", view="memoryview(b'hello world')",
    ),
    "library": dict(
        i="17", f="2.5", s="'name=42'", long="'alpha=1 beta=22 gamma=333 ' * 4", many="list(range(50))",
        heap="[1, 3, 5, 7]", d="{'a': [1, 2, {'b': None}], 'c': 'text', 'e': 1.5}", text="'{\"a\": [1, 2, {\"b\": null}], \"c\": \"text\"}'",
        raw="b'\\x01\\x00\\x00\\x00\\x02\\x00\\x03'", pair="Pair(1, 2)", rec="Record(1)", dq="collections.deque([1, 2, 3], 10)",
        dd="collections.defaultdict(list)", cnt="collections.Counter('hello')", when="datetime.datetime(2026, 1, 2, 3, 4, 5)",
        delta="datetime.timedelta(hours=3)", iso="'2026-01-02T03:04:05'", target="Target()", path="'/usr/local/lib/python'",
        words="'the cat sat on the mat'.split()", get="operator.itemgetter(1)", attr="operator.attrgetter('x')",
        buf="io.StringIO()", od="collections.OrderedDict(a=1, b=2)", b="b'hello world' * 10", chain="collections.ChainMap({'a': 1}, {'b': 2})",
    ),
}

STATEMENTS = {
    "unpacking": {
        "f(a, b, c)": "r = three(i, j, i)", "fn(a, b, c)": "r = fn(i, j, i)", "f(a=i, b=j, c=i)": "r = three(a=i, b=j, c=i)",
        "f(*t)": "r = three(*tp)", "fn(*t)": "r = fn(*tp)", "f(*[...])": "r = three(*ls)", "fn(*[...])": "r = fn(*ls)",
        "fn(*subclass)": "r = fn(*fixed)", "f(a, *t)": "r = three(i, *two)", "fn(a, *t)": "r = fn(i, *two)", "fn(*t, a)": "r = fn(*two, i)",
        "fn(*t, *t)": "r = stars(*two, *two)", "fn(*()) no arguments": "r = nothing(*empty)", "f(*t) with defaults": "r = defaults(*two)",
        "fn(*generator)": "r = fn(*pairs())", "fn(*map)": "r = fn(*map(one, ls))", "def f(*a): f(*t)": "r = stars(*tp)", "def f(*a): f(*ten)": "r = stars(*ten)",
        "f(**d)": "r = three(**d)", "fn(**d)": "r = fn(**d)", "fn(a, **d)": "r = fn(i, **db)", "fn(*t, **d)": "r = fn(*(i,), **db)", "fn(a=i, **d)": "r = fn(a=i, **db)",
        "fn(**d, a=i)": "r = fn(**db, a=i)", "fn(**{})": "r = nothing(**none)", "def f(**k): f()": "r = names()", "def f(**k): f(a=i)": "r = names(a=i)", "fn(*t, **{})": "r = fn(*tp, **none)", "only(a, **d)": "r = only(i, **db)",
        "def f(**k): f(**d)": "r = names(**d)", "def f(**k): f(**d8)": "r = names(**d8)", "def f(*a, **k): f(*t, **d)": "r = both(*tp, **d)", "wrapper(a, b, c)": "r = forwarded(i, j, i)",
        "o.m(*t)": "r = p.add(*two)", "o.rest(*t)": "r = p.rest(*tp)", "o.m(**d)": "r = p.add(i, **{'b': j})", "o.names(**d)": "r = p.names(**d)", "o.classmethod(*t)": "r = p.made(*two)",
        "C.classmethod(*t)": "r = Point.made(*two)", "bound(*t)": "r = bound(*two)", "o(*t)": "r = call(*tp)", "C(*t)": "r = Point(*two).x", "C(**d)": "r = Point(**pd).x",
        "max(*t)": "r = max(*tp)", "'{}'.format(*t)": "r = '{}{}'.format(*two)", "s.format(**d)": "r = '{a}{b}'.format(**d)", "dict(**d)": "r = len(dict(**d))", "print-free zip(*rows)": "r = list(zip(*(two, two)))",
    },
    "language": {
        # Integers
        "int + int": "r = i + j", "int - int": "r = i - j", "int * int": "r = i * j", "int // int": "r = i // j", "int % int": "r = i % j",
        "int / int": "r = i / j", "int ** int": "r = i ** j", "divmod by // and %": "r = (neg // j, neg % j)", "int & int": "r = i & j",
        "int << int": "r = i << j", "int ^ int": "r = i ^ j", "-int": "r = -i", "~int": "r = ~i", "int < int": "r = i < j", "int == int": "r = i == j",
        "i += 1": "i += 1\nr = 0", "big + big": "r = big + big2", "big * big": "r = big * big2", "big // big": "r = big // big2",
        "big % int": "r = big % i", "big ** 2": "r = big ** 2", "big << 5": "r = big << 5", "big == big": "r = big == big2", "int == str": "r = i == s",
        "int < float": "r = i < f",
        # Floats and complex
        "float + float": "r = f + g", "float * float": "r = f * g", "float / float": "r = f / g", "float // float": "r = f // g",
        "float % float": "r = f % g", "float ** float": "r = f ** g", "float < float": "r = f < g", "int + float": "r = i + f", "complex * complex": "r = z * z",
        # Truth and identity
        "not x": "r = not i", "x and y": "r = i and j", "x is None": "r = i is None", "a < b < c": "r = j < i < 99", "x if c else y": "r = i if t else j",
        "if list": "r = 1 if xs else 2", "if str": "r = 1 if e else 2", "if object": "r = 1 if p else 2", "if None": "r = 1 if none else 2",
        # Strings
        "str + str": "r = s + s2", "s += str": "r = s\nr += s2", "str * int": "r = s * j", "str == str": "r = s == s2", "str < str": "r = s < s2",
        "str in str": "r = s2 in long", "str[i]": "r = s[2]", "str[-1]": "r = s[-1]", "str[a:b]": "r = s[1:4]", "non-ASCII str[i]": "r = u[6]",
        "str % int": "r = '%d' % i", "str % tuple": "r = '%s:%5d' % (s, i)", "f-string str": "r = f'{s}-{s2}'", "f-string int": "r = f'{i}'",
        "f-string spec": "r = f'{i:05d}'", "f-string float": "r = f'{f:.2f}'", "f-string !r": "r = f'{s!r}'", "for c in str": "for r in s:\n    pass",
        # Bytes
        "bytes + bytes": "r = b + b", "bytes[i]": "r = b[2]", "bytes[a:b]": "r = b[1:4]", "bytes == bytes": "r = b == b'hello'", "bytearray[i] = x": "ba[1] = 104\nr = 0",
        "for x in bytes": "for r in b:\n    pass",
        # Lists and tuples
        "[]": "r = []", "[a, b, c]": "r = [i, j, s]", "list[i]": "r = xs[2]", "list[-1]": "r = xs[-1]", "list[i] = x": "xs[2] = i\nr = 0", "list[a:b]": "r = xs[1:3]",
        "list[:]": "r = xs[:]", "list[::-1]": "r = xs[::-1]", "list[a:b] = list": "xs[1:3] = ys\nr = 0", "list + list": "r = xs + ys", "list * int": "r = ys * j",
        "int in list": "r = 5 in xs", "list == list": "r = xs == ys", "list == same list": "r = many == many[:]", "del list[i]": "r = [1, 2, 3]\ndel r[0]", "[*a, *b]": "r = [*xs, *ys]",
        "(a, b)": "r = (i, j)", "(1, 2, 3)": "r = (1, 2, 3)", "tuple[i]": "r = tp[1]", "tuple[a:b]": "r = tp[0:2]", "tuple + tuple": "r = tp + tp2",
        "tuple == tuple": "r = tp == tp2", "tuple < tuple": "r = tp < tp2", "int in tuple": "r = 3 in tp", "a, b = b, a": "i, j = j, i\nr = 0",
        "a, b, c = tuple": "x, y, r = tp", "a, *b = list": "x, *r = xs", "a, b, c = list": "x, y, r = [1, 2, 3]",
        # Dicts and sets
        "{}": "r = {}", "dict()": "r = dict()", "{} and [k] = x": "r = {}\nr['a'] = i", "{} and 8 * [k] = x": "r = {}\nfor x in range(8):\n    r[x] = i", "k in {}": "r = 'a' in {}", "for in {}": "for r in {}:\n    pass", "{}.copy()": "r = {}.copy()", "{}.clear()": "r = {}\nr.clear()", "{} == {}": "r = {} == {}",
        "{'a': x, 'b': y}": "r = {'a': i, 'b': j}", "dict[str]": "r = d['b']", "dict[variable]": "r = d[word]", "dict[int]": "r = di[17]", "dict[str] = x": "d['b'] = i\nr = 0",
        "dict[int] = x": "di[17] = i\nr = 0", "dict[tuple] = x": "r = {}\nr[1, 2] = i", "str in dict": "r = 'b' in d", "int not in dict": "r = 77 not in di",
        "del dict[k]": "r = {'a': 1}\ndel r['a']", "dict == dict": "r = d == d", "dict | dict": "r = d | kw", "{**a, **b}": "r = {**d, **kw}",
        "{a, b}": "r = {i, j}", "int in set": "r = 3 in st", "set | set": "r = st | st2", "set & set": "r = st & st2", "set - set": "r = st - st2", "set == set": "r = st == st2",
        # Loops and comprehensions
        "for in range(10)": "for r in range(10):\n    pass", "for in list (100)": "for r in many:\n    pass", "for in tuple": "for r in tp:\n    pass", "for in dict": "for r in d:\n    pass",
        "for in dict.items()": "for x, r in d.items():\n    pass", "for in set": "r = 0\nfor x in st:\n    r += x", "for a, b in pairs": "for x, r in pairs:\n    pass",
        "for in enumerate": "for x, r in enumerate(xs):\n    pass", "for in zip": "for x, r in zip(xs, ys):\n    pass", "for in generator": "for r in count(4):\n    pass",
        "for in own iterator": "for r in step:\n    pass", "for with break and else": "for r in xs:\n    if r == 9:\n        break\nelse:\n    r = 0", "while": "r = 5\nwhile r:\n    r -= 1",
        "[x for x]": "r = [x for x in xs]", "[x * 2 for x if]": "r = [x * 2 for x in xs if x > 2]", "nested comprehension": "r = [x + y for x in xs for y in ys]", "{k: v for}": "r = {x: x for x in xs}", "{x for x}": "r = {x for x in xs}",
        "sum(x for x)": "r = sum(x for x in xs)", "any(x for x)": "r = any(x > 4 for x in xs)", "list(generator)": "r = list(count(4))",
        # Calls
        "f()": "r = nothing()", "f(a)": "r = one(i)", "f(a, b, c)": "r = three(i, j, s)", "f(a) with defaults": "r = defaults(i)", "f(a, c=x)": "r = defaults(i, c=j)", "f(a, b=x) keyword-only": "r = only(i, b=j)",
        "f(*items)": "r = three(*tp)", "def f(*items)": "r = stars(i, j)", "f(**names)": "r = one(**{'k': i})", "def f(**names)": "r = names(a=i, b=j)", "variable(a)": "r = fn(i)", "lambda(a)": "r = lam(i)", "closure()": "r = inner()",
        "make a closure": "r = closure(i)()", "make a lambda": "r = (lambda: i)()", "decorated f(a)": "r = wrapped(i)", "global": "r = GLOBAL",
        # Classes
        "Empty()": "r = Empty().__class__.__name__", "Point(x, y)": "r = Point(i, j).x", "Child(x, y) super().__init__": "r = Child(i, j).x", "Slotted(x)": "r = Slotted(i).x", "variable class(x, y)": "r = cls(i, j).x",
        "o.x": "r = p.x", "o.x = y": "p.x = i\nr = 0", "o.x += 1": "p.x += 1\nr = 0", "slot o.x": "r = sl.x", "slot o.x = y": "sl.x = i\nr = 0", "class attribute by o": "r = p.kind", "class attribute by class": "r = Point.kind",
        "new attribute": "ob.z = i\nr = 0", "property": "r = p.size", "property = x": "p.size = i\nr = 0", "descriptor": "r = de.field", "descriptor = x": "de.field = i\nr = 0", "__getattr__": "r = sp.missing",
        "o.m()": "r = p.get()", "o.m(a)": "r = p.add(i)", "o.m(a) with defaults": "r = p.keyword(i)", "o.m(a, c=x)": "r = p.keyword(i, c=j)", "o.m(*items)": "r = p.rest(i, j)", "bound(a)": "r = bound(i)", "o.static(a)": "r = p.fixed(i)", "C.static(a)": "r = Point.fixed(i)", "o.classmethod(a)": "r = p.made(i)", "C.classmethod(a)": "r = Point.made(i)", "C.m(o, a)": "r = Point.add(p, i)",
        "super().m()": "r = c.get()", "o.__class__": "r = p.__class__.__name__", "o.__dict__": "r = len(p.__dict__)", "isinstance": "r = isinstance(c, Point)", "type(o) is C": "r = type(p) is Point",
        "object == int": "r = sp == 1", "object == object": "r = sp == sp", "object < int": "r = sp < 1", "object + int": "r = sp + 1", "int + object": "r = 1 + sp", "object += int": "sp += 1\nr = 0", "-object": "r = -sp", "len(object)": "r = len(sp)", "object[i]": "r = sp[2]", "object[i] = x": "sp[2] = i\nr = 0", "del object[i]": "del sp[2]\nr = 0", "x in object": "r = 1 in sp", "for in object": "for r in sp:\n    pass", "if object.__bool__": "r = 1 if sp else 2", "object(a)": "r = call(i)", "str(object)": "r = str(sp)", "repr(object)": "r = repr(sp)", "f-string object": "r = f'{sp}'", "list[object]": "r = xs[sp]", "dict[object]": "r = {sp: 1}[sp]", "plain object == object": "r = p == c", "plain object as key": "r = len({p: 1})",
        "class statement": "class Made:\n    x = 1\nr = Made.x", "class statement with methods": "class Made(Point):\n    def m(self):\n        return 1\nr = Made.kind",
        "int subclass + int": "r = num + 1", "str subclass + str": "r = text + 'd'", "dict subclass[k]": "r = bag['a']", "list subclass[i]": "r = row[1]", "for in list subclass": "for r in row:\n    pass",
        # Exceptions, context managers and generators
        "try without error": "try:\n    r = i\nexcept ValueError:\n    r = 0", "try finally": "try:\n    r = i\nfinally:\n    j = 1", "raise and except": "try:\n    raise ValueError(i)\nexcept ValueError as error:\n    r = 1", "raise own class": "try:\n    raise Problem(i)\nexcept Problem as error:\n    r = 1", "except around f()": "try:\n    fail(i)\nexcept ValueError:\n    r = 1", "except own around f()": "try:\n    fail_custom(i)\nexcept Problem:\n    r = 1",
        "raise from": "try:\n    try:\n        fail(i)\n    except ValueError as error:\n        raise Problem(1) from error\nexcept Problem:\n    r = 1", "KeyError": "try:\n    r = d['z']\nexcept KeyError:\n    r = 0", "IndexError": "try:\n    r = xs[9]\nexcept IndexError:\n    r = 0", "AttributeError": "try:\n    r = p.zzz\nexcept AttributeError:\n    r = 0", "TypeError": "try:\n    r = i + s\nexcept TypeError:\n    r = 0", "ZeroDivisionError": "try:\n    r = i // 0\nexcept ZeroDivisionError:\n    r = 0", "error text": "try:\n    fail(i)\nexcept ValueError as error:\n    r = str(error)",
        "with": "with sp as x:\n    r = 1", "assert": "assert i\nr = 0", "next(generator)": "r = next(count(4))", "match int": "match i:\n    case 1:\n        r = 1\n    case 17:\n        r = 2\n    case _:\n        r = 3", "match class": "match p:\n    case Point(x=1):\n        r = 1\n    case _:\n        r = 2", "match list": "match xs:\n    case [x, *rest]:\n        r = x\n    case _:\n        r = 2", "match dict": "match d:\n    case {'a': x}:\n        r = x\n    case _:\n        r = 2", "x := y": "r = (x := i)",
    },
    "builtins": {
        # Conversions and numbers
        "int(str)": "r = int(digits)", "int(str, 16)": "r = int(hexa, 16)", "int(float)": "r = int(f)", "int(int)": "r = int(i)", "float(str)": "r = float(num)", "float(int)": "r = float(i)", "str(int)": "r = str(i)", "str(float)": "r = str(f)", "str(big)": "r = str(big)", "str(list)": "r = str(small)", "str(str)": "r = str(s)", "repr(str)": "r = repr(s)", "repr(float)": "r = repr(f)", "repr(dict)": "r = repr(d)", "repr(tuple)": "r = repr(tp)", "bool(x)": "r = bool(i)", "abs(int)": "r = abs(i)", "abs(float)": "r = abs(f)", "round(float)": "r = round(f)", "round(float, 1)": "r = round(f, 1)", "divmod": "r = divmod(i, j)", "pow(a, b, c)": "r = pow(i, j, 7)", "hex(int)": "r = hex(i)", "bin(int)": "r = bin(i)", "chr": "r = chr(i + 60)", "ord": "r = ord('a')", "hash(str)": "r = hash(s) == hash(s)", "hash(int)": "r = hash(i)", "hash(tuple)": "r = hash(tp)", "hash(float)": "r = hash(f)", "format(x, spec)": "r = format(i, '>8')", "int.bit_length": "r = i.bit_length()", "int.to_bytes": "r = i.to_bytes(4, 'little')", "int.from_bytes": "r = int.from_bytes(b'abcd', 'little')", "float.is_integer": "r = f.is_integer()",
        # Objects
        "len(list)": "r = len(small)", "len(str)": "r = len(s)", "len(dict)": "r = len(d)", "type(x)": "r = type(i) is int", "id(x)": "r = id(i) == id(i)", "isinstance(x, int)": "r = isinstance(i, int)", "isinstance(x, (a, b))": "r = isinstance(i, (str, int))", "issubclass": "r = issubclass(Child, Point)", "callable": "r = callable(fn)", "getattr constant": "r = getattr(p, 'x')", "getattr variable": "r = getattr(p, name)", "getattr default": "r = getattr(p, 'y', 3)", "hasattr yes": "r = hasattr(p, 'x')", "hasattr no": "r = hasattr(p, 'y')", "setattr": "setattr(p, name, i)\nr = 0", "vars": "r = len(vars(p))", "dir(object)": "r = len(dir(p)) > 3", "object()": "r = object() is None",
        # Sequences
        "list(tuple)": "r = list(tp)", "list(range)": "r = list(range(10))", "list(dict)": "r = list(d)", "list(str)": "r = list(s)", "tuple(list)": "r = tuple(small)", "set(list)": "r = len(set(small))", "frozenset(list)": "r = len(frozenset(small))", "dict(pairs)": "r = dict(pairs)", "dict(a=1)": "r = dict(a=1, b=2)", "dict(dict)": "r = dict(d)", "range(n)": "r = range(i)", "int in range": "r = 5 in range(i)", "range[i]": "r = range(i)[3]", "sum(list)": "r = sum(small)", "sum(floats)": "r = sum(fl)", "min(list)": "r = min(small)", "min(a, b)": "r = min(i, j)", "max(list)": "r = max(many)", "max(list, key)": "r = max(pairs, key=less)", "sorted(5)": "r = sorted(xs)", "sorted(100)": "r = sorted(many)", "sorted(100 str)": "r = sorted(words)", "sorted(key)": "r = sorted(pairs, key=less)", "sorted(key=lambda)": "r = sorted(many, key=lambda x: -x)", "sorted(reverse)": "r = sorted(many, reverse=True)", "reversed(list)": "r = list(reversed(small))", "enumerate": "r = list(enumerate(small))", "zip": "r = list(zip(small, tp))", "map": "r = list(map(one, small))", "map(str)": "r = list(map(str, small))", "map(int, strs)": "r = list(map(int, words))", "filter": "r = list(filter(None, small))", "any(list)": "r = any(small)", "all(list)": "r = all(small)", "iter and next": "r = next(iter(small))",
        # List methods
        "list.append": "r = []\nr.append(i)", "list.append x10": "r = []\nfor x in tp:\n    r.append(x)\n    r.append(x)\n    r.append(x)", "list.pop": "small.append(1)\nr = small.pop()", "list.insert": "r = [1, 2]\nr.insert(0, i)", "list.extend": "r = [1]\nr.extend(small)", "list.index": "r = small.index(3)", "list.count": "r = small.count(3)", "list.remove": "r = [1, 2, 3]\nr.remove(2)", "list.reverse": "small.reverse()\nr = 0", "list.sort": "r = many[:]\nr.sort()", "list.copy": "r = small.copy()", "list.clear": "r = [1]\nr.clear()",
        # Dict and set methods
        "dict.get": "r = d.get('a')", "dict.get missing": "r = d.get('z', 0)", "dict.setdefault": "r = d.setdefault('a', 1)", "dict.keys": "r = list(d.keys())", "dict.values": "r = list(d.values())", "dict.items": "r = list(d.items())", "dict.update": "d.update(a=3)\nr = 0", "dict.pop": "d['q'] = 1\nr = d.pop('q')", "dict.copy": "r = d.copy()", "dict.fromkeys": "r = dict.fromkeys(tp)", "set.add": "st.add(2)\nr = 0", "set.discard": "st.discard(9)\nr = 0", "set.union": "r = len(st.union(st2))", "set.issubset": "r = st.issubset(st2)", "set.update": "r = set()\nr.update(tp)\nr = len(r)",
        # String methods
        "str.join(list)": "r = ','.join(words)", "str.join(3)": "r = '-'.join(('a', 'b', 'c'))", "str.split()": "r = long.split()", "str.split(',')": "r = csv.split(',')", "str.rsplit": "r = csv.rsplit(',', 1)", "str.splitlines": "r = lines.splitlines()", "str.strip": "r = ' ab '.strip()", "str.lower": "r = s.lower()", "str.upper": "r = s.upper()", "str.replace": "r = long.replace('quick', 'slow')", "str.find": "r = long.find('dog')", "str.index": "r = s.index('l')", "str.count": "r = long.count('o')", "str.startswith": "r = s.startswith('he')", "str.startswith(tuple)": "r = s.startswith(('a', 'he'))", "str.endswith": "r = s.endswith('lo')", "str.partition": "r = csv.partition(',')", "str.title": "r = s.title()", "str.capitalize": "r = s.capitalize()", "str.zfill": "r = digits.zfill(8)", "str.ljust": "r = s.ljust(10)", "str.center": "r = s.center(11)", "str.isdigit": "r = digits.isdigit()", "str.isalpha": "r = s.isalpha()", "str.isidentifier": "r = s.isidentifier()", "str.format": "r = '{} {}'.format(s, i)", "str.format spec": "r = '{0:>5} {name:.2f}'.format(i, name=f)", "str.encode": "r = s.encode()", "non-ASCII str.encode": "r = u.encode('utf-8')", "str.translate": "r = s.translate({104: 72})", "str.removeprefix": "r = s.removeprefix('he')", "str.casefold": "r = s.casefold()", "non-ASCII str.upper": "r = u.upper()",
        # Bytes
        "bytes.decode": "r = b.decode()", "bytes.hex": "r = b.hex()", "bytes.fromhex": "r = bytes.fromhex('00ff10')", "bytes.find": "r = b.find(b'world')", "bytes.split": "r = b.split(b' ')", "bytes.join": "r = b','.join([b, b])", "bytes.replace": "r = b.replace(b'l', b'L')", "bytes(list)": "r = bytes(small)", "bytearray.append": "r = bytearray()\nr.append(65)", "bytearray.extend": "r = bytearray()\nr.extend(b)", "memoryview[i]": "r = view[2]", "memoryview[a:b]": "r = bytes(view[1:4])",
        "slice object": "r = small[slice(1, 3)]", "int(long str)": "r = int('1' * 30)",
    },
    "library": {
        "math.sqrt": "r = math.sqrt(f)", "math.floor": "r = math.floor(f)", "math.sin": "r = math.sin(f)", "math.gcd": "r = math.gcd(i, 51)", "math.isclose": "r = math.isclose(f, 2.5)", "math.log": "r = math.log(f)", "math.hypot": "r = math.hypot(f, 2.0)", "math.factorial": "r = math.factorial(20)", "math.pi": "r = math.pi",
        "re.match": "r = PATTERN.match(s).group(1)", "re.search": "r = PATTERN.search(long).end()", "re.findall": "r = WORDS.findall(long)", "re.sub": "r = WORDS.sub('x', long)", "re.sub function": "r = WORDS.sub(lambda m: m.group().upper(), long)", "re.split": "r = re.split(r'[= ]', long)", "re.compile cached": "r = re.compile(r'\\d+') is None", "re.finditer": "r = [m.start() for m in PATTERN.finditer(long)]", "no match": "r = PATTERN.match('===')",
        "json.dumps": "r = json.dumps(d)", "json.loads": "r = json.loads(text)", "json.dumps list": "r = json.dumps(many)", "json.loads list": "r = json.loads('[1, 2, 3, 4, 5, 6, 7, 8]')",
        "struct.pack": "r = struct.pack('<IHB', 1, 2, 3)", "struct.unpack": "r = struct.unpack('<IHB', raw)", "Struct.unpack": "r = HEAD.unpack(raw)",
        "namedtuple()": "r = Pair(1, i)", "namedtuple.x": "r = pair.x", "namedtuple._replace": "r = pair._replace(x=5)", "dataclass()": "r = Record(1).y", "dataclass ==": "r = rec == rec", "dataclass repr": "r = repr(rec)", "Enum member": "r = Color.RED.value", "Enum(value)": "r = Color(2).name", "Enum is": "r = Color.RED is Color.BLUE", "Enum hash": "r = len({Color.RED: 1})",
        "deque.append": "dq.append(1)\nr = 0", "deque.popleft": "dq.append(1)\nr = dq.popleft() > 0", "deque()": "r = len(collections.deque(many))", "defaultdict[k]": "r = len(dd['a'])", "defaultdict missing": "r = len(collections.defaultdict(list)['a'])", "Counter(str)": "r = len(collections.Counter('hello world'))", "Counter[k] += 1": "cnt['h'] += 1\nr = 0", "Counter.most_common": "r = len(collections.Counter('hello').most_common(1))", "OrderedDict[k] = x": "od['a'] = 1\nr = 0", "OrderedDict.move_to_end": "od.move_to_end('a')\nr = 0", "ChainMap[k]": "r = chain['b']",
        "itertools.chain": "r = list(itertools.chain(many, words))", "itertools.islice": "r = list(itertools.islice(many, 5))", "itertools.product": "r = len(list(itertools.product('ab', 'cd')))", "itertools.combinations": "r = len(list(itertools.combinations('abcd', 2)))", "itertools.permutations": "r = len(list(itertools.permutations('abc')))", "itertools.groupby": "r = [k for k, g in itertools.groupby('aabbc')]", "itertools.accumulate": "r = list(itertools.accumulate(heap))", "itertools.count": "r = next(itertools.count(3))", "itertools.zip_longest": "r = len(list(itertools.zip_longest('ab', 'c')))", "itertools.starmap": "r = list(itertools.starmap(add, [(1, 2), (3, 4)]))", "itertools.repeat": "r = list(itertools.repeat(1, 5))", "itertools.takewhile": "r = list(itertools.takewhile(bool, heap))",
        "functools.reduce": "r = functools.reduce(add, heap)", "lru_cache hit": "r = cached(3)", "partial(a)": "r = partial(i)", "operator.itemgetter": "r = get(words)", "operator.attrgetter": "r = attr(pair)", "operator.add": "r = operator.add(i, 2)", "sort by itemgetter": "r = len(sorted(words, key=get))",
        "heapq.heappush and pop": "heapq.heappush(heap, 4)\nr = heapq.heappop(heap) > 0", "heapq.heapify": "r = [3, 1, 2]\nheapq.heapify(r)", "heapq.nsmallest": "r = heapq.nsmallest(2, many)", "bisect": "r = bisect.bisect_left(many, 17)", "bisect.insort": "r = [1, 3]\nbisect.insort(r, 2)",
        "copy.copy(list)": "r = copy.copy(many)", "copy.deepcopy": "r = copy.deepcopy(d)", "copy.copy(object)": "r = copy.copy(rec).x", "datetime()": "r = datetime.datetime(2026, 1, 2).year", "datetime + timedelta": "r = (when + delta).hour", "datetime - datetime": "r = (when - when).days", "datetime.isoformat": "r = when.isoformat()", "datetime.strftime": "r = when.strftime('%Y-%m-%d')", "datetime.fromisoformat": "r = datetime.datetime.fromisoformat(iso).day", "datetime.strptime": "r = datetime.datetime.strptime('2026-01-02', '%Y-%m-%d').day", "timedelta()": "r = datetime.timedelta(days=1, hours=2).days", "datetime.weekday": "r = when.weekday()",
        "StringIO.write": "buf = io.StringIO()\nbuf.write('abc')\nr = buf.getvalue()", "BytesIO.read": "r = io.BytesIO(b).read(5)", "StringIO lines": "r = [line for line in io.StringIO('a\\nb\\n')]", "os.path.join": "r = os.path.join(path, 'x')", "os.path.basename": "r = os.path.basename(path)", "os.path.splitext": "r = os.path.splitext('a.txt')", "os.path.normpath": "r = os.path.normpath('/a/./b/../c')", "hashlib.sha256": "r = hashlib.sha256(b).hexdigest()", "hashlib.md5": "r = hashlib.md5(b).hexdigest()",
        "weakref.ref": "r = weakref.ref(target)() is target", "SimpleNamespace": "r = types.SimpleNamespace(a=1).a", "textwrap.dedent": "r = textwrap.dedent('  a\\n  b')", "string.Template": "r = string.Template('$a').substitute(a=1)", "random.random": "r = random.random() < 2", "random.randint": "r = random.randint(1, 1)", "random.shuffle": "random.shuffle(heap)\nr = 0",
    },
}


def program(group):
    """Source with a function per statement: ``program NAME COUNT``."""
    lines = [SETUP[group].strip("\n"), "", "", "VALUES = {"]
    lines += [f"    {name!r}: lambda: {text}," for name, text in VALUES[group].items()]
    lines += ["}", "STATEMENTS = {}", ""]
    rows = {"nothing": "r = 0", **STATEMENTS[group]}
    for index, (name, statement) in enumerate(rows.items()):
        used = [value for value in VALUES[group] if _reads(statement, value)]
        lines += ["", f"def statement_{index}(n{''.join(', ' + value for value in used)}):", "    r = 0", "    for _ in range(n):"]
        lines += ["        " + line for line in statement.split("\n")]
        lines += ["    return r", "", f"STATEMENTS[{name!r}] = statement_{index}, {used!r}", ""]
    lines += [
        "", "def main(name, count):", "    function, used = STATEMENTS[name]",
        "    r = function(count, *[VALUES[value]() for value in used])", "    print(name, type(r).__name__, r)", "", "",
        "import sys", "main(sys.argv[1], int(sys.argv[2]))", "",
    ]
    return "\n".join(lines)


def _reads(statement, name):
    import ast

    return any(isinstance(node, ast.Name) and node.id == name for node in ast.walk(ast.parse(statement)))
