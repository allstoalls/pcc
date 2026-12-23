"""Standalone lifter transforms bind their real native object-pointer ABI."""
from __future__ import annotations

import ast
from pathlib import Path
import re

import pytest

from pcc.frontends.python.codegen.layer1_support import _default_native_module_exports
from pcc.frontends.python.py_lift import parse_and_lift


pytestmark = pytest.mark.xdist_group("py-lift-helper-exports")
ROOT = Path(__file__).resolve().parents[2]
MODULE = "pcc.frontends.python.py_lift"
PROVIDERS = (
    ("freestanding_constants", "fold_module_int_constants", ("module",)),
    # TypedDict class statements bound as typing forms (typeddict_classes.py).
    ("typeddict_classes", "lower_typeddict_classes", ("module",)),
    ("namedtuple_classes", "lower_namedtuple_classes", ("module",)),
    ("rebound_definitions", "lower_rebound_definitions", ("module",)),
    ("dataclass_bodies", "annotation_marker", ("node", "imports")),
    ("dataclass_bodies", "annotation_texts", ("class_name", "body", "imports", "lifter", "classes")),
    ("async_generators", "lower_async_generators", ("module", "filename")),
    ("builtin_function_values", "inject_builtin_function_values", ("module",)),
    ("class_body_statements", "lower_class_body_statements", ("class_name", "body", "in_function")),
    ("class_body_statements", "refuse_conditional_fields", ("body",)),
    ("method_decorators", "split_general_method_decorators", ("body",)),
    ("method_decorators", "drop_superseded_overloads", ("body", "overload_names", "typing_aliases")),
    # The scopes assignment expressions bind in (assignment_expressions.py).
    ("assignment_expressions", "bind_generator_walruses", ("args", "body", "names")),
    ("assignment_expressions", "walrus_declarations", ("span", "names", "global_names")),
    ("assignment_expressions", "spell_lambda_locals", ("params", "body")),
    # Private-name mangling of class bodies (3b36fd736) is a lifter transform too.
    ("private_names", "mangle_class_body", ("class_name", "body")),
    # Function __annotations__ reads (function_annotations.py).
    ("function_annotations", "add_function_annotation_accessors", ("module", "candidates")),
)


@pytest.mark.parametrize("owner,name,parameters", PROVIDERS)
def test_helper_exports_match_real_pointer_signature(owner, name, parameters):
    module_name = "pcc.frontends.python." + owner
    provider = ROOT / (module_name.replace(".", "/") + ".py")
    definition = next(
        node for node in ast.parse(provider.read_text(encoding="utf-8")).body
        if isinstance(node, ast.FunctionDef) and node.name == name
    )
    assert tuple(arg.arg for arg in definition.args.args) == parameters
    assert not definition.args.posonlyargs
    assert not definition.args.kwonlyargs
    assert not definition.args.defaults
    assert definition.args.vararg is None and definition.args.kwarg is None
    # Module is an ordinary object class, not a scalar/void/valueclass ABI.
    # Unannotated parameters and returns also use the object-pointer lane.
    annotations = [arg.annotation for arg in definition.args.args]
    annotations.append(definition.returns)
    assert all(annotation is None or ast.unparse(annotation) == "Module"
               for annotation in annotations)
    info = _default_native_module_exports(MODULE)[module_name][name]
    assert info["kind"] == "function"
    assert info["return_ty"] == ("dyn",)
    assert info["param_types"] == (("dyn",),) * len(parameters)
    assert info["call_sig"] == tuple(
        {"name": parameter, "kind": "pos", "annotation": ("dyn",),
         "default": None, "has_default": False}
        for parameter in parameters
    )
    assert info["box_int_abi"] is False
    # A provider declaration does not opt arbitrary consumers into the table.
    assert _default_native_module_exports(module_name) is None


def test_standalone_lifter_calls_its_helpers_without_cpython(tmp_path):
    # The one-module library compile self-hosting uses for py_lift. A bare
    # non-strict L1CodeGen is the libpython route: it wraps module function
    # values such as ``_FIELD_DISCOVERY_PARSE_AND_LIFT = parse_and_lift``
    # with ``py_cpy_wrap_pcc_3arg``, which the library compile builds as
    # native function objects.
    from pcc.frontends.python.pipeline import compile_python

    source_path = ROOT / "pcc/frontends/python/py_lift.py"
    output = tmp_path / "py_lift.ll"
    compile_python(str(source_path), str(output), emit_llvm_only=True, python_library=True)
    text = output.read_text(encoding="utf-8")
    for owner, name, parameters in PROVIDERS:
        symbol = "user_pcc_frontends_python_" + owner + "_" + name
        calls = re.findall(r"call ptr[^\n]*@" + re.escape(symbol) + r"\(([^\n]*)\)", text)
        assert calls, symbol
        assert all(len(arguments.split(",")) == len(parameters) for arguments in calls)
        assert all(all(argument.strip().startswith("ptr ") for argument in arguments.split(","))
                   for arguments in calls)
        assert "cpy.mod.pcc.frontends.python." + owner not in text
        assert "cpy.attr." + name not in text
    fallbacks = [line for line in text.splitlines() if re.search(r"\bcall [^\n]*@py_cpy_", line)]
    assert fallbacks == []
    assert "strict.nolib.stub" not in text


def test_builtin_value_injection_preserves_raw_module_boundary():
    ordinary = parse_and_lift("def f():\n    return len\n", "<ordinary>", "ordinary")
    names = [getattr(node, "name", "") for node in ordinary.body]
    assert "__pcc_builtin_value_len" in names
    for marker in ("__pcc_freestanding__", "__pcc_runtime_port__"):
        raw = parse_and_lift(marker + " = True\ndef f():\n    return len\n", "<raw>", "raw")
        assert not any(getattr(node, "name", "").startswith("__pcc_builtin_")
                       for node in raw.body)
