"""pcc's evaluator, parser of ``ast`` nodes and tokenizer, run by CPython.

They are ordinary Python, so most of their tests need no build. The host has a
``_tokenize`` of its own, which only the import of the parser must not see.
"""
from __future__ import annotations

import _opcode
import importlib.util
import opcode
import sys
import types
import typing
from pathlib import Path

STDLIB = Path(__file__).resolve().parents[2] / "pcc" / "stdlib"


def load(name, modules=None):
    """Run ``pcc/stdlib/<name>.py`` with ``modules`` in place of CPython's."""
    spec = importlib.util.spec_from_file_location(name, STDLIB / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    saved = {other: sys.modules.get(other) for other in modules or {}}
    sys.modules.update(modules or {})
    try:
        spec.loader.exec_module(module)
    finally:
        for other, value in saved.items():
            if value is None:
                sys.modules.pop(other, None)
            else:
                sys.modules[other] = value
    return module


def _type_parameters():
    """What _pcc_type_parameters makes of a compiled program's own classes,
    from CPython's: only a type parameter list gives those their functions."""
    def parameter(kind, name, bound, constraints, default):
        text = ("", "*", "**")[kind] + name
        if bound is not None:
            text += ": bound()"
        elif constraints is not None:
            text += ": (*constraints(),)"
        if default is not None:
            text += " = default()"
        names = {"bound": bound, "constraints": constraints, "default": default}
        exec("def made[" + text + "](): pass", names)
        return names["made"].__type_params__[0]

    def alias(name, parameters, value, module):
        intrinsic = _opcode.get_intrinsic1_descs().index("INTRINSIC_TYPEALIAS")
        steps = (("RESUME", 0), ("CACHE", 0), ("LOAD_FAST", 0), ("LOAD_FAST", 1), ("LOAD_FAST", 2), ("BUILD_TUPLE", 3),
                 ("CALL_INTRINSIC_1", intrinsic), ("RETURN_VALUE", 0))
        make = lambda name, parameters, value: None
        make.__code__ = make.__code__.replace(co_stacksize=3, co_exceptiontable=b"", co_code=b"".join(
            bytes((opcode.opmap[step], argument)) for step, argument in steps))
        # The name of the alias is that of the function's code.
        named = types.FunctionType(
            value.__code__.replace(co_qualname=value.__qualname__), value.__globals__, value.__name__,
            value.__defaults__, value.__closure__)
        named.keep = value  # the evaluator knows it by a weak reference
        return make(name, parameters, named)

    module = types.ModuleType("_pcc_type_parameters")
    module.parameter, module.alias = parameter, alias
    module.generic = lambda parameters: typing.Generic[tuple(
        typing.Unpack[item] if isinstance(item, typing.TypeVarTuple) else item for item in parameters)]
    return module


def _template_objects():
    """CPython's classes for template strings, made as ``_templatelib`` does."""
    from string.templatelib import Interpolation, Template

    def template(strings, interpolations):
        parts = [part for pair in zip(strings, interpolations) for part in pair]
        return Template(*parts, strings[-1])

    module = types.ModuleType("_templatelib")
    module._interpolation, module._template = Interpolation, template
    return module


tokenizer = load("_tokenize")
sys.modules["_pcc_type_parameters"] = _type_parameters()
sys.modules["_templatelib"] = _template_objects()
# CPython has no modules of these names.
for _name in ("_ast_errors", "_ast_parser", "_pcc_annotation_text", "_pcc_incomplete", "_pcc_symbols",
              "_pcc_tree", "_pcc_compile", "_pcc_frames", "_pcc_eval"):
    if _name not in sys.modules:
        sys.modules[_name] = load(_name, {"_tokenize": tokenizer})
parser = sys.modules["_ast_parser"]
evaluator = sys.modules["_pcc_eval"]
frames = sys.modules["_pcc_frames"]
run_compile = evaluator.run_compile
run_eval = evaluator.run_eval
run_exec = evaluator.run_exec
