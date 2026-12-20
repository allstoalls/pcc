"""External definitions survive the native worker's exact JSON boundary."""

import json

import pytest

from pcc.frontends.c.evaluator.c_evaluator import (
    _artifact_to_compiled_unit, _raise_if_duplicate_external_definitions,
)
from pcc.frontends.c.evaluator.native_artifact import (
    REQUEST_SCHEMA, artifact_from_wire, artifact_to_wire, compile_request,
)


def compile_unit(name, source):
    return compile_request({
        "schema": REQUEST_SCHEMA, "unit": {"name": name, "path": None, "source": source},
        "base_dir": None, "use_system_cpp": False, "include_dirs": [], "cpp_args": [],
        "cache_dir": None, "use_compile_cache": False, "frontend_opt_level": 2,
        "backend_sig": None, "target_triple": "x86_64-unknown-linux-gnu",
        "fsanitize": None, "evaluation_entry": None,
    })


def transport(artifact):
    payload = json.loads(json.dumps(artifact_to_wire(artifact)))
    return artifact_from_wire(payload, artifact["unit_name"])


def test_weak_function_yields_to_a_strong_definition_after_transport():
    weak = compile_unit("weak.c", "__attribute__((weak)) int hook(void) {return 2;}")
    strong = compile_unit("strong.c", "int hook(void) {return 42;}")
    assert weak["external_defs"] == [["weak function", "hook", "hook"]]
    assert transport(weak) == weak
    weak_unit = _artifact_to_compiled_unit(transport(weak))
    strong_unit = _artifact_to_compiled_unit(transport(strong))
    _raise_if_duplicate_external_definitions([weak_unit, strong_unit, weak_unit])
    with pytest.raises(ValueError, match="duplicate external function"):
        _raise_if_duplicate_external_definitions([weak_unit, strong_unit, strong_unit])


def test_cpp_inline_function_and_variable_keep_weak_linkage():
    source = """
#include <type_traits>
inline int answer() {return std::is_integral_v<int> ? 42 : 0;}
int entry() {return answer();}
"""
    result = compile_unit("example.cpp", source)
    kinds = {kind for kind, _, _ in result["external_defs"]}
    assert {"function", "weak function", "weak object"} <= kinds
    assert ["weak function", "_Z6answerv", "_Z6answerv"] in result["external_defs"]
    assert "define weak_odr i32 @_Z6answerv(" in result["ir_text"]
    assert transport(result) == result
    second = compile_unit("other.cpp", source.replace("int entry()", "int other()"))
    first_unit = _artifact_to_compiled_unit(transport(result))
    other_unit = _artifact_to_compiled_unit(transport(second))
    _raise_if_duplicate_external_definitions([first_unit, other_unit])
    with pytest.raises(ValueError, match="duplicate external function"):
        _raise_if_duplicate_external_definitions([first_unit, first_unit])


@pytest.mark.parametrize("invalid", [
    ["weak", "hook", "hook"], ["weak object", "x"], ["weak function", 0, "x"],
])
def test_other_linkage_or_malformed_definitions_are_rejected(invalid):
    wire = artifact_to_wire(compile_unit("normal.c", "int hook(void) {return 42;}"))
    wire["external_defs"] = [invalid]
    with pytest.raises(ValueError, match="invalid C external definition"):
        artifact_from_wire(wire, "normal.c")
