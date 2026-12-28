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
