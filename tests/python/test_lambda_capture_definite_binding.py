"""A lambda copies a local that is bound once before any use.

A pcc lambda copies each captured value when it is created; a CPython closure
reads the variable's shared cell when it is called. hoist_boxing boxed every
local a lambda reads, because a copy is exact only when the name is bound at
every creation and never bound again afterwards. A local bound exactly once,
by a top-level assignment of the function body that no earlier statement and
not its own value mentions, has that proof: the assignment runs before every
later statement, a raise inside it leaves the function, and nothing rebinds or
clears the name. Such a local stays an ordinary local, so its value facts (an
IR builder receiver, for example) survive into the lambda body. Every other
shape keeps its cell; test_closure_late_binding executes those.
"""

import subprocess
import sys
import textwrap

import pytest

from pcc.frontends.python.codegen.hoist_boxing import function_boxed_names
from pcc.frontends.python.py_ast import FuncDef
from pcc.frontends.python.py_lift import parse_and_lift


def _boxed(body):
    source = "def probe(source, other):\n" + textwrap.indent(textwrap.dedent(body).strip(), "    ") + "\n"
    module = parse_and_lift(source, "<definite-binding>", "definite_binding")
    function = next(node for node in module.body if isinstance(node, FuncDef))
    return function_boxed_names(function, ())


@pytest.mark.parametrize("body", [
    "value = source.make()\nreturn lambda: value",
    "if source:\n    pass\nvalue = 1\nreturn lambda: value",
    "value = source\nout = []\nfor item in other:\n    out.append(lambda: value)\nreturn out",
    "value, rest = source\nreturn lambda: value",
    "value: int = source\nreturn (lambda: value, lambda: value + 1)",
    "value = source\ndef child():\n    return lambda: value\nreturn child",
])
def test_local_bound_once_before_every_use_is_copied(body):
    assert "value" not in _boxed(body)


@pytest.mark.parametrize("body", [
    # A bare annotation declares the name and leaves it unbound.
    "value: int\nreturn lambda: value",
    # Not bound at every creation.
    "if source:\n    value = 1\nreturn lambda: value",
    "for item in source:\n    value = item\nreturn lambda: value",
    "try:\n    value = source()\nexcept ValueError:\n    pass\nreturn lambda: value",
    "with source as value:\n    pass\nreturn lambda: value",
    # Mentioned before its binding, or by its own value.
    "f = lambda: value\nvalue = 1\nreturn f",
    "value = lambda: value\nreturn value",
    "def child():\n    return value\nvalue = 1\nreturn lambda: value + child()",
    # Bound or cleared again after a lambda exists.
    "value = 1\nf = lambda: value\nvalue = 2\nreturn f",
    "value = 1\nf = lambda: value\ndel value\nreturn f",
    "value = 1\nf = lambda: value\nvalue += 1\nreturn f",
    "value = 1\nf = lambda: value\n[(value := item) for item in source]\nreturn f",
    "value = 1\ntry:\n    pass\nexcept ValueError as value:\n    pass\nreturn lambda: value",
    "value = 1\nf = lambda: value\nfor value in source:\n    pass\nreturn f",
    "value = 1\nf = lambda: value\nimport value\nreturn f",
    "value = 1\nf = lambda: value\ndef value():\n    pass\nreturn f",
])
def test_other_lambda_reads_keep_their_cell(body):
    assert "value" in _boxed(body)


PROGRAM = '''def loop_reads_once(values):
    base = values[0]
    out = []
    for value in values:
        out.append(lambda: base + value)
    return [f() for f in out]


def escaping_copy():
    items = []
    size = lambda: len(items)
    items.append(1)
    items.append(2)
    return size()


def unpacked(pair):
    first, second = pair
    return (lambda: first * 10 + second)()


def annotated(n):
    scale: int = n * 2
    return [(lambda k: k * scale)(k) for k in range(3)]


def generator(n):
    start = n + 1
    yield lambda: start
    yield lambda: start * 2


def nested_reader(n):
    total = n * 3
    def child():
        return (lambda: total + 1)()
    return child()


def main():
    print("loop_reads_once", loop_reads_once([1, 2, 3]))
    print("escaping_copy", escaping_copy())
    print("unpacked", unpacked((4, 2)))
    print("annotated", annotated(5))
    print("generator", [f() for f in generator(6)])
    print("nested_reader", nested_reader(7))


main()
'''

EXPECTED = """loop_reads_once [4, 4, 4]
escaping_copy 2
unpacked 42
annotated [0, 10, 20]
generator [7, 14]
nested_reader 22
"""


def test_copied_lambda_captures_match_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "definite_binding.py"
    source.write_text(PROGRAM, encoding="utf-8")
    reference = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=20)
    assert reference.returncode == 0, reference.stderr
    assert reference.stdout == EXPECTED
    output = tmp_path / "definite_binding"
    python_program_compiler(str(source), str(output), backend="self", runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(output)], capture_output=True, text=True, timeout=20)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert ran.stdout == EXPECTED
