"""A receiver that inference types as None dispatches through the native object model.

Python Language Reference 6.3.1 (attribute references) and 6.3.4 (calls):
``obj.name(args)`` looks ``name`` up on the object ``obj`` evaluates to at
run time. pcc infers an instance field's type from the assignments its class
makes; a field the class only sets to None can still hold an object that a
function elsewhere installed (``owner.state = Box()``). In a closed
no-libpython build that call is the native slot method call: the method is
looked up on the actual object, and an actual None raises AttributeError
natively. It is neither a CPython fallback nor a strict stub. The C++
frontend's parser has this shape (CppParser.variadic_virtual_obligations).
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

PROGRAM = '''class Box:
    def __init__(self, value):
        self.value = value

    def run(self, extra):
        return self.value + extra


class Owner:
    def __init__(self):
        self.state = None

    def go(self, install):
        self.state = None
        if install:
            attach(self)
        if self.state is not None:
            return self.state.run(2)
        return -1

    def call_none(self):
        self.state = None
        try:
            return self.state.run(2)
        except AttributeError as error:
            return str(error)


def attach(owner):
    owner.state = Box(40)


owner = Owner()
print(owner.go(True))
print(owner.go(False))
print(owner.call_none())
'''


def _strict_ir(source):
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module

    module = infer_module(parse_and_lift(source, "none_receiver.py", "none_receiver"))
    codegen = L1CodeGen(module, ir_scaffold_mode="on", emit_cpy_main_exitcode=False)
    codegen._prefer_native_callable_values = True
    return str(codegen.generate(module))


def _body(text, suffix):
    match = re.search(r"^define [^\n]*@[\w.]*" + suffix + r"\([^\n]*\).*?^}", text, re.M | re.S)
    assert match is not None, suffix
    return match.group(0)


def test_none_typed_field_method_call_is_a_native_slot_call():
    text = _strict_ir(PROGRAM)
    for method in ("Owner_go", "Owner_call_none"):
        body = _body(text, method)
        assert "strict.nolib.stub" not in body, method
        assert not re.search(r"\bcall [^\n]*@py_cpy_", body), method
        assert re.search(r"@py_obj_(?:load_method|getattr)\([^\n]*@\.pyattr\.run\b", body), method
        assert re.search(r"@py_obj_call", body), method


def test_none_typed_field_program_matches_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "none_receiver.py"
    source.write_text(PROGRAM, encoding="utf-8")
    reference = subprocess.run([sys.executable, str(source)], capture_output=True,
                               text=True, timeout=60)
    assert reference.returncode == 0, reference.stderr
    assert reference.stdout == "42\n-1\n'NoneType' object has no attribute 'run'\n"
    executable = tmp_path / "none_receiver"
    compile_python(str(source), str(executable), ir_scaffold_mode="on", backend="self")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    result = subprocess.run([str(executable)], capture_output=True, text=True,
                            timeout=60, env=environment)
    assert (result.returncode, result.stdout, result.stderr) == (0, reference.stdout, "")
