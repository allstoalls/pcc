"""N4659 [unique.ptr.single], [unique.ptr.single.modifiers], [over.ref]."""

import platform
import subprocess
import sys

import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from pcc.backend.elf_x86_64 import parse_relocatable, STB_WEAK
from pcc.backend.owned_object_emit import emit_owned_object
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from scripts.verify_nolibpython import check_native_linkage
from tests.cpp.test_cpp_owned_execution import owned_only
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)


TRACKED = """
#include <memory>
#include <memory>
struct Tracked {
    int *log;
    int digit;
    Tracked(int *p, int n) : log(p), digit(n) {}
    ~Tracked() { *log = *log * 10 + digit; }
};
"""
PROGRAMS = {
    "ownership": TRACKED + """
int cpp_test_entry() {
    int log = 0;
    {
        std::unique_ptr<Tracked> first(new Tracked(&log, 3));
        std::unique_ptr<Tracked> second;
        if (second.get() != nullptr || second || !first) return 1;
        second.swap(first);
        if (first.get() != nullptr || first || !second || second->digit != 3) return 2;
        (*second).digit = 4;
        first.reset(second.release());
        if (second.get() != nullptr || second || !first || log != 0) return 3;
        first.reset(new Tracked(&log, 2));
        if (log != 4 || first.get()->digit != 2) return 5;
    }
    return log;
}
""",
    "release": TRACKED + """
int cpp_test_entry() {
    int log = 0;
    Tracked *saved = nullptr;
    {
        std::unique_ptr<Tracked> p(new Tracked(&log, 2));
        saved = p.release();
        p.reset(new Tracked(&log, 4));
        p.reset();
        p.reset();
        if (log != 4 || p.get() != nullptr) return 1;
    }
    if (log != 4) return 2;
    std::default_delete<Tracked> destroy;
    destroy(saved);
    return log;
}
""",
    "scalar": """
#include <memory>
int cpp_test_entry() {
    const std::unique_ptr<int> p(new int(40));
    int *old = p.get();
    *p += 2;
    if (&*p != old) return 1;
    return *old;
}
""",
}


LINUX_TARGETS = {
    "x86_64": "x86_64-unknown-linux-gnu",
    "amd64": "x86_64-unknown-linux-gnu",
    "arm64": "aarch64-unknown-linux-gnu",
    "aarch64": "aarch64-unknown-linux-gnu",
}
HOST_TARGET = LINUX_TARGETS.get(platform.machine().lower()) if sys.platform == "linux" else None


def _linux_owner_binary(name, target, output):
    program = PROGRAMS[name] + "\nint main() { return cpp_test_entry(); }\n"
    evaluator = CEvaluator(target_triple=target, backend="self")
    units = evaluator.compile_translation_units(
        [TranslationUnit("owner.cpp", None, program)], use_compile_cache=False,
        use_system_cpp=False, frontend_opt_level=0,
    )
    evaluator.emit_executable(units, str(output), optimize=False, freestanding_libc=True)
    assert check_native_linkage(output) == []


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if HOST_TARGET else "requires native Linux x86-64 or AArch64")
@pytest.mark.parametrize("name", PROGRAMS)
def test_native_linux_owner_with_default_allocation(name, tmp_path, pcc_runtime_archive, monkeypatch):
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    binary = tmp_path / "owned-cpp"
    _linux_owner_binary(name, HOST_TARGET, binary)
    result = subprocess.run([str(binary)], capture_output=True, timeout=10)
    assert (result.returncode, result.stdout, result.stderr) == (42, b"", b"")


@pytest.mark.parametrize("name", PROGRAMS)
@pytest.mark.parametrize("target", ["x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu"])
def test_single_owner_emits_linux_object(name, target, owned_only):
    evaluator = CEvaluator(target_triple=target, backend="self")
    units = evaluator.compile_translation_units(
        [TranslationUnit("owner.cpp", None, PROGRAMS[name])], use_compile_cache=False,
        use_system_cpp=False, frontend_opt_level=0,
    )
    ir = units[0][1]
    blob = emit_owned_object(ir, target)
    assert blob == emit_owned_object(ir, target)
    symbols = parse_relocatable(blob).symbols
    assert {"_Znwm", "_ZdlPvm"} <= {s.name for s in symbols if not s.section_index}
    assert any(s.binding == STB_WEAK and "unique_ptr" in s.name for s in symbols)


@pytest.mark.parametrize("name", PROGRAMS)
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_single_owner_lifetime(name, tmp_path, monkeypatch):
    source = preprocess_cpp(PROGRAMS[name], target_triple=TARGET, source_name="owner.cpp")
    assert run_owned_cpp([("owner.cpp", source)], tmp_path, monkeypatch) == 42


@pytest.mark.integration
@pytest.mark.parametrize("name", PROGRAMS)
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_lifetime(name, tmp_path):
    assert run_reference_cpp([("owner.cpp", PROGRAMS[name])], tmp_path) == 42


@pytest.mark.parametrize(("body", "code"), [
    ("std::unique_ptr<int> p; std::unique_ptr<int> q(p);", "cpp.use-of-deleted-function"),
    ("std::unique_ptr<int> p; std::unique_ptr<int> q; q = p;", "cpp.unsupported.class-assignment"),
    ("std::unique_ptr<int[]> a(new int[5]);", "cpp.unsupported.template-type-arguments"),
    ("std::unique_ptr<int, long> p;", "cpp.static-assertion-failed"),
    ("std::unique_ptr<int> p = new int(1);", "cpp.unsupported.constructor-list-initialization"),
    ("std::unique_ptr<void> p;", "cpp.invalid-reference-type"),
    ("std::unique_ptr<int> p; bool b = p;", "cpp.unsupported.class-values"),
    ("std::shared_ptr<int> p;", "cpp.incomplete-class"),
])
def test_unsupported_or_copying_owners_are_rejected(body, code):
    source = "#include <memory>\nvoid bad(){" + body + "}"
    with pytest.raises(CppDiagnostic) as error:
        CppParser(TARGET).parse(preprocess_cpp(source, target_triple=TARGET))
    assert error.value.code == code
