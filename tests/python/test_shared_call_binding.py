"""Fixture-free shared ordinary-call eligibility and owned-IR contracts."""
from __future__ import annotations

from dataclasses import replace
import re

import pytest

from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.type_infer import infer_module


# Keywords in formal order and omitted None/bool/small-int defaults bind
# directly (they bind exactly as the published binder would), and so does a
# str default: the module's literal pool yields the def's own object
# (str_default_cells). Reordered keywords, defaults whose object identity
# belongs to the function (heap int), keyword use of a positional-only formal
# and every TypeError shape stay with the binder.
@pytest.mark.parametrize("signature, arguments, runtime", [
    ("a, b", "1, 2", False),
    ("a, /, b", "1, 2", False),
    ("a=1", "2", False),
    ("a=1", "", False),
    ("a, b", "1, b=2", False),
    ("a, *, b", "1, b=2", False),
    ("a, *, b=2", "1", False),
    ("a='x'", "", False),
    ("a=4611686018427387904", "", True),
    ("a, /, b", "a=1, b=2", True),
    ("a, b", "1", True),
    ("a", "1, 2", True),
    ("a, b", "b=2, a=1", True),
    ("a, /, **extras", "1, a=2", True),
    ("a, *, b", "1, 2", True),
    ("*items", "1, 2", True),
    ("**extras", "", True),
    ("a, b", "*(1, 2)", True),
    ("a, b", "1, **{'b': 2}", True),
])
def test_ordinary_binding_classifier_is_pure(signature, arguments, runtime):
    module = infer_module(parse_and_lift(
        "def target(" + signature + "):\n    pass\ntarget(" + arguments + ")\n",
        "binding.py", "binding",
    ))
    codegen = L1CodeGen(module, ir_scaffold_mode="on")
    # No builder exists. Eligibility must never evaluate a receiver, splat,
    # default, or operand before deciding which complete lowering owns it.
    codegen.builder = None
    fd, call = module.body[0], module.body[1].expr
    assert codegen._ordinary_call_needs_runtime_binding(call, fd) is runtime
    assert codegen.builder is None
    assert not codegen._ordinary_call_needs_runtime_binding(call, replace(fd, manual_pointer_abi=True))
    codegen._runtime_port_module = True
    assert not codegen._ordinary_call_needs_runtime_binding(call, fd)


def _emit(source, target=""):
    module = infer_module(parse_and_lift(source, "binding.py", "binding"))
    codegen = L1CodeGen(module, ir_scaffold_mode="on")
    if target:
        codegen._target_triple = target
    codegen._prefer_native_callable_values = True
    return str(codegen.generate(module))


@pytest.mark.parametrize("annotation,value", [("int", "7"), ("float", "1.25"), ("bool", "True")])
def test_runtime_binding_preserves_return_projection(annotation, value):
    # Reordered keywords keep the call with the runtime's binder, which takes
    # the slots of the values.
    text = _emit("def target(x: " + annotation + ", y: int = 0) -> " + annotation + ":\n"
                 "    return x\ndef probe():\n    return target(y=0, x=" + value + ")\n")
    body = re.search(r"^define [^\n]*@user_binding_probe\([^\n]*\).*?^}", text, re.M | re.S)
    assert body is not None
    assert len(re.findall(r"\bcall [^\n]*@py_obj_call_keywords_borrowed_roots\(", body.group(0))) == 1
    assert not re.search(r"\bcall [^\n]*@py_(?:dict|list|tuple)_", body.group(0))
    assert not re.search(r"\bcall [^\n]*@user_binding_target\(", body.group(0))
    assert "@pcc_gc_foreign_lease_acquire(" not in body.group(0)


def _function(text, symbol="user_binding_probe"):
    body = re.search(r"^define [^\n]*@" + symbol + r"\([^\n]*\).*?^}", text, re.M | re.S)
    assert body is not None, symbol
    return body.group(0)


def test_exact_positional_call_keeps_proven_direct_abi():
    body = _function(_emit("def target(value):\n    return value\ndef probe():\n    return target(7)\n"))
    assert len(re.findall(r"\bcall [^\n]*@user_binding_target\(", body)) == 1
    assert not re.search(r"\bcall [^\n]*@py_obj_call_slots\(", body)


@pytest.mark.parametrize("kind,formal,receiver", [
    ("staticmethod", "value", "Holder"),
    ("classmethod", "cls, value", "Holder"),
    ("", "self, value", "receiver"),
    ("", "self, value", "Holder"),
])
def test_method_descriptor_routes_keep_original_call(kind, formal, receiver):
    decorator = "    @" + kind + "\n" if kind else ""
    # Reordered keywords need the signature binder, which binds the
    # descriptor through a runtime getattr of the original receiver.
    args = "extra=0, value=7"
    if not kind and receiver == "Holder":
        args = "receiver, extra=0, value=7"
    source = ("class Holder:\n" + decorator + "    def target(" + formal + ", extra=0):\n"
              "        return value\nreceiver = Holder()\ndef probe():\n"
              "    return " + receiver + ".target(" + args + ")\n")
    body = _function(_emit(source))

    def calls(name):
        return len(re.findall(r"\bcall [^\n]*@" + name + r"\(", body))

    assert calls("py_obj_call_keywords_borrowed_roots") == 1
    if not kind and receiver == "receiver":
        # An instance's method called with keywords is loaded from the
        # receiver (py_obj_load_method) instead of bound.
        assert (calls("py_obj_load_method"), calls("py_obj_getattr")) == (1, 0)
    else:
        assert (calls("py_obj_load_method"), calls("py_obj_getattr")) == (0, 1)
    assert not calls("user_binding_Holder_target")


def test_method_operand_publishes_before_outer_keyword_merge():
    body = _function(_emit("""class Holder:
    def make(self):
        return {'value': 7}
receiver = Holder()
def target(value):
    return value
def probe():
    return target(**receiver.make())
"""))
    # The method call publishes its result into the operand slot at the
    # return instruction (the direct method ABI does it, as the bound call
    # did), then the outer call merges it as keywords and calls target.
    invocations = list(re.finditer(r"\bcall [^\n]*@py_obj_call_slots\(", body))
    merges = list(re.finditer(r"\bcall [^\n]*@py_call_merge_kwargs_for_call\(", body))
    makes = list(re.finditer(
        r"(%[\w.]+) = call [^\n]*@user_binding_Holder_make\([^\n]*\n\s*store ptr \1, ptr %", body,
    ))
    assert len(invocations) == 1
    assert len(merges) == 1
    assert len(makes) == 1
    assert makes[0].start() < merges[0].start() < invocations[0].start()


def test_imported_operand_publishes_once_before_keyword_merge(tmp_path):
    from pcc.frontends.python.pipeline_context import build_closed_world_context

    provider = tmp_path / "producer.py"
    entry = tmp_path / "binding.py"
    provider.write_text("def make():\n    return {'value': 7}\ndef target(value):\n    return value\n")
    entry.write_text("import producer\ndef probe():\n    return producer.target(**producer.make())\n")
    modules, exports, _ = build_closed_world_context([str(provider), str(entry)], ["producer", "binding"])
    emitted = {}
    for module in modules:
        typed = infer_module(module, external_exports={key: value for key, value in exports.items() if key != module.name})
        codegen = L1CodeGen(typed, ir_scaffold_mode="on")
        codegen._prefer_native_callable_values = True
        codegen._native_module_exports = exports
        emitted[module.name] = str(codegen.generate(typed))
    body = _function(emitted["binding"])
    # make() has no arguments and takes the tuple-free entry.
    invocations = list(re.finditer(r"\bcall [^\n]*@py_obj_call_(?:value_roots|slots)\(", body))
    merges = list(re.finditer(r"\bcall [^\n]*@py_call_merge_kwargs_for_call\(", body))
    assert len(invocations) == 2
    assert len(merges) == 1
    assert invocations[0].start() < merges[0].start() < invocations[1].start()
    assert len(re.findall(r"\bcall [^\n]*@py_module_attr_get(?:_site_indexed)?\(", body)) == 2
    assert not re.search(r"\bcall [^\n]*@user_producer_(?:make|target)\(", body)


def _provider_module_ir(source):
    module = infer_module(parse_and_lift(source, "provider.py", "provider"))
    codegen = L1CodeGen(module, ir_scaffold_mode="on")
    codegen._skip_program_main = True
    return str(codegen.generate(module))


def _encoded_cstring(value):
    return 'c"' + "".join("\\" + format(byte, "02X") for byte in value.encode() + b"\0") + '"'


def test_function_metadata_uses_defining_namespace_and_rooted_setters():
    # An evaluated default keeps the inline construction route.
    source = (
        "def default():\n    return 3\n"
        "def target(value=default()):\n    return value\npublished = target\n"
    )
    text = _provider_module_ir(source)
    for value in ("provider", "target"):
        assert _encoded_cstring(value) in text, value
    # The slot producer owns immediate publication, including partial results
    # on failure. Metadata must receive that same authoritative output slot.
    constructor = re.search(
        r"call [^\n]*@py_func_new_signature_slots\([^\n]*, ptr (%[^ ,\n]+)\)", text,
    )
    assert constructor is not None
    aliases = dict(re.findall(r"(%[^ ]+) = bitcast ptr (%[^ ]+) to ptr", text))
    def resolve(value):
        while value in aliases:
            value = aliases[value]
        return value
    calls = re.findall(r"call [^\n]*@py_func_init_metadata_slots\(([^\n]*)\)", text)
    assert calls
    first_argument = calls[0].split(",", 1)[0].split()[-1]
    assert resolve(first_argument) == resolve(constructor.group(1))
    # One collector: no address lease is taken (item 2 (d)).
    assert not re.search(r'\bcall\b[^\n]*@pcc_gc_foreign_lease_acquire\(', text)


def test_static_definition_metadata_uses_defining_namespace():
    # A static definition passes its code descriptor to the one runtime
    # constructor, which initializes metadata on its own output slot. The
    # descriptor begins with the defining module, the name and the qualname.
    text = _provider_module_ir("def target(value):\n    return value\npublished = target\n")
    call = re.search(r"call [^\n]*@py_func_new_static_def\(([^\n]*)\)", text)
    assert call is not None
    descriptor = re.search(r"ptr bitcast \(ptr (@\.pcc\.code\.[^ ]+) to ptr\)", call.group(1))
    assert descriptor is not None, call.group(1)

    def definition(symbol):
        return re.search(r"(?m)^" + re.escape(symbol) + r" = [^\n]+", text).group(0)

    fields = re.findall(r"ptr (@[^ ,\]]+)", definition(descriptor.group(1)))
    for symbol, value in zip(fields[:3], ("provider", "target", "target"), strict=True):
        assert _encoded_cstring(value) in definition(symbol), symbol


def test_shared_call_method_registry_matches_live_signatures():
    from inspect import Parameter, signature
    from pcc.frontends.python.codegen.host_contract import L1_CODEGEN_HOST_METHODS
    from pcc.frontends.python.codegen._l1_codegen_static_methods import L1_CODEGEN_STATIC_METHODS
    from pcc.frontends.python.codegen.layer1_support import _default_native_module_exports

    static = {entry["name"]: entry for entry in L1_CODEGEN_STATIC_METHODS}
    exports = _default_native_module_exports("pcc.frontends.python.codegen.layer1")
    native = {entry["name"]: entry for entry in exports["pcc.frontends.python.codegen.layer1"]["L1CodeGen"]["methods"]}
    for name in ("_ordinary_call_needs_runtime_binding", "_slot_call_published_module_ref",
                 "_emit_slot_call_module_value", "_emit_runtime_bound_user_call",
                 "_native_class_method_def", "_func_c_abi_export_symbol",
                 "_finish_native_callable_metadata", "_emit_rooted_native_callable",
                 "_emit_native_func_default_root", "_emit_slot_call_object",
                 "_emit_slot_call_kwargs_object", "_emit_slot_call_conditional"):
        assert name in L1_CODEGEN_HOST_METHODS
        assert static[name] == native[name]
        expected = []
        keyword_marker = False
        for parameter in signature(getattr(L1CodeGen, name)).parameters.values():
            # inspect.signature has no synthetic bare-star parameter; the
            # native call schema encodes that boundary explicitly. As in a
            # source FuncDef, the parameters after it are kw_only, so a
            # direct call never binds them by position.
            if parameter.kind is Parameter.KEYWORD_ONLY and not keyword_marker:
                expected.append(("", "kw_only", False))
                keyword_marker = True
            kind = ("*args" if parameter.kind is Parameter.VAR_POSITIONAL else
                    "**kwargs" if parameter.kind is Parameter.VAR_KEYWORD else
                    "kw_only" if parameter.kind is Parameter.KEYWORD_ONLY else "pos")
            expected.append((parameter.name, kind, parameter.default is not Parameter.empty))
        actual = [(item["name"], item["kind"], item["has_default"]) for item in static[name]["call_sig"]]
        assert actual == expected, name


# The tuple default keeps target() with the signature binder, whose slot-call
# operand path owns the conditional branch result.
CONDITIONAL_PROGRAM = """events = []
def choose(flag):
    events.append('condition')
    return flag
def left(value):
    events.append('left')
    return value
def right(value):
    events.append('right')
    return value
def target(value, tag=('binder',)):
    events.append('body')
    return value
def probe(flag, first, second):
    return target(value=left(first) if choose(flag) else right(second))
def main():
    first = [1]
    second = [2]
    assert probe(True, first, second) is first
    assert events == ['condition', 'left', 'body']
    events.clear()
    assert probe(False, first, second) is second
    assert events == ['condition', 'right', 'body']
    print('CONDITIONAL_BINDING_OK')
main()
"""


def test_conditional_operand_reference(capsys):
    exec(compile(CONDITIONAL_PROGRAM, "conditional_binding.py", "exec"), {})
    assert capsys.readouterr().out == "CONDITIONAL_BINDING_OK\n"


def test_conditional_operand_moves_selected_branch_owner():
    body = _function(_emit(CONDITIONAL_PROGRAM))
    for name in ("choose", "left", "right"):
        assert len(re.findall(r"\bcall [^\n]*@user_binding_" + name + r"\(", body)) == 1
    assert body.index("@user_binding_choose(") < body.index("@user_binding_left(")
    assert len(re.findall(r"%call.slot.if.move[^\n]*= call [^\n]*@pcc_gc_root_move\(", body)) == 2
    assert re.search(r"br i1 [^\n]*label %call.slot.if.true[^\n]*label %call.slot.if.false", body)
    assert not re.search(r"phi ptr[^\n]*call.slot.if", body)


@pytest.mark.parametrize("count,direct_calls", (("count if status == TLS_OK else 0", 0), ("count", 1)))
@pytest.mark.parametrize("server_name", ("''", "('',)"))
def test_conditional_keyword_original_tls_shape_owned_ir(server_name, count, direct_calls):
    text = _emit("""TLS_OK = 0
class Adapter:
    def _result(self, status: int, request: int, count: int = 0, server_name=""" + server_name + """):
        return count
    def read(self, status: int, request: int, count: int):
        return self._result(status, request, count=""" + count + """)
""")
    body = _function(text, "user_binding_Adapter_read")
    # The ordinary call serves a self that is no Adapter. A conditional
    # argument is not lowered twice, and only the str default binds directly
    # as the def's own pooled object: the others have no direct call beside it.
    assert len(re.findall(r"\bcall [^\n]*@py_obj_call_keywords_borrowed_roots\(", body)) == 1
    if server_name != "''":
        direct_calls = 0
    assert len(re.findall(r"\bcall [^\n]*@user_binding_Adapter__result\(", body)) == direct_calls
    moves = len(re.findall(r"%call.slot.if.move[^\n]*= call [^\n]*@pcc_gc_root_move\(", body))
    assert moves == (2 if "if" in count else 0)


@pytest.mark.parametrize("kind", ("staticmethod", "classmethod", "property"))
def test_descriptor_constructor_result_reaches_owned_boundaries(kind):
    from tests.owned_ir_validation import verify_ir_text
    from tests.python.test_slot_call_subscript_producers import (
        _assert_immediate_publication,
    )

    source = """def accessor(value):
    return value
def take(*, value, **extras):
    return value
class Holder:
    value = CONSTRUCTOR(accessor)
def make():
    return CONSTRUCTOR(accessor)
def probe():
    value = take(value=CONSTRUCTOR(accessor))
    values = [CONSTRUCTOR(accessor)]
    def defaulted(value=CONSTRUCTOR(accessor)):
        return value
    return value, values, defaulted()
""".replace("CONSTRUCTOR", kind)
    text = _emit(source)
    verify_ir_text(text)
    _assert_immediate_publication(text, "py_" + kind + "_new")
