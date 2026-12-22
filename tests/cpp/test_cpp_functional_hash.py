"""Owned C++ pointer and basic integer hash behavior, without a host STL."""
import os
import platform
import subprocess
import sys

import pytest

from pcc.frontends.cpp import CppDiagnostic
from scripts.verify_nolibpython import check_native_linkage
from tests.cpp.test_cpp_class_template_enums import lower


BODY = r"""
#include <functional>
struct npy_static_string { const char *buf; size_t size; };
int main() {
    npy_static_string a{}, b{};
    const npy_static_string *first = &a;
    const npy_static_string *alias = &a;
    const npy_static_string *other = &b;
    std::hash<const npy_static_string *> hash;
    if (std::hash<const npy_static_string *>{}(first) != hash(alias)) return 1;
    if (hash(first) == hash(other)) return 2;
    if (hash(nullptr) == hash(first)) return 3;
    if (std::hash<int>{}(-1) != (size_t)-1) return 4;
    if (std::hash<unsigned long long>{}(0xf123456789abcdefULL) !=
        (size_t)0xf123456789abcdefULL) return 5;
    if (!std::hash<bool>{}(true) || std::hash<bool>{}(false)) return 6;
    return 0;
}
"""


def test_pointer_and_full_width_integer_hash_lower():
    ir = lower(BODY)
    assert "ptrtoint ptr" in ir
    assert "ret i32 0" in ir


@pytest.mark.parametrize("body", ["return fail(x);", "int y = x; return y;", "return x + 1;"])
def test_noexcept_call_operator_keeps_unproven_bodies_closed(body):
    with pytest.raises(CppDiagnostic, match="must directly project its scalar parameter"):
        lower("int fail(int); struct F { int operator()(int x) const noexcept {"
              + body + "} }; int main() { return F{}(3); }")


def test_non_hashable_types_do_not_get_a_fallback():
    with pytest.raises(CppDiagnostic, match="incomplete"):
        lower("#include <functional>\nstruct X{}; int main(){ std::hash<X> h; }")


@pytest.mark.integration
def test_numpy_pointer_hash_and_integer_specializations_execute(tmp_path, pcc_runtime_archive):
    if sys.platform != "linux" or platform.machine() != "x86_64":
        pytest.skip("requires the owned Linux x86-64 build")
    source, output = tmp_path / "hash.cpp", tmp_path / "hash"
    source.write_text(BODY)
    env = dict(os.environ, CC="/nonexistent", CXX="/nonexistent", PCC_NO_AUTO_PCC1="1",
               PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive))
    built = subprocess.run([sys.executable, "-m", "pcc.tools.meson_cc", "cpp", "-O2",
                            "-o", output, source], env=env, capture_output=True,
                           text=True, timeout=60)
    assert built.returncode == 0, built.stderr
    assert check_native_linkage(output) == []
    subprocess.run([output], env={"PATH": "/nonexistent"}, check=True, timeout=5)
