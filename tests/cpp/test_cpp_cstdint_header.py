"""C++17 std:: aliases share the owned target <stdint.h> identities."""
import hashlib
from pathlib import Path
import subprocess

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp

TARGETS = ("x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu",
           "arm64-apple-darwin", "x86_64-pc-windows-msvc", "x86_64-w64-windows-gnu")
ALIASES = tuple(prefix + str(width) + "_t"
                for prefix in ("int", "uint", "int_least", "uint_least", "int_fast", "uint_fast")
                for width in (8, 16, 32, 64)) + ("intptr_t", "uintptr_t", "intmax_t", "uintmax_t")


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("includes", ("#include <cstdint>\n#include <stdint.h>\n",
                                      "#include <stdint.h>\n#include <cstdint>\n#include <cstdint>\n"))
def test_cstdint_standard_aliases_reuse_exact_global_target_types(target, includes):
    parser = CppParser(target_triple=target)
    parser.parse(preprocess_cpp(includes, target_triple=target))
    standard = parser.scope.names["std"].namespace_scope
    for name in ALIASES:
        assert parser.scope.names[name].kind == "type"
        assert standard.names[name].kind == "type"
        assert standard.names[name].dtype == parser.scope.names[name].dtype
    assert "FILE" not in parser.scope.names and "string" not in standard.names


@pytest.mark.parametrize("target", TARGETS)
def test_cstdint_owned_object_retains_widths_macros_and_overload_resolution(target, monkeypatch):
    source = """
#include <cstdint>
#if UINT64_MAX != 18446744073709551615ULL
#error wrong uint64 macro
#endif
int choose(std::int64_t) { return 42; }
int choose(std::uint64_t) { return 1; }
const int width_sum = int(sizeof(std::int8_t) + sizeof(std::uint16_t) +
                         sizeof(std::uint32_t) + sizeof(std::int64_t) +
                         sizeof(std::uintptr_t));
extern "C" int width_probe(void) { return width_sum; }
extern "C" int overload_probe(void) {
    return choose(std::int64_t(INT64_C(42)));
}
"""
    def forbidden(*args, **kwargs):
        pytest.fail("owned <cstdint> emission tried an external compiler")
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    parser = CppParser(target_triple=target)
    parser.parse(preprocess_cpp(source, target_triple=target))
    assert parser.scope.names["width_sum"].constant_fact.value == 23
    wide = parser.scope.names["int64_t"].dtype
    chosen = next(symbol.c_name for symbol in parser.scope.names["choose"].overloads
                  if symbol.parameters == (wide,))
    evaluator = CEvaluator(target_triple=target, backend="self")
    units = evaluator.compile_translation_units(
        [TranslationUnit("cstdint.cpp", None, source)], use_compile_cache=False,
        use_system_cpp=False, frontend_opt_level=0)
    text = units[0][1]
    assert "width_probe" in text and "overload_probe" in text
    assert "call i32 (i64) @" + chosen + "(" in text
    assert emit_owned_object(text, target)


def test_cstdint_does_not_invent_unrelated_std_types():
    parser = CppParser(target_triple=TARGETS[0])
    with pytest.raises(CppDiagnostic):
        parser.parse(preprocess_cpp("#include <cstdint>\nstd::string value;", target_triple=TARGETS[0]))
