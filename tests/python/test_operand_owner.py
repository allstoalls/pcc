"""A call keeps its operands while the names they were read from change.

A call borrows its object operands from the bindings that hold them. The
callee can rebind a module global, and an assignment expression in a later
operand can rebind a local, so the call must own what it read there. Each
program does both, prints when an object dies, and must agree with CPython. A
module that also declares foreign functions follows its own rules for names
that may hold raw addresses, so every program runs in both kinds of module. An
index that raises must also give back the object that it was meant for.
"""

from __future__ import annotations

import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python

FOREIGN = '''from pcc.extern import extern, c_int64
telemetry = extern("pcc_gc_telemetry", (c_int64,), c_int64)
'''

COMMON = '''
class Filler:
    def __init__(self, label):
        self.label = label


def fill(count=60):
    keep = []
    for i in range(count):
        keep.append([i, str(i), Filler(i)])
    return len(keep)


def rebind(value):
    global G
    G = value
    fill()
    return 1


class Token:
    def __init__(self, label):
        self.label = label

    def __del__(self):
        print("del", self.label)

    def drop(self, more=2, *rest, last=3):
        rebind(None)
        return self.label + str(more) + str(last)

    @classmethod
    def of_class(cls, token):
        rebind(None)
        return token.label

    @staticmethod
    def of_static(token):
        rebind(None)
        return token.label

    def meet(self, other, last=None):
        fill()
        return self.label + other.label

    def __call__(self, value):
        rebind(None)
        return self.label + str(value)

    def __len__(self):
        rebind(None)
        return len(self.label)

    def __str__(self):
        rebind(None)
        return "<" + self.label + ">"

    def __getitem__(self, index):
        rebind(None)
        return self.label + str(index)

    @property
    def name(self):
        rebind(None)
        return self.label


def unknown(value):
    return value


def drop(token, *rest, **named):
    rebind(None)
    return token.label


def pair(first, second, third=None):
    fill()
    return first.label + second.label


'''

GLOBAL_ARGUMENTS = '''
G = MAKE(Token("a"))
print(drop(G))
G = MAKE(Token("b"))
print(drop(G, 1, 2, key=3))
G = MAKE(Token("c"))
print(drop(*[G]))
G = MAKE(Token("d"))
print(Token.of_class(G))
G = MAKE(Token("e"))
print(Token.of_static(G))
G = MAKE(Token("f"))
print(drop(G or 3))
G = MAKE(Token("g"))
print(drop(1 and G))
G = MAKE(Token("h"))
print(drop(G if G is not None else 3))
shorten = lambda token: (rebind(None), token.label)
G = MAKE(Token("i"))
print(shorten(G))
G = MAKE(Token("j"))
print(pair(G, Token("k"), rebind(None)))
'''

GLOBAL_RECEIVERS = '''
G = MAKE(Token("a"))
print(G.drop())
G = MAKE(Token("b"))
print(G.drop(1, 2, last=5))
G = MAKE(Token("c"))
print(G.drop(rebind(None)))
G = MAKE(Token("d"))
print(G.drop(**{"last": 4}))
G = MAKE(Token("e"))
print(G(1))
G = MAKE(Token("f"))
print(len(G))
G = MAKE(Token("g"))
print(G)
G = MAKE(Token("h"))
print(str(G))
G = MAKE(Token("i"))
print(G[7])
G = MAKE(Token("j"))
print(G.name)
'''

ASSIGNMENT_EXPRESSIONS = '''
def argument(a):
    return pair(a, (a := Token("a2")), a) + a.label


def keyword(a):
    return pair(a, second=(a := Token("b2")))


def receiver(a):
    return a.meet((a := Token("c2"))) + a.label


def constructed(a):
    return unknown(a).meet(a, (a := None)) + str(a)


def shared():
    x = Token("d1")
    (y := x)
    x = None
    fill()
    return y.label


def replaced(again):
    x = Token("e1")
    (y := x)
    x = None
    fill()
    if again:
        (y := Token("e2"))
        fill()
    return y.label


def kept():
    x = Token("f1")
    (x := x)
    fill()
    return x.label


def looped():
    x = Token("g0")
    count = 0
    while (y := x) and count < 3:
        x = Token("g" + str(count + 1))
        fill(9)
        count += 1
    return y.label


print(argument(Token("a1")))
print(keyword(Token("b1")))
print(receiver(Token("c1")))
print(constructed(Token("c3")))
print(shared())
print(replaced(False), replaced(True))
print(kept())
print(looped())
'''

FAILING_INDEX = '''
def fail(kind):
    rebind(None)
    raise ValueError(kind)


def attempt(label, action):
    try:
        print(label, action())
    except (ValueError, IndexError, KeyError, TypeError) as error:
        print(label, type(error).__name__, error)


def temporary(label):
    return Token(label)


def holder(label):
    return [Token(label)]


def table(label):
    return {"key": Token(label)}


def global_index():
    return G[fail("a")]


def temporary_index():
    return temporary("b")[fail("b")]


def list_index():
    return holder("c")[fail("c")]


def list_range():
    return holder("d")[3]


def dict_index():
    return table("e")[fail("e")]


def dict_missing():
    return table("f")["none"]


G = MAKE(Token("a"))
attempt("global", global_index)
attempt("temporary", temporary_index)
attempt("list", list_index)
attempt("range", list_range)
attempt("dict", dict_index)
attempt("missing", dict_missing)
G = MAKE(Token("g"))
attempt("found", lambda: G[len("four")])
'''

# An int annotation admits a subclass, whose arithmetic is user code.
OWN_ARITHMETIC = '''
class Step(int):
    def __add__(self, other):
        global ITEMS
        ITEMS = []
        rebind(None)
        return 0


def item(step: int):
    return ITEMS[step + 1].label


def argument(step: int):
    return drop(G, step + 1)


def subscript(step: int):
    return G[step + 1]


ITEMS = [Token("a")]
G = MAKE(Token("b"))
print(item(Step(5)))
G = MAKE(Token("c"))
print(argument(Step(5)))
G = MAKE(Token("d"))
print(subscript(Step(5)))
'''

PROGRAMS = {
    "own-arithmetic": OWN_ARITHMETIC.replace("MAKE(", "("),
    "failing-index": FAILING_INDEX.replace("MAKE(", "unknown("),
    "arguments-typed": GLOBAL_ARGUMENTS.replace("MAKE(", "("),
    "arguments-unknown": GLOBAL_ARGUMENTS.replace("MAKE(", "unknown("),
    "receivers-typed": GLOBAL_RECEIVERS.replace("MAKE(", "("),
    "receivers-unknown": GLOBAL_RECEIVERS.replace("MAKE(", "unknown("),
    "assignment-expressions": ASSIGNMENT_EXPRESSIONS,
}


def _moments(output):
    """The lines, with the objects that die at the same moment in one order.

    Two objects that a call or a function held die together when it ends. The
    language does not say which goes first.
    """
    lines, dying = [], []
    for line in output.splitlines():
        if line.startswith("del "):
            dying.append(line)
        else:
            lines += sorted(dying) + [line]
            dying = []
    return lines + sorted(dying)


@pytest.mark.pcc_gate(platforms=("darwin", "linux"))
@pytest.mark.parametrize("foreign", (False, True), ids=("plain", "foreign"))
@pytest.mark.parametrize("name", sorted(PROGRAMS))
def test_operands_outlive_their_bindings(tmp_path, name, foreign):
    text = COMMON + PROGRAMS[name] + 'print("end")\n'
    reference = subprocess.run([sys.executable, "-c", text], capture_output=True, text=True, timeout=60)
    assert reference.returncode == 0, reference.stderr
    source = tmp_path / "operands.py"
    source.write_text((FOREIGN if foreign else "") + text)
    program = tmp_path / "operands"
    compile_python(str(source), str(program), backend="self")
    result = subprocess.run([str(program)], capture_output=True, text=True, timeout=60)
    assert (result.returncode, result.stderr) == (0, ""), result.stdout
    assert _moments(result.stdout) == _moments(reference.stdout)
