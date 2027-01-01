"""Python chained comparisons in the bootstrap-safe parser."""
from __future__ import annotations

import subprocess
import textwrap


def test_chained_comparison_uses_python_and_semantics(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "prog.py"
    exe = tmp_path / "prog.out"
    src.write_text(
        textwrap.dedent(
            """
            def main() -> None:
                print(0 <= 0 <= 0)
                print(0 <= 1 <= 0)
                print(0 <= -1 <= 0)
                print(1 <= 1 <= 2)

            if __name__ == "__main__":
                main()
            """
        ).lstrip()
    , encoding="utf-8")
    compile_python(
        str(src),
        str(exe),
        ir_scaffold_mode="on",
        backend="self",
    )
    run = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert run.returncode == 0, run.stderr
    assert run.stdout == "True\nFalse\nFalse\nTrue\n"


PROGRAM = '''\
events = []

def step(x):
    events.append(x)
    return x

def fail():
    raise AssertionError("unexpected comparison")

def compare():
    assert step(1) < step(2) <= step(2) < step(4)
    assert not (0 > step(5) == fail())
    assert (0 < step(6) < 10) and step(7) > 0
    assert 0 < step(8) and step(8) < 10
    print(events)
    print(0 <= step(9) in [9, 10], 0 < step(11) not in [9, 10])

class Result:
    def __init__(self, truth):
        self.truth = truth

    def __bool__(self):
        events.append("truth")
        return self.truth

class Item:
    def __init__(self, answer):
        self.answer = answer

    def __lt__(self, other):
        events.append("test")
        return self.answer

def middle(value):
    events.append("middle")
    return value

def values():
    no = Result(False)
    yes = Result(True)
    first = Item(no)
    second = Item(yes)
    assert (first < middle(second) < fail()) is no
    assert (second < middle(first) < 3) is no
    assert (second < middle(second) < 3) is yes
    assert second is middle(second) is not first
    print(events)

def stopping():
    try:
        return 1 < step(22) < int("not a number") < fail()
    except ValueError:
        return events

def suspended():
    return 0 < (yield "left") < (yield "right")

compare()
events.clear()
values()
events.clear()
print(stopping())
it = suspended()
print(next(it), it.send(1))
try:
    it.send(2)
except StopIteration as done:
    print(done.value)
'''


def test_comparison_chain_survives_worker_transport(tmp_path):
    from pcc.frontends.python import parser, pipeline_ast_wire as wire
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module

    source = "def check(f):\n    return 0 < f() < 9 and 0 < f() and f() < 9\n"
    for module in (parser.parse(source, "checks.py"), parse_and_lift(source, "checks.py", "checks")):
        typed = infer_module(module)
        path = str(tmp_path / "module.ast")
        wire._write_py_ast_wire(path, typed)
        restored = wire._read_py_ast_wire(path)
        from pcc.frontends.python.py_ast import boolean_operands

        body = restored.body[0].body[0].value
        assert body.op == "and"
        chain, first, second = boolean_operands(body)
        assert (chain.op, first.op, second.op) == ("chain", "<", "<")


def test_middle_operands_are_evaluated_once_in_native_code(
    tmp_path, python_program_compiler, pcc_runtime_archive,
):
    import os
    import sys

    src = tmp_path / "comparison.py"
    src.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", "-B", str(src)], check=True, capture_output=True,
                              text=True, timeout=15)
    assert expected.stdout.splitlines()[0] == "[1, 2, 2, 4, 5, 6, 7, 8, 8]"
    exe = tmp_path / ("comparison.exe" if os.name == "nt" else "comparison")
    python_program_compiler(str(src), str(exe), backend="self", runtime_archive=str(pcc_runtime_archive))
    actual = subprocess.run([str(exe)], env=dict(os.environ, PATH=""), capture_output=True, text=True, timeout=15)
    assert actual.returncode == 0, actual.stderr
    assert (actual.stdout, actual.stderr) == (expected.stdout, expected.stderr)


#: Every kind of pair, answers without a truth, operands that go, and where the chain stands.
ANSWERS = '''\
import gc, sys

log = []

class P:
    def __init__(self, v): self.v = v

class Answer:
    def __init__(self, name, truth):
        self.name = name; self.truth = truth
    def __bool__(self):
        log.append("bool " + self.name)
        if self.truth is None:
            raise ValueError("no truth in " + self.name)
        return self.truth
    def __repr__(self): return "<" + self.name + ">"
    def __del__(self): log.append("del " + self.name)

class Item:
    def __init__(self, name, truths):
        self.name = name; self.truths = truths
    def _ask(self, op, other):
        name = self.name + op + getattr(other, "name", repr(other))
        log.append(name)
        truth = self.truths.get(op, True)
        if truth == "raise":
            raise KeyError(name)
        return Answer(name, truth)
    def __lt__(self, other): return self._ask("<", other)
    def __le__(self, other): return self._ask("<=", other)
    def __eq__(self, other): return self._ask("==", other)
    def __ne__(self, other): return self._ask("!=", other)
    def __gt__(self, other): return self._ask(">", other)
    def __ge__(self, other): return self._ask(">=", other)
    def __contains__(self, other):
        log.append("in " + self.name)
        return self.truths.get("in", True)
    def __del__(self): log.append("del " + self.name)

def item(name, **truths):
    log.append("make " + name)
    keys = {"lt": "<", "le": "<=", "eq": "==", "ne": "!=", "gt": ">", "ge": ">=", "has": "in"}
    return Item(name, {keys[k]: v for k, v in truths.items()})

def note(x):
    log.append(("read", x))
    return x

def show(what, f, *args):
    del log[:]
    try:
        answer = f(*args)
        text = repr(answer)
        answer = None
    except Exception as e:
        text = type(e).__name__ + ": " + str(e)
        e = None
    print(what, text, log)

def cond(p, a, b):
    if a <= p.v < b:
        return 1
    return 2
def value(p, a, b): return a <= p.v < b
def names(a, x, b): return a <= x < b
def swapped(a, x, b): return a > x >= b
def literal(x): return 0 <= x < 100
def literal_mid(x, y): return x < 5 < y
def four(a, b, c, d): return a < b < c < d
def same(a, b, c): return a == b == c
def differ(a, b, c): return a != b != c
def mixed(a, b, c): return a < b in c
def isnot(a, b, c): return a is not b is not c
def isin(a, b, c): return a is b in c
def notin(a, b, c): return a not in b != c
def called(a, b, c): return note(a) < note(b) < note(c)
def called_if(a, b, c): return "yes" if note(a) < note(b) < note(c) else "no"
def called_while(a, b, c):
    n = 0
    while note(a) < note(b) + n < note(c):
        n += 1
        if n > 5: break
    return n
def negated(a, b, c): return not (note(a) < note(b) < note(c))
def and_or(a, b, c): return a < b < c and b or a < c < b
def rebinds(a, b, c):
    r = a < (b := b + 1) < (b := b + 1) < c
    return r, b
def loop(xs):
    out = []
    for i in xs:
        i < 2 < i
        out.append(1 <= i <= 3)
    return out
def comp(xs): return [x for x in xs if 1 < x < 5], [1 < x + 1 < 5 for x in xs]
def gen(a, b):
    yield a < (yield "mid") < b
def closure(a, b, c):
    def inner(): return a < b < c
    return inner()

big = 1 << 70
numbers = [0, 1, 2, 3, 99, 100, -1, big, -big, (1 << 62) - 1, 1 << 62, -(1 << 62), -(1 << 62) - 1, True, False, 1.5, float("nan")]
total = 0
for a in numbers:
    row = []
    for x in numbers:
        for b in numbers:
            for f in (names, swapped, same, differ):
                r = f(a, x, b)
                assert type(r) is bool, (f, a, x, b, r)
                total = (total * 3 + r) % 1000003
            r = value(P(x), a, b); q = cond(P(x), a, b)
            assert r is names(a, x, b) and q == (1 if r else 2), (a, x, b)
            r = called(a, x, b)
            total = (total * 3 + r) % 1000003
    del log[:]
print(total)
print([literal(x) for x in numbers], [literal_mid(x, y) for x in (4, 5, 4.5, big) for y in (5, 6, big, 5.5)])
print([four(*q) for q in ((1, 2, 3, 4), (1, 2, 3, 3), (1, 2, 2, 4), (2, 2, 3, 4), (1, 2.5, 3, big))])
show("mixed", mixed, 1, 2, [1, 2]); show("mixed", mixed, 1, 2, (3,)); show("mixed", mixed, 2, 1, None); show("mixed", mixed, 1, 2, 3)
o = object()
show("isnot", isnot, o, None, o); show("isnot", isnot, o, o, None); show("isin", isin, 1, 1, [1]); show("isin", isin, 1, 2, 0)
show("notin", notin, 1, [1], 2); show("notin", notin, 1, [2], 2); show("notin", notin, "a", "bc", "bc")
show("types", names, 1, "a", 2); show("types", names, 1, 2, "a"); show("types", names, 3, 2, "a"); show("types", four, 1, 2, None, 3)
show("called", called, 1, 2, 3); show("called", called, 2, 1, 3); show("called_if", called_if, 1, 2, 3); show("called_if", called_if, 1, 3, 3)
show("while", called_while, 0, 1, 4); show("negated", negated, 1, 2, 3); show("negated", negated, 1, 3, 3)
show("and_or", and_or, 1, 0, 3); show("and_or", and_or, 1, 2, 3); show("rebinds", rebinds, 1, 2, 9); show("rebinds", rebinds, 1, 0, 9)
print(loop(range(5)), comp(list(range(7))), closure(1, 2, 3), closure(1, 2, 2))
g = gen(1, 3); print(next(g), g.send(2)); g = gen(1, 3); print(next(g), g.send(5))
for t in (True, False, None, "raise"):
    for u in (True, False, None, "raise"):
        show((t, u), lambda: item("a", lt=t) < item("b", lt=u) < item("c"))
        show((t, u), lambda: 1 if item("a", lt=t) < item("b", lt=u) < item("c") else 2)
        show((t, u), lambda: not item("a", ge=t) >= item("b", eq=u) == item("c") )
        show((t, u), names, item("a", le=t), item("b", lt=u), item("c"))
        show((t, u), lambda: (item("a", lt=t) < item("b", ne=u) != 3))
def statement(t, u):
    item("a", lt=t) < item("b", lt=u) < item("c")
    log.append("after")
for t in (True, False, None, "raise"):
    for u in (True, False, None): show(("statement", t, u), statement, t, u)
show("contains", lambda: item("a", lt=True) < item("b") in item("c", has=False))
show("contains", lambda: item("a", lt=False) < item("b") in item("c", has=False))
show("contains", lambda: item("a") in item("b", has=False) in item("c", has=True))
x = 7
print(0 < x < 9, 0 < x > 9, 0 < x < 7.5 < 8)
class C:
    k = 3
    ok = 1 < k < 4
    no = 1 < k < 3
print(C.ok, C.no)
def many(n):
    kept = 0
    p = P(0)
    for i in range(n):
        p.v = [i]
        if [i - 1] < p.v < [i + 1]: kept += 1
        ([i - 1] < p.v < [i])
        kept += ([i] <= p.v <= [i]) + (i <= i + 0 <= i)
    return kept
print(many(3000))
'''


def test_chains_answer_as_cpython_does(tmp_path, python_program_compiler, pcc_runtime_archive):
    import sys

    src = tmp_path / "answers.py"
    src.write_text(ANSWERS, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", "-B", str(src)], check=True, capture_output=True,
                              text=True, timeout=60)
    assert "no truth in a<b" in expected.stdout
    python_program_compiler(str(src), str(tmp_path / "answers"), backend="self", runtime_archive=str(pcc_runtime_archive))
    actual = subprocess.run([str(tmp_path / "answers")], capture_output=True, text=True, timeout=60)
    assert actual.returncode == 0, actual.stderr
    assert actual.stdout == expected.stdout


def test_small_ints_of_a_chain_compare_without_a_call(tmp_path):
    from pcc.frontends.python.pipeline import compile_python
    from tests.ir_function_body import function_body

    src = tmp_path / "ordering.py"
    src.write_text("def ordered(low, x, high):\n    return low <= x < high\n", encoding="utf-8")
    compile_python(str(src), str(tmp_path / "ordering.ll"), backend="self", ir_scaffold_mode="on", emit_llvm_only=True)
    body = function_body((tmp_path / "ordering.ll").read_text(encoding="utf-8"), "user_ordering_ordered")
    assert body.count("@py_obj_richcompare(") == 2
    assert body.count("icmp sle i64") == body.count("icmp slt i64") == 1
    # The operands are read where they are: nothing is copied, moved or let go of.
    assert "pcc_gc_root_copy" not in body and "pcc_gc_root_move" not in body and "chain.carry" not in body
