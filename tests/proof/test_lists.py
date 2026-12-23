"""Python's own lists in checked functions."""

import random

import pytest

from pcc.proof.session import CheckError

from .support import check, normal_form

HEAD = """
from dataclasses import dataclass
from pcc.proof.lists import append_nil, each, each_append, item_mapped, length_append, length_mapped, total_append
from pcc.proof.prelude import Eq, Refl
from pcc.proof.strings import size_joined
from pcc.proof.runtime import Bool, Data, Fn, Level, Nat, Type, decreases, given, linear, rewrite
"""

ACCEPTED = {
    "build": """
def both(xs: list[Nat], ys: list[Nat]) -> list[Nat]:
    return [0, *xs, 7, *ys] + [len(xs)] + []

r: list[Nat] = both([1, 2], [3])
q: list[list[Nat]] = [[], [1], [*r, *r]]
""",
    "match": """
def second(xs: list[Nat]) -> Nat:
    match xs:
        case [_, x, *_]:
            return x
        case [x]:
            return x + 100
        case []:
            return 1000

def merged(xs: list[Nat], ys: list[Nat]) -> list[Nat]:
    match xs, ys:
        case ([], _):
            return ys
        case ([x, *rest], []):
            return [x, *rest]
        case ([x, *rest], [y, *more]):
            return [x, y, *merged(rest, more)]

r: list[Nat] = [second([]), second([1]), second([1, 2]), second([1, 2, 3])]
q: list[Nat] = merged([1, 2, 3], [4])
""",
    "loops": """
def largest(xs: list[Nat]) -> Nat:
    best = 0
    for x in xs:
        if x > best:
            best = x
    return best

def find(xs: list[Nat], wanted: Nat) -> Nat:
    place = 0
    for x in xs:
        if x == wanted:
            return place
        place += 1
    return place

def until_zero(xs: list[Nat]) -> list[Nat]:
    out: list[Nat] = []
    for x in xs:
        if x == 0:
            break
        out = [x, *out]
    return out

def drained(xs: list[Nat]) -> Nat:
    n = 0
    for _ in xs:
        n += 1
    return n

r: list[Nat] = [largest([3, 9, 4]), find([5, 6, 7], 6), find([5], 1), drained([4, 4])]
q: list[Nat] = until_zero([1, 2, 0, 3])
""",
    "index": """
def at(xs: list[Nat], i: Nat) -> Nat:
    if i < len(xs):
        return xs[i]
    return 0

def ends(xs: list[Nat], some: Eq[0 < len(xs), True]) -> Nat:
    n = len(xs)
    assert n > 0
    return xs[0] + xs[n - 1]

def summed(xs: list[Nat]) -> Nat:
    s, i = 0, 0
    while i < len(xs):
        decreases(len(xs) - i)
        s += xs[i]
        i += 1
    return s

r: list[Nat] = [at([4, 5], 1), at([4, 5], 2), summed([1, 2, 3])]
q: Nat = [7, 8, 9][2]
""".replace("""
def ends(xs: list[Nat], some: Eq[0 < len(xs), True]) -> Nat:
    n = len(xs)
    assert n > 0
    return xs[0] + xs[n - 1]
""", """
def first(xs: list[Nat], some: Eq[0 < len(xs), True]) -> Nat:
    return xs[0]
"""),
    "parts": """
def halves(xs: list[Nat]) -> list[list[Nat]]:
    k = len(xs) // 2
    return [xs[:k], xs[k:], xs[1:3], xs[2:1], xs[:]]

r: list[list[Nat]] = halves([1, 2, 3, 4, 5])
q: Nat = sum([1, 2, 3][1:])
""",
    "comprehensions": """
def squares(n: Nat) -> list[Nat]:
    return [i * i for i in range(n)]

def picked(xs: list[Nat], low: Nat) -> list[Nat]:
    return [x + 1 for x in xs if x > low if x != 5]

r: list[Nat] = squares(5) + [i for i in range(2, 6)] + picked([1, 4, 5, 6], 2)
q: list[Bool] = [x == 0 for x in [0, 1]]
""",
    "generic": """
def twice[u: Level, A: Type[u]](xs: list[A]) -> list[A]:
    return xs + xs

def folded[A: Type, B: Type](f: Fn[A, B, B], xs: list[A], last: B) -> B:
    match xs:
        case []:
            return last
        case [x, *rest]:
            return f(x)(folded(f, rest, last))

def zeros(n: Nat) -> list[Nat]:
    out: list[Nat] = []
    for _ in range(n):
        out = [0] + out
    return out

r: list[Nat] = twice([1, 2])
q: Nat = folded(lambda x: lambda y: x + y * 2, [1, 2, 3], 0) + len(zeros(4))
""",
    "trees": """
class Tree(Data):
    pass

@dataclass(frozen=True)
class Node(Tree):
    value: Nat
    children: list[Tree]

def size(t: Tree) -> Nat:
    match t:
        case Node(_, children):
            return size_all(children) + 1

def size_all(ts: list[Tree]) -> Nat:
    match ts:
        case []:
            return 0
        case [t, *rest]:
            return size(t) + size_all(rest)

r: Nat = size(Node(1, [Node(2, []), Node(3, [Node(4, [])])]))
q: Nat = r
""",
    "tuples": """
def divided(n: Nat, m: Nat, some: Eq[0 < m, True]) -> tuple[Nat, Nat]:
    return n // m, n % m

def swapped[A: Type, B: Type](p: tuple[A, B]) -> tuple[B, A]:
    a, b = p
    return b, a

def back[A: Type, B: Type](p: tuple[A, B]) -> Eq[swapped(swapped(p)), p]:
    return Refl()

def first_match(xs: list[tuple[Nat, Nat]], key: Nat) -> Nat:
    match xs:
        case []:
            return 0
        case [(k, v), *rest]:
            if k == key:
                return v
            return first_match(rest, key)

def spread(xs: list[Nat]) -> tuple[Nat, Nat, Bool]:
    low, high, any_seen = 0, 0, False
    for i, x in enumerate(xs, 1):
        low, high = low + i, high + x * i
        any_seen = True
    return low, high, any_seen

def dot(xs: list[Nat], ys: list[Nat]) -> Nat:
    s = 0
    for a, b in zip(xs, ys):
        for c, d in [(a, b)]:
            s += c * d
    return s

q, w = 1, 2
r: tuple[Nat, Nat, list[Nat]] = (first_match([(1, 5), (2, 7)], 2), dot([1, 2, 3], [4, 5]), [a + b for a, b in zip([1, 2], [3, 4]) if a > 1])
q: tuple[tuple[Nat, Nat, Bool], Nat, tuple[Nat, Nat]] = (spread([3, 4]), swapped((1, True))[1], divided(17, 5, Refl()))
""".replace("q, w = 1, 2\n", ""),
    "strings": """
def shouted(s: str) -> str:
    out = ""
    for c in s:
        if c == " ":
            continue
        out += c + "!"
    return out

def starts(s: str, prefix: str) -> Bool:
    return s[:len(prefix)] == prefix

def initial(s: str) -> str:
    if len(s) == 0:
        return "?"
    return s[0]

def named(kind: str) -> Nat:
    if kind == "one":
        return 1
    if kind != "two":
        return 0
    return 2

def longer(s: str, t: str) -> Eq[len(s) <= len(s + t), True]:
    return linear(size_joined(s, t))

r: list[str] = [shouted("a bé"), initial(""), initial("xyz"), "hello"[1:3], "it's"]
q: tuple[Bool, Bool, Nat, Nat] = (starts("prefix", "pre"), starts("p", "pre"), named("two"), named("six"))
""",
    "raise": """
def pick(kind: Nat, small: Eq[kind < 2, True]) -> Nat:
    if kind == 0:
        return 10
    if kind < 2:
        return 11
    raise ValueError("unknown kind")

r: Nat = pick(1, Refl())
q: Nat = pick(0, Refl())
""",
    "proofs": """
def added(xs: list[Nat]) -> Nat:
    s = 0
    for x in xs:
        s += x
    return s

def added_from(xs: list[Nat], s: Nat) -> Eq[each(lambda x: lambda s: s + x, xs, s), s + sum(xs)]:
    match xs:
        case []:
            return Refl()
        case [x, *rest]:
            return linear(added_from(rest, s + x))

def added_is_sum(xs: list[Nat]) -> Eq[added(xs), sum(xs)]:
    return linear(added_from(xs, 0))

def longer(xs: list[Nat], ys: list[Nat]) -> Eq[len(xs) <= len(xs + ys), True]:
    return linear(length_append(xs, ys))

def same_length(xs: list[Nat]) -> Eq[len([x + 1 for x in xs]), len(xs)]:
    return length_mapped(xs, lambda x: x + 1)

r: Nat = added([1, 2, 3])
q: Nat = 0
""",
}

REFUSED = {
    "in place": ("def g(a: list[Nat]) -> list[Nat]:\n    a += [1]\n    return a\n", "others may share"),
    "index": ("def g(a: list[Nat]) -> Nat:\n    return a[0]\n", "below the length"),
    "late index": ("def g(a: list[Nat]) -> Nat:\n    return a[len(a)]\n", "below the length"),
    "negative": ("def g(a: list[Nat]) -> Nat:\n    return a[-1]\n", "Int"),
    "mixed": ("g: list[Nat] = [1, True]\n", "Bool"),
    "missing case": (
        "def g(a: list[Nat]) -> Nat:\n    match a:\n        case [x, *_]:\n            return x\n",
        "missing|cover",
    ),
    "middle star": (
        "def g(a: list[Nat]) -> Nat:\n    match a:\n        case [*_, x]:\n            return x\n",
        "end of a list pattern",
    ),
    "range as list": ("g: list[Nat] = range(3)\n", "range is not defined"),
    "not a list": ("def g(a: Nat) -> Nat:\n    for x in a:\n        a = x\n    return a\n", "goes over Nat"),
    "append": ("def g(a: list[Nat]) -> list[Nat]:\n    a.append(1)\n    return a\n", "outside the checked"),
    "raise": ("def g(a: Nat) -> Nat:\n    if a == 3:\n        raise ValueError\n    return a\n", "never to be reached"),
    "unpack list": ("def g(a: list[Nat]) -> Nat:\n    x, y = a\n    return x\n", "needs a tuple of 2"),
    "unpack three": (
        "def g(a: tuple[Nat, Nat, Nat]) -> Nat:\n    x, y = a\n    return x\n", "needs a tuple of 2"
    ),
    "nested tuple": ("g: tuple[Nat, tuple[Nat, Nat]] = (1, 2, 3)\n", "tuple3"),
    "tuple pattern": (
        "def g(a: tuple[Nat, Nat]) -> Nat:\n    match a:\n        case (x, y, z):\n            return x\n",
        "tuple of 2",
    ),
    "tuple star": (
        "def g(a: tuple[Nat, Nat]) -> Nat:\n    match a:\n        case (x, *_):\n            return x\n",
        "tuple of 2",
    ),
    "tuple index": ("def g(a: tuple[Nat, Nat]) -> Nat:\n    return a[2]\n", "below that"),
    "zip value": ("g: list[tuple[Nat, Nat]] = zip([1], [2])\n", "zip is not defined"),
    "own enumerate": (
        "def enumerate(a: Nat) -> Nat:\n    return a\n\ndef g(a: list[Nat]) -> Nat:\n"
        "    n = 0\n    for i, x in enumerate(a):\n        n += x\n    return n\n",
        "another meaning",
    ),
    "text": ("from pcc.proof.runtime import text\n\ng: str = text([9])\n", "only the library"),
    "letter": ("def g(a: str) -> str:\n    return a[0]\n", "below the length"),
    "string sum": ("g: str = 'a' + 1\n", "Nat"),
    "star": ("def g(a: Nat) -> Nat:\n    return [*a]\n", "a list is needed"),
    "copy": ("def g(a: Nat) -> Nat:\n    return a[:]\n", "a list is needed"),
    "step": ("def g(a: list[Nat]) -> list[Nat]:\n    return a[::2]\n", "step"),
    "own list": ("def list(a: Nat) -> Nat:\n    return a\n\ng: list[Nat] = []\n", "function"),
    "own len": ("def len(a: Nat) -> Nat:\n    return a\n\ng: Nat = len([])\n", "list"),
    "false sum": (
        "def g(a: list[Nat]) -> Eq[sum(a + [1]), sum(a)]:\n    return linear(total_append(a, [1]))\n",
        "does not prove",
    ),
}


@pytest.mark.parametrize("name", ACCEPTED)
def test_accepts_and_computes(tmp_path, name):
    source = HEAD + ACCEPTED[name]
    session = check(tmp_path, source, header=False)
    space = {}
    exec(compile(source, "<case>", "exec"), space)
    for value in ("r", "q"):
        assert normal_form(session, "sample", value).lower() == str(space[value]).lower()


@pytest.mark.parametrize("name", REFUSED)
def test_refuses(tmp_path, name):
    source, message = REFUSED[name]
    with pytest.raises(CheckError, match=message):
        check(tmp_path, HEAD + "\n" + source, header=False)


class Lists:
    """A random function of two lists of numbers."""

    def __init__(self, seed):
        self.pick = random.Random(seed).choice

    def number(self, names):
        return self.pick((
            *names, *names, "1", "3", f"len({self.pick('ab')})", f"sum({self.pick('ab')})",
            f"({self.pick(names or ['2'])} + 1)", f"{self.pick(names or ['5'])} % 3",
        ))

    def list(self, names, depth=2):
        inner = (lambda: self.list(names, depth - 1)) if depth else (lambda: self.pick("ab"))
        kind = self.pick(range(7))
        if kind == 0:
            return f"[{self.number(names)}, {self.number(names)}, *{inner()}]"
        if kind == 1:
            return f"({inner()} + {inner()})"
        if kind == 2:
            return f"{inner()}[{self.pick('012')}:]"
        if kind == 3:
            return f"{inner()}[{self.pick('01')}:{self.pick('123')}]"
        if kind == 4:
            return f"[{self.number([*names, 'y'])} for y in {inner()}]"
        if kind == 5:
            return f"[y for y in {inner()} if y {self.pick(('<', '!=', '>='))} {self.number([*names, 'y'])}]"
        return self.pick("ab")

    def text(self, name):
        lines = [f"def {name}(a: list[Nat], b: list[Nat]) -> list[Nat]:", "    n = 0"]
        for index in range(self.pick((1, 2))):
            item = f"x{index}"
            lines += [f"    for {item} in {self.list(['n'])}:", f"        n = {self.number(['n', item])}"]
            if self.pick((0, 1)):
                lines += [f"        if {item} > {self.number(['n'])}:", f"            {self.pick(('break', 'continue', 'n = 0'))}"]
            lines += [f"        {self.pick('ab')} = {self.pick(('b[1:]', f'[{item}, *b[2:]]', f'[{item}]', 'a[:2]'))}"]
        lines += [f"    a = {self.list(['n'])}", f"    return {self.list(['n'])}"]
        return "\n".join(lines) + "\n"


@pytest.mark.parametrize("seed", range(8))
def test_computes_what_python_computes(tmp_path, seed):
    source = HEAD + "".join("\n" + Lists(100 * seed + index).text(f"f{index}") for index in range(4))
    space = {}
    exec(compile(source, "<random>", "exec"), space)
    calls = {
        f"r{index}_{which}": f"f{index}({arguments})"
        for index in range(4)
        for which, arguments in enumerate(("[1, 2, 3], [4, 0]", "[], [2, 5, 1]"))
    }
    expected = {name: eval(call, space) for name, call in calls.items()}
    session = check(
        tmp_path, source + "".join(f"\n{name}: list[Nat] = {call}\n" for name, call in calls.items()), header=False
    )
    for name, value in expected.items():
        assert normal_form(session, "sample", name) == str(value), name
