"""C++17 [cfenv.syn], [depr.c.headers] and C11 7.6.2 exception flags."""

import os
import shutil
import subprocess

import pytest

from pcc.backend.elf_x86_64 import _object_symbol_sets, parse_relocatable
from pcc.backend.owned_object_emit import emit_owned_object
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from pcc.frontends.cpp import CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.owned_execution import Execution, run_executable


X86 = "x86_64-unknown-linux-gnu"
ARM = "aarch64-unknown-linux-gnu"
MAC = "arm64-apple-darwin"
MASKS = ("FE_INVALID", "FE_DIVBYZERO", "FE_OVERFLOW", "FE_UNDERFLOW",
         "FE_INEXACT", "FE_ALL_EXCEPT")
FUNCTIONS = {"feclearexcept", "feraiseexcept", "fetestexcept"}
PROGRAM = """#include <cfenv>
#include <fenv.h>

int check(int flag) {
    if (std::feclearexcept(FE_ALL_EXCEPT) != 0) return 1;
    if (::feraiseexcept(flag) != 0) return 2;
    if (std::fetestexcept(flag) != flag) return 3;
    if (::feclearexcept(flag) != 0) return 4;
    return ::fetestexcept(flag);
}

int main() {
    if (check(FE_INVALID) != 0) return 11;
    if (check(FE_DIVBYZERO) != 0) return 12;
    if (check(FE_OVERFLOW) != 0) return 13;
    if (check(FE_UNDERFLOW) != 0) return 14;
    if (check(FE_INEXACT) != 0) return 15;
    return 0;
}
"""


@pytest.mark.parametrize("target,values", [
    (X86, (1, 4, 8, 16, 32, 0x3d)),
    (ARM, (1, 2, 4, 8, 16, 0x1f)),
    (MAC, (1, 2, 4, 8, 16, 0x9f)),
])
def test_exception_masks_and_shared_declarations(target, values):
    checks = "".join(f"#if {name} != {value}\n#error {name}\n#endif\n"
                     for name, value in zip(MASKS, values))
    text = preprocess_cpp("#include <fenv.h>\n#include <cfenv>\n" + checks,
                          target_triple=target)
    parser = CppParser(target_triple=target)
    parser.parse(text)
    std = parser.scope.names["std"].namespace_scope
    for name in FUNCTIONS:
        function, = parser.scope.names[name].overloads
        assert std.names[name].overloads[0] is function
        assert function.language_linkage == "C" and function.c_name == name
        assert function.dtype == "int" and function.parameters == ("int",)
        assert not function.defined


@pytest.mark.parametrize("header", ("cfenv", "fenv.h"))
def test_fenv_preserves_header_search_and_rejects_unknown_abi(header):
    source = f"#include <{header}>\n"
    with pytest.raises(RuntimeError, match="header not found"):
        preprocess_cpp(source, cpp_args=["-nostdinc"], target_triple=X86)
    with pytest.raises(RuntimeError, match="floating-point exception masks"):
        preprocess_cpp(source, target_triple="x86_64-pc-windows-msvc")


def compile_program(evaluator):
    return evaluator.compile_translation_units(
        [TranslationUnit("exceptions.cpp", None, PROGRAM)],
        use_system_cpp=False, use_compile_cache=False, frontend_opt_level=0,
    )


@pytest.mark.parametrize("target", (X86, ARM))
def test_exception_operations_require_real_c_symbols(target, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("external tool invoked during C++ object generation")

    monkeypatch.setattr(subprocess, "Popen", forbidden)
    units = compile_program(CEvaluator(target_triple=target, backend="self"))
    obj = parse_relocatable(emit_owned_object(units[0][1], target))
    defined, undefined = _object_symbol_sets(obj)
    assert undefined == FUNCTIONS
    assert not defined.intersection(FUNCTIONS)


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64", "aarch64"))
def test_darwin_exception_flags_match_cpp17_reference(tmp_path, monkeypatch):
    compiler = shutil.which(os.environ.get("PCC_CPP_ORACLE", "clang++"))
    assert compiler, "C++17 reference compiler unavailable"
    source = tmp_path / "exceptions.cpp"
    source.write_text(PROGRAM, encoding="utf-8")
    reference = tmp_path / "reference"
    subprocess.run([compiler, "-std=c++17", "-pedantic-errors", "-fno-builtin",
                    str(source), "-o", str(reference)], check=True, timeout=30)
    owned = tmp_path / "owned"
    with monkeypatch.context() as guard:
        guard.setenv("PATH", str(tmp_path))
        evaluator = CEvaluator(target_triple=MAC, backend="self")
        evaluator.emit_executable(compile_program(evaluator), str(owned))
    assert run_executable(owned) == run_executable(reference) == Execution(0, b"", b"")
