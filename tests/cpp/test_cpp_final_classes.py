"""Ordinary class-head final, not complete NumPy Half or template final."""
from hashlib import sha256
from pathlib import Path
import os
import re
import shutil
import subprocess

import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_class_execution import execute_and_record

ROOT = Path(__file__).resolve().parents[2]
HEADER = ROOT / "projects/numpy-2.4.4/numpy/_core/src/common/half.hpp"
HEADER_SHA = "26269db16e57411edaa85dbd9cb9ee462f2f8982797c706b56db8be1eb0bea4c"


def half_slice():
    raw = HEADER.read_bytes()
    assert sha256(raw).hexdigest() == HEADER_SHA
    head = re.search(rb"^class Half final \{$", raw, re.M).group().decode()
    field = re.search(rb"^    uint16_t bits_;$", raw, re.M).group().decode()
    # Authored bounded ordinary class body; only head and private field are
    # original tokens. No generated NumPy config/header or conversion claim.
    return ("using uint16_t=unsigned short; namespace np{class Half;\n"
            + head + "\npublic: explicit Half(uint16_t b){bits_=b;} "
            "uint16_t Bits() const{return bits_;} private:\n" + field +
            "\n}; class Half;} int cpp_test_entry(){np::Half h(40);return h.Bits()+sizeof(h);}")


def test_pinned_half_head_retains_nominal_final_through_forward_and_redeclaration():
    source = half_slice()
    parser = CppParser(target_triple="x86_64-unknown-linux-gnu")
    parser.parse(source, "half-final.cpp")
    dtype = parser.scope.names["np"].namespace_scope.names["Half"].dtype
    assert dtype.complete and dtype.is_final
    assert dtype.definition.members[0].name == "bits_"
    assert compile_host_cpp((("half-final.cpp", source),)).executable.startswith(b"\x7fELF")


POSITIVE = (
    ("contextual-name", "struct final{int value;}; struct D final:final{int n;};"
     "int cpp_test_entry(){D d;d.value=40;d.n=2;return d.value+d.n;}", 42),
    ("same-spelling-unrelated", "namespace A{struct C final{int x;};}"
     "namespace B{struct C{int x;};struct D:C{int y;};}"
     "int cpp_test_entry(){B::D d;d.x=40;d.y=2;return d.x+d.y;}", 42),
    ("final-derived", "struct B{int x;}; struct D final:public B{int y;};"
     "int cpp_test_entry(){D d;d.x=40;d.y=2;return d.x+d.y;}", 42),
    ("union-final", "union U final{int x;unsigned int y;};"
     "int cpp_test_entry(){U u;u.x=42;return u.x;}", 42),
)


@pytest.mark.parametrize("name,source,expected", POSITIVE, ids=[row[0] for row in POSITIVE])
def test_contextual_and_final_class_owned_model(name, source, expected):
    assert compile_host_cpp(((name + ".cpp", source),)).executable.startswith(b"\x7fELF")


INVALID = (
    ("direct", "struct B final{int x;};struct D:B{};", "cpp.derive-final-class"),
    ("alias", "struct B final{int x;};using A=B;struct D:A{};", "cpp.derive-final-class"),
    ("qualified", "namespace N{struct B final{int x;};}struct D:N::B{};", "cpp.derive-final-class"),
    ("forward", "class B;struct B final{int x;};class B;struct D:B{};", "cpp.derive-final-class"),
    ("nested", "struct O{struct B final{int x;};};struct D:O::B{};", "cpp.derive-final-class"),
    ("template-ordinary-base", "struct B final{int x;};template<typename T>struct D:B{};D<int> d;",
     "cpp.derive-final-class"),
    ("object-named-final-of-an-incomplete-class", "class B final;", "cpp.incomplete-class"),
    ("duplicate-specifier", "class B final final{};", "cpp.invalid-class-final"),
)


@pytest.mark.parametrize("name,source,code", INVALID, ids=[row[0] for row in INVALID])
def test_final_class_invalid_sources_reject_before_object_emission(name, source, code, monkeypatch):
    from pcc.backend import owned_object_emit
    def forbidden(*args, **kwargs):
        pytest.fail("invalid final class reached object emission")
    monkeypatch.setattr(owned_object_emit, "emit_owned_object", forbidden)
    with pytest.raises(CppDiagnostic) as caught:
        compile_host_cpp(((name + ".cpp", source),))
    assert caught.value.code == code


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_pinned_half_head_and_contextual_final_actual_owned_and_cpp17_reference(tmp_path, monkeypatch):
    for name, source, expected in (("half-final", half_slice(), 42), *POSITIVE):
        output = tmp_path / name
        output.mkdir()
        execute_and_record(output, monkeypatch, ((name + ".cpp", source),), expected)


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_exact_invalid_final_sources_are_also_rejected_by_cpp17_reference(tmp_path):
    compiler = shutil.which(os.environ.get("PCC_CPP_ORACLE", "clang++"))
    assert compiler, "explicit C++17 oracle unavailable"
    for name, source, _ in INVALID:
        path = tmp_path / (name + ".cpp")
        path.write_text(source)
        run = subprocess.run([compiler, "-std=c++17", "-pedantic-errors", "-fsyntax-only", str(path)],
                             capture_output=True, timeout=20)
        (tmp_path / (name + ".stderr")).write_bytes(run.stderr)
        assert run.returncode != 0, (name, run.stdout, run.stderr)
