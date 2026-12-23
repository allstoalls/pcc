"""Every kind of match pattern, over builtin values and plain classes."""

import sys
import types
from collections import ChainMap, OrderedDict, defaultdict, deque, namedtuple
from dataclasses import dataclass


def sequence(value):
    match value:
        case []:
            return "empty"
        case [1, 2]:
            return "one two"
        case [x]:
            return ("single", x)
        case ["go", (x, y)]:
            return ("nested", x, y)
        case "stop", *rest:
            return ("stop", rest)
        case [first, *_, "end"]:
            return ("ends", first)
        case [first, second, *middle, last]:
            return ("star", first, second, middle, last)
        case (a, b):
            return ("pair", a, b)
        case _:
            return "none"


def typed_sequence(value: list[int]) -> int:
    match value:
        case [a, b]:
            return a * b
        case [a, *rest]:
            return a + len(rest)
        case _:
            return -1


def mapping(value):
    match value:
        case {"kind": "circle", "radius": r}:
            return ("circle", r)
        case {"kind": "box", "size": [w, h], **rest}:
            return ("box", w, h, rest)
        case {"kind": str(kind)}:
            return ("other", kind)
        case {1: one, 2: two} if False:
            return one, two
        case {None: x}:
            return ("none", x)
        case {-1: x, 2.5: y}:
            return ("numbers", x, y)
        case {**rest}:
            return ("rest", rest)
        case _:
            return "no mapping"


class Point:
    __match_args__ = ("x", "y")

    def __init__(self, x, y):
        self.x = x
        self.y = y


class Point3(Point):
    def __init__(self, x, y, z):
        super().__init__(x, y)
        self.z = z


@dataclass
class Line:
    start: Point
    end: Point


Pair = namedtuple("Pair", "left right")


def classes(value):
    match value:
        case Point3(0, 0, z=z):
            return ("axis", z)
        case Line(Point(0, y1), end=Point(x=0, y=y2)):
            return ("vertical", y1, y2)
        case Line(start, end) as line:
            return ("line", start is line.start, end.x)
        case Point(x=x, y=0) | Point(x=0, y=x):
            return ("on axis", x)
        case Point():
            return "point"
        case Pair(left, right):
            return ("pair", left, right)
        case Point(w=1):
            return "never"
        case type():
            return "a class"
        case _:
            return "other"


def itself(value):
    match value:
        case bool(x):
            return ("bool", x)
        case int(x) | float(x):
            return ("number", x)
        case str(x) if x.isupper():
            return ("upper", x)
        case str():
            return ("str", value)
        case bytes(x) | bytearray(x):
            return ("bytes", x)
        case list([x, *_]):
            return ("list from", x)
        case list(x) | tuple(x) | set(x) | frozenset(x):
            return ("collection", len(x))
        case dict(x):
            return ("dict", x)
        case complex():
            return "complex"
        case None:
            return "None"
        case _:
            return "other"


class Colour:
    RED = "red"
    BLUE = 3
    NOTHING = None


def literals(value):
    match value:
        case True:
            return "True"
        case False:
            return "False"
        case None:
            return "None"
        case 0 | 1:
            return "bit"
        case -1 | -2.5:
            return "negative"
        case 1 + 2j | -3j:
            return "complex"
        case Colour.RED:
            return "red"
        case Colour.BLUE:
            return "blue"
        case "a" "b" | b"ab":
            return "ab"
        case 0x10 | 1_000:
            return "large"
        case ("x" | "y") as letter:
            return ("letter", letter)
        case [("x" | "y") as letter, int() as number]:
            return ("both", letter, number)
        case other:
            return ("other", other)


def guards(value):
    seen = []

    def check(x):
        seen.append(x)
        return x > 2

    match value:
        case [x] if check(x):
            result = "first"
        case [x] if check(x + 1):
            result = "second"
        case [y]:
            result = "third"
        case x if x == "text":
            result = "text"
        case _:
            result = "nothing"
    return result, seen


def binds(value):
    x = "before"
    match value:
        case [x, 1]:
            pass
        case [x, 2] if False:
            pass
        case [_, _, 3]:
            pass
    return x


class Loud:
    """Says what the match asks it."""

    __match_args__ = ("a", "b")
    asked: list = []

    @property
    def a(self):
        Loud.asked.append("a")
        return 1

    @property
    def b(self):
        Loud.asked.append("b")
        return 2

    @property
    def broken(self):
        raise ValueError("broken property")

    def __getattr__(self, name):
        Loud.asked.append(name)
        raise AttributeError(name)


def attributes():
    match Loud():
        case Loud(1, 3):
            print("no")
        case Loud(missing=1):
            print("no")
        case Loud(b=2, a=1):
            print("matched", Loud.asked)
    try:
        match Loud():
            case Loud(broken=1):
                print("no")
    except ValueError as error:
        print("raised", error)


class ListArgs:
    __match_args__ = ["x"]


class NumberArgs:
    __match_args__ = (1,)


class TwiceArgs:
    __match_args__ = ("x", "x")
    x = 1


class OneArg:
    __match_args__ = ("x",)
    x = 1


def errors():
    def run(number):
        keys = types.SimpleNamespace(a="a", b="a")
        not_a_class = 3
        match number:
            case 0:
                match object():
                    case object(x):
                        return x
            case 1:
                match ListArgs():
                    case ListArgs(x):
                        return x
            case 2:
                match NumberArgs():
                    case NumberArgs(x):
                        return x
            case 3:
                match TwiceArgs():
                    case TwiceArgs(1, 1):
                        return 1
            case 4:
                match OneArg():
                    case OneArg(1, x=1):
                        return 1
            case 5:
                match OneArg():
                    case OneArg(1, 2):
                        return 1
            case 6:
                match 1:
                    case int(1, 2):
                        return 1
            case 7:
                match 1:
                    case not_a_class():
                        return 1
            case 8:
                match {"a": 1, "c": 2}:
                    case {keys.a: 1, keys.b: 1}:
                        return 1
            case 9:
                match 1j:
                    case complex(x):
                        return x
        return "no match"

    for number in range(11):
        try:
            print(number, run(number))
        except Exception as error:
            print(number, type(error).__name__, error)


class Words(list):
    pass


class Table(dict):
    def __missing__(self, key):
        return "missing"


class Text(str):
    pass


class Count(int):
    pass


def subclasses(value):
    match value:
        case Table({"a": a}):
            return ("table", a)
        case Words([a, *_]):
            return ("words", a)
        case Text(text):
            return ("text", type(text).__name__)
        case Count(count):
            return ("count", count + 1)
        case {"a": a}:
            return ("mapping", a)
        case [a, *_]:
            return ("sequence", a)
    return "nothing"


def shadowed(value, int):
    match value:
        case int(x):
            return x
    return "no"


def loop(commands):
    total = 0
    for command in commands:
        match command:
            case "skip":
                continue
            case "stop":
                break
            case ["add", *numbers]:
                for number in numbers:
                    total += number
            case {"times": factor}:
                total *= factor
    else:
        return ("all", total)
    return ("stopped", total)


def generator(values):
    for value in values:
        match value:
            case [x, *rest]:
                yield x
                yield rest
            case {"many": inner}:
                yield from inner
            case x:
                yield (yield x)


def closure(value):
    match value:
        case [x, y]:
            return lambda: x + y
        case {"f": f, **rest}:
            return lambda: f(rest)
    return lambda: None


for case in ([], [1, 2], [7], ["go", (1, 2)], ["go", 3], ["stop"], ["stop", 1, 2], [1, 5, 6, "end"],
             [1, 2, 3], (1, 2, 3, 4, 5), (8, 9), range(3), range(1, 3), "ab", b"ab", bytearray(b"ab"),
             {1, 2}, {1: 2}, iter([1, 2]), deque([1, 2, 3]), memoryview(b"xyz"), Pair(5, 6), None, 12):
    print("sequence", type(case).__name__, sequence(case))
print(typed_sequence([3, 4]), typed_sequence([1, 2, 3]), typed_sequence([]))

for case in ({"kind": "circle", "radius": 2, "more": 1}, {"kind": "box", "size": (1, 2), "colour": "red"},
             {"kind": "box", "size": 3}, {"kind": 1}, {None: 5}, {-1: "a", 2.5: "b"}, {},
             OrderedDict(kind="circle", radius=3), ChainMap({"kind": "x"}, {"kind": "y"}),
             types.MappingProxyType({"kind": "box", "size": [3, 4]}), [("kind", "circle")], "kind", {"kind"}):
    print("mapping", mapping(case))
table = defaultdict(list)
print(mapping(table), len(table))

for case in (Point3(0, 0, 9), Point3(0, 1, 9), Line(Point(0, 1), Point(0, 2)), Line(Point(1, 1), Point(4, 2)),
             Point(5, 0), Point(0, 6), Point(1, 2), Pair(1, 2), int, Point, 5):
    print("class", classes(case))

for case in (True, 3, 2.5, "ABC", "abc", b"x", bytearray(b"y"), [4, 5], [], (1, 2), {1, 2, 3},
             frozenset("ab"), {"k": 1}, 2j, None, ..., Text("UP"), Count(4)):
    print("itself", itself(case))

for case in (True, False, None, 1, 0, 1.0, -1, -2.5, 1 + 2j, -3j, "red", 3, "ab", b"ab", 16, 1000, "x",
             ["y", 4], ("x", "x"), [None]):
    print("literal", literals(case))

for case in ([3], [2], [1], "text", 5):
    print("guard", guards(case))
print(binds([1, 1]), binds([1, 2]), binds([1, 3]), binds([1, 2, 3]))
attributes()
errors()
for case in (Table(a=1), Table(), Words("pq"), Words(), Text("t"), Count(1), {"a": 2}, ["b"], 7):
    print("subclass", subclasses(case))
print(shadowed(OneArg(), OneArg), shadowed(3, OneArg))
print(loop(["skip", ["add", 1, 2], {"times": 5}]), loop([["add", 1], "stop", ["add", 2]]))
print(list(generator([[1, 2, 3], {"many": "ab"}, 5])))
print(closure([1, 2])(), closure({"f": sorted, "b": 1, "a": 2})(), closure(3)())

match sys.version_info:
    case [3, *_]:
        print("version")
match 1, 2:
    case x, y if x > y:
        print("greater")
    case x, y:
        print("not greater", x, y)
match = [1, 2]
match[0] = 5
case = match
print(match, case[0], *case)
match case:
    case [5, *case]:
        print(case)


def walrus_subjects(value):
    match first := value:
        case int():
            print("one", first)
    match second := value,:
        case item as single,:
            print("tuple", second, item, single)
    match (third := value), 2:
        case _, two:
            print(third, two)


walrus_subjects(5)
