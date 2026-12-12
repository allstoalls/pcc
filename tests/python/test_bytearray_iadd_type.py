"""`bytearray += bytes-like` keeps the target a bytearray.

Python Library Reference, "Bytes and Bytearray Operations" and the mutable
sequence operations (``s += t`` extends ``s`` in place): a bytearray
extended with bytes or a bytearray is the same bytearray. Inference keeps
the target's type, so a later ``.append`` in the same loop stays the typed
bytearray operation instead of a dynamic method lookup. A right side of
unknown type keeps the old result: its ``__radd__`` may produce any object.
The C++ frontend's string-literal decoder has this shape.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

PROGRAM = '''def decode(text: str):
    out = bytearray()
    for char in text:
        if char == "|":
            out.append(10)
            continue
        out += char.encode("utf-8")
    out += bytearray(b"!")
    out.append(46)
    return bytes(out)


print(decode("a|\\u00e9|z"))
'''


def _function(source, name):
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module

    module = infer_module(parse_and_lift(source, "bytearray_iadd.py", "bytearray_iadd"))
    codegen = L1CodeGen(module, ir_scaffold_mode="on", emit_cpy_main_exitcode=False)
    text = str(codegen.generate(module))
    match = re.search(r"^define [^\n]*@user_bytearray_iadd_" + name + r"\(.*?^}", text, re.M | re.S)
    assert match is not None, name
    return match.group(0)


def test_bytearray_iadd_of_bytes_keeps_the_typed_append():
    body = _function(PROGRAM, "decode")
    assert body.count("@py_bytearray_append(") == 2
    assert not re.search(r"@\.pyattr\.append\b", body)
    assert "strict.nolib.stub" not in body and "@py_cpy_" not in body


def test_bytearray_iadd_of_an_unknown_value_stays_dynamic():
    source = ("def grow(extra):\n    out = bytearray()\n    out += extra\n"
              "    out.append(1)\n    return out\n")
    body = _function(source, "grow")
    assert re.search(r"@\.pyattr\.append\b", body)


def test_bytearray_iadd_program_matches_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "bytearray_iadd.py"
    source.write_text(PROGRAM, encoding="utf-8")
    reference = subprocess.run([sys.executable, str(source)], capture_output=True,
                               text=True, timeout=60)
    assert reference.returncode == 0, reference.stderr
    assert reference.stdout == "b'a\\n\\xc3\\xa9\\nz!.'\n"
    executable = tmp_path / "bytearray_iadd"
    compile_python(str(source), str(executable), ir_scaffold_mode="on", backend="self")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    result = subprocess.run([str(executable)], capture_output=True, text=True,
                            timeout=60, env=environment)
    assert (result.returncode, result.stdout, result.stderr) == (0, reference.stdout, "")
