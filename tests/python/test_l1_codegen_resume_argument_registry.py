"""The generator helper's resumable-argument ABI survives native export."""
from __future__ import annotations

from inspect import signature
import re
from types import SimpleNamespace

import pytest

from pcc.frontends.python.codegen.call_resolution_lowering import _statically_bindable_call
from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.codegen.layer1_support import _default_native_module_exports
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.type_infer import infer_module
from tests.python.test_shared_call_binding import _function

_MODULE = "pcc.frontends.python.codegen.layer1"
_SYMBOL = "user_pcc_frontends_python_codegen_layer1_L1CodeGen__emit_generator_yield_value"
_KEYWORDS = (
    "resume_err_target", "resume_args_target", "result_slot", "delegate_slot",
    "source_yield", "yield_layout", "passed_target",
)


def _exported_method(exports):
    for method in exports[_MODULE]["L1CodeGen"]["methods"]:
        if method["name"] == "_emit_generator_yield_value":
            return method
    raise AssertionError("_emit_generator_yield_value is not exported")


def _string_objects(text: str) -> dict[str, str]:
    """Each interned str object global, decoded from its byte array."""
    out = {}
    for match in re.finditer(r'^(@\.pystr\.obj\.\d+) = [^\n]*c"([^"]*)"', text, re.M):
        decoded = re.sub(r"\\([0-9A-Fa-f]{2})", lambda m: chr(int(m.group(1), 16)), match.group(2))
        out[match.group(1)] = decoded.rstrip("\0")
    return out


def test_exported_keyword_only_formals_bind_only_by_keyword():
    real = signature(L1CodeGen._emit_generator_yield_value)
    keyword_only = tuple(
        name for name, parameter in real.parameters.items()
        if parameter.kind is parameter.KEYWORD_ONLY
    )
    assert keyword_only == _KEYWORDS
    entry = _exported_method(_default_native_module_exports(_MODULE))
    kinds = {arg["name"]: arg["kind"] for arg in entry["call_sig"]}
    assert [kinds[name] for name in _KEYWORDS] == ["kw_only"] * len(_KEYWORDS)
    # One runtime parameter per formal; the bare * separator has none.
    assert len(entry["param_types"]) == len(real.parameters)
    formals = [SimpleNamespace(**arg) for arg in entry["call_sig"]]
    assert _statically_bindable_call(
        (None,), tuple((name, None) for name in _KEYWORDS), formals, True,
    )
    # CPython rejects the targets as positional arguments, so a direct call
    # must not bind them that way.
    with pytest.raises(TypeError):
        real.bind(object(), object(), None, object(), None)
    assert not _statically_bindable_call((None, None, None, None), (), formals, True)


def test_annotated_receiver_passes_resume_arguments_to_the_runtime_binder():
    # Bind the real callable as well as compiling the exported caller: an
    # entry existing in the registry is insufficient if its ABI is stale.
    bound = signature(L1CodeGen._emit_generator_yield_value).bind(
        object(), object(), resume_err_target=None,
        resume_args_target=object(), result_slot=None, delegate_slot=None,
        source_yield=False,
    )
    assert "resume_args_target" in bound.arguments
    source = '''from pcc.frontends.python.codegen.layer1 import L1CodeGen
def probe(codegen: L1CodeGen, value, error_target, args_target, output):
    codegen._emit_generator_yield_value(
        value, resume_err_target=error_target,
        resume_args_target=args_target, result_slot=output, delegate_slot=None,
        source_yield=True, yield_layout=None, passed_target=None)
'''
    exports = _default_native_module_exports(_MODULE)
    module = infer_module(parse_and_lift(source, "binding.py", "binding"), external_exports=exports)
    codegen = L1CodeGen(module, ir_scaffold_mode="on")
    codegen._prefer_native_callable_values = True
    codegen._native_module_exports = exports
    text = str(codegen.generate(module))
    body = _function(text)
    # The declaration carries the real helper's runtime parameters.
    declaration = re.search(r"declare [^\n]*@" + _SYMBOL + r"\(([^\n]*)\)", text)
    assert declaration is not None
    assert len(declaration.group(1).split(",")) == 2 + len(_KEYWORDS)
    # A cross-module class annotation is not a runtime type proof: a
    # subclass may override the helper. The call loads the method from the
    # receiver and binds the keywords there.
    assert re.search(r"\bcall [^\n]*@" + _SYMBOL + r"\(", body) is None
    assert "@py_obj_load_method(" in body
    names = _string_objects(text)
    keys = [
        names.get(match.group(1))
        for match in re.finditer(r"store ptr bitcast \(ptr (@\.pystr\.obj\.\d+) to ptr\), ptr ", body)
    ]
    assert keys == list(_KEYWORDS)
    counts = 1 + 256 * len(_KEYWORDS)
    assert re.search(rf"@py_obj_call_keywords_borrowed_roots\([^\n]*, i64 {counts}, ", body)
    assert "@py_dict_new(" not in body
    assert "@py_cpy_" not in body
