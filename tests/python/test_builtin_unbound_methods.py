"""Unbound methods of the builtin list, set and bytes types.

Python Language Reference 3.2 (the standard type hierarchy: instance
methods) and the Library Reference for set/list: ``set.intersection(a, *b)``
calls the method descriptor of ``set`` with ``a`` as its receiver. The
receiver must be an instance of that type; otherwise CPython raises
TypeError ("descriptor 'intersection' for 'set' objects doesn't apply to a
'list' object"), and with no argument "unbound method set.intersection()
needs an argument". The native runtime gives the builtin type objects these
descriptors for the methods their instances bind; code generation resolves
them on the native type object instead of CPython. The Java frontend's
definite-assignment joins use ``set.intersection(*paths)``. ``hasattr``
answers as ``getattr`` does: it used to skip these descriptors, so
``hasattr(set, "union")`` was False.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

PROGRAM = '''def meet(paths):
    return set.intersection(*paths)


def run(paths, kind, name):
    return getattr(kind, name)(*paths)


print(sorted(meet([{1, 2, 3}, {2, 3}, {3, 2, 9}])))
print(sorted(set.union({1}, {2}, {3})))
print(list.count([3, 1, 3], 3))
values = [1]
list.extend(values, [2, 3])
print(values)
print(sorted(run([{4, 5}, {5}], set, "intersection")))
print([hasattr(kind, name) for kind, name in (
    (set, "union"), (frozenset, "issubset"), (list, "count"), (bytes, "hex"),
    (set, "intersection_update"), (frozenset, "add"), (frozenset, "union"))])
for args in ([[1], {1}], []):
    try:
        meet(args)
    except TypeError as error:
        print("TypeError", error)
'''


def _strict_body(source, name):
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module

    module = infer_module(parse_and_lift(source, "unbound.py", "unbound"))
    codegen = L1CodeGen(module, ir_scaffold_mode="on", emit_cpy_main_exitcode=False)
    text = str(codegen.generate(module))
    match = re.search(r"^define [^\n]*@user_unbound_" + name + r"\(.*?^}", text, re.M | re.S)
    assert match is not None, name
    return match.group(0)


def test_unbound_set_method_resolves_on_the_native_type_object():
    body = _strict_body(PROGRAM, "meet")
    assert "strict.nolib.stub" not in body and "@py_cpy_" not in body
    assert re.search(r"@py_obj_(?:getattr|load_method)\([^\n]*@\.pyattr\.intersection\b", body)


def test_unbound_methods_program_matches_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "unbound.py"
    source.write_text(PROGRAM, encoding="utf-8")
    reference = subprocess.run([sys.executable, str(source)], capture_output=True,
                               text=True, timeout=60)
    assert reference.returncode == 0, reference.stderr
    assert reference.stdout.splitlines()[-2:] == [
        "TypeError descriptor 'intersection' for 'set' objects doesn't apply to a 'list' object",
        "TypeError unbound method set.intersection() needs an argument",
    ]
    executable = tmp_path / "unbound"
    compile_python(str(source), str(executable), ir_scaffold_mode="on", backend="self")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    result = subprocess.run([str(executable)], capture_output=True, text=True,
                            timeout=60, env=environment)
    assert (result.returncode, result.stdout, result.stderr) == (0, reference.stdout, "")
