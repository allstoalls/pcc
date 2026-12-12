"""Instance fields bound by tuple unpacking take their own element's type.

Python Language Reference 7.2 (assignment statements): assigning to a target
list binds each target to the corresponding item of the iterable, left to
right, so ``self.a, self.b = [], {}`` binds ``self.a`` to the list and
``self.b`` to the dict. pcc infers an instance field's type from its
class's assignments. When the value is a literal tuple or list of the same
length without starred items, each target pairs with its own element;
otherwise an element's value is unknown, never the whole tuple. Typing
both fields as the tuple made ``self.b.append`` a CPython bridge call that
the strict no-libpython build stubs (the Rust and Java frontends'
``self.traits, ... = [], ...`` and ``self.classes, ... = {}, ...``).
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

PROGRAM = '''class Registry:
    def __init__(self, pair, first):
        self.names, self.index = [], {}
        self.count, (self.label, self.tags) = 0, ("r", [1])
        self.left, self.right = pair
        self.head, self.tail = *first, []

    def add(self, name):
        self.names.append(name)
        self.index[name] = len(self.names)
        self.tags.append(len(name))
        self.tail.append(name)
        self.count += 1
        return self.index[name]

    def describe(self):
        return (self.label, self.count, self.names, self.tags, self.left,
                self.right, self.head, self.tail)


registry = Registry((3, "x"), [7])
print(registry.add("alpha"), registry.add("beta"))
print(registry.describe())
'''


def _strict_ir(source):
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module

    module = infer_module(parse_and_lift(source, "unpacked_fields.py", "unpacked_fields"))
    codegen = L1CodeGen(module, ir_scaffold_mode="on", emit_cpy_main_exitcode=False)
    return str(codegen.generate(module))


def _body(text, suffix):
    match = re.search(r"^define [^\n]*@[\w.]*" + suffix + r"\([^\n]*\).*?^}", text, re.M | re.S)
    assert match is not None, suffix
    return match.group(0)


def test_unpacked_fields_call_their_own_element_methods_natively():
    text = _strict_ir(PROGRAM)
    for method in ("Registry___init__", "Registry_add"):
        body = _body(text, method)
        assert "strict.nolib.stub" not in body, method
        assert not re.search(r"\bcall [^\n]*@py_cpy_", body), method


def test_unpacked_fields_program_matches_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "unpacked_fields.py"
    source.write_text(PROGRAM, encoding="utf-8")
    reference = subprocess.run([sys.executable, str(source)], capture_output=True,
                               text=True, timeout=60)
    assert reference.returncode == 0, reference.stderr
    assert reference.stdout == (
        "1 2\n('r', 2, ['alpha', 'beta'], [1, 5, 4], 3, 'x', 7, ['alpha', 'beta'])\n"
    )
    executable = tmp_path / "unpacked_fields"
    compile_python(str(source), str(executable), ir_scaffold_mode="on", backend="self")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    result = subprocess.run([str(executable)], capture_output=True, text=True,
                            timeout=60, env=environment)
    assert (result.returncode, result.stdout, result.stderr) == (0, reference.stdout, "")
