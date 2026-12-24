"""A call through a module outside the compile has no CPython bridge.

The import raises ImportError at run time; no py_cpy_* call is emitted.
"""
from __future__ import annotations

import re

from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.type_infer import infer_module
from tests.owned_ir_validation import verify_ir_text
from tests.python.missing_module_ir import missing_modules


def _emit(source):
    module = infer_module(parse_and_lift(source, "bridge_handoff.py", "bridge_handoff"))
    codegen = L1CodeGen(module, emit_cpy_main_exitcode=False, ir_scaffold_mode="off")
    text = str(codegen.generate(module))
    verify_ir_text(text)
    return text


def _body(text, suffix="probe"):
    match = re.search(r"^define [^\n]*@user_[^\n(]*_" + re.escape(suffix)
                      + r"\([^\n]*\) \{\n(.*?)^\}", text, re.M | re.S)
    assert match is not None
    return match.group(1)


def test_unprovided_import_raises_without_a_bridge(tmp_path):
    text = _emit("""def probe(callback, value):
    from unavailable_compatibility_provider import make
    return callback(make(value))
""")
    (tmp_path / "strict.ll").write_text(text)
    assert missing_modules(text, _body(text)) == ["unavailable_compatibility_provider"]
    assert not re.search(r"\bcall [^\n]*@py_cpy_", text)
