"""The operations and comparisons of small ints answer as in CPython.

Each one runs with operands of unknown and of int type, with a literal on
either side, in place, in a field and in a condition; for ints on both sides of
every edge of a small int and of a machine word, and for other objects.
"""
from __future__ import annotations

from tests.python.cpython_comparison import run_both

OPS = {"add": "+", "sub": "-", "mul": "*", "mod": "%", "and": "&", "or": "|", "xor": "^"}
LITERALS = (0, 1, 3, 8, 4611686018427387903, 4611686018427387904)
COMPARES = {"lt": "<", "le": "<=", "gt": ">", "ge": ">=", "eq": "==", "ne": "!="}
PRELUDE = '''
class Own(int):
    def __add__(self, other): return "own add"
    def __radd__(self, other): return "own radd"
    __rmul__ = __rand__ = __rmod__ = __rxor__ = __radd__
    def __lt__(self, other): return "own lt"
    def __eq__(self, other): return "own eq"
    __hash__ = int.__hash__
class Plain(int):
    pass
class Any:
    def __radd__(self, other): return "any radd"
    def __iadd__(self, other): return "any iadd"
    def __gt__(self, other): return "any gt"
def edges():
    found = []
    for n in (0, 1, 2, 3, 7, 1 << 31, 3037000499, 3037000500, 1 << 61, (1 << 62) - 1, 1 << 62, (1 << 62) + 1, 1 << 63, 10 ** 30):
        found += [n, -n]
    return found
OTHERS = [True, False, 1.5, Own(5), Plain(6), Any(), None, "s"]
def shown(f, *values):
    try:
        answer = f(*values)
    except (TypeError, ZeroDivisionError, ValueError, OverflowError, MemoryError) as error:
        return type(error).__name__
    return f"{type(answer).__name__} {answer}"[:60]
class Box:
    pass
'''


MAIN = '''
numbers = edges()
for f in TWO:
    print(f.__name__)
    for a in numbers:
        print(a, *[shown(f, a, b) for b in numbers])
    if not f.__name__.endswith("ints"):
        # A text of 2**62 characters is no test of an operator.
        for a in OTHERS:
            for b in [5, -(1 << 62)] + OTHERS:
                if (a, b) != ("s", "s") or f.__name__[:3] not in ("add", "mod", "mul"):
                    print(shown(f, a, b), shown(f, b, a))
for f in ONE:
    print(f.__name__, *[shown(f, a) for a in numbers])
    if "_t" not in f.__name__:
        print(*[shown(f, a) for a in OTHERS if a != "s" or f.__name__[:3] != "mul"])
'''


def _program():
    lines, two, one = [PRELUDE], [], []

    def add(names, name, body):
        lines.append(body)
        names.append(name)

    for name, op in OPS.items():
        add(two, f"{name}_any", f"def {name}_any(a, b): return a {op} b")
        add(two, f"{name}_ints", f"def {name}_ints(a: int, b: int): return a {op} b")
        add(two, f"{name}_into", f"def {name}_into(a, b):\n    a {op}= b\n    return a")
        add(two, f"{name}_field", f"def {name}_field(a, b):\n    box = Box()\n    box.a = a\n    box.a {op}= b\n    return box.a")
        add(two, f"{name}_nested", f"def {name}_nested(a, b): return (a {op} b) {op} (b {op} a)")
        for i, k in enumerate(LITERALS):
            add(one, f"{name}_r{i}", f"def {name}_r{i}(a): return a {op} {k}")
            add(one, f"{name}_n{i}", f"def {name}_n{i}(a): return a {op} -{k}")
            add(one, f"{name}_l{i}", f"def {name}_l{i}(a): return {k} {op} a")
            add(one, f"{name}_i{i}", f"def {name}_i{i}(a):\n    a {op}= {k}\n    return a")
            add(one, f"{name}_t{i}", f"def {name}_t{i}(a: int): return a {op} {k}")
    for name, op in COMPARES.items():
        add(two, f"{name}_any", f"def {name}_any(a, b): return a {op} b")
        add(two, f"{name}_ints", f"def {name}_ints(a: int, b: int): return a {op} b")
        add(two, f"{name}_if", f"def {name}_if(a, b):\n    if a {op} b: return 'yes'\n    return 'no'")
        for i, k in enumerate(LITERALS):
            add(one, f"{name}_r{i}", f"def {name}_r{i}(a): return a {op} {k}")
            add(one, f"{name}_l{i}", f"def {name}_l{i}(a): return {k} {op} a")
            add(one, f"{name}_w{i}", f"def {name}_w{i}(a):\n    if a {op} -{k}: return 'yes'\n    return 'no'")
    return "\n".join([*lines, "TWO = [%s]" % ", ".join(two), "ONE = [%s]" % ", ".join(one), MAIN])


def test_small_ints_answer_as_in_cpython(tmp_path, pcc_runtime_archive):
    run_both(tmp_path, pcc_runtime_archive, _program())
