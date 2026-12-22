"""Value capture must survive scalar source mutation, copying and const invocation."""
import os
import platform
import subprocess
import sys

import pytest

from pcc.frontends.cpp import CppDiagnostic
from scripts.verify_nolibpython import check_native_linkage
from tests.cpp.test_cpp_class_template_enums import lower


STATEFUL = r"""
#include <cstddef>
static int check(int mode, int* a, int* b, int equal_expected) {
    auto hash = [mode](const int* x) -> std::size_t {
        return static_cast<std::size_t>(*x % mode);
    };
    auto equal = [mode](const int* x, const int* y) -> bool {
        return *x % mode == *y % mode;
    };
    mode = 1;
    auto copy_hash = hash;
    const auto copy_equal = equal;
    if (copy_equal(a, b) != (equal_expected != 0)) return 11;
    if ((copy_hash(a) == copy_hash(b)) != (equal_expected != 0)) return 12;
    return 0;
}
int main() {
    int a = 1, b = 3;
    int failure = check(2, &a, &b, 1);
    if (failure) return failure;
    failure = check(3, &a, &b, 0);
    return failure;
}
"""


def test_value_capture_closures_project_nominal_internal_functions():
    ir = lower(STATEFUL)
    assert ir.count('define internal') >= 3  # check + two distinct call operators
    assert ir.count('clEPKi') >= 2


@pytest.mark.parametrize(('body', 'code'), [
    ('auto f = [&x](int y) -> int { return x+y; };', 'cpp.unsupported.lambda'),
    ('auto f = [x](int y) -> int { return x+y+secret; };', 'cpp.lambda-uncaptured'),
    ('auto f = [x](int y) -> int { return x+y; }; return f.x;', 'cpp.member-access'),
    ('auto f = [x](int y) -> int { return x+y; }; auto c=f; f=c;', 'cpp.deleted-function'),
    ('auto f = [x](int x) -> int { return x; };', 'cpp.lambda-capture-parameter'),
])
def test_value_capture_does_not_admit_unmodeled_semantics(body, code):
    with pytest.raises(CppDiagnostic) as caught:
        lower('int main(){int x=3; int secret=4;' + body + '}')
    assert caught.value.code == code


def test_closure_types_do_not_silently_get_external_template_linkage():
    with pytest.raises(CppDiagnostic, match='require linkage ownership'):
        lower('template<class T> struct W {}; int main(){int x=3;'
              'auto f=[x](int y)->int{return x+y;}; W<decltype(f)> wrapper;}')

@pytest.mark.integration
def test_two_value_captures_keep_distinct_modes_in_native_linux(tmp_path, pcc_runtime_archive):
    if sys.platform != 'linux' or platform.machine() != 'x86_64':
        pytest.skip('requires owned Linux x86-64 execution')
    source, binary = tmp_path / 'closure.cpp', tmp_path / 'closure'
    source.write_text(STATEFUL)
    env = dict(os.environ, CC='/nonexistent', CXX='/nonexistent', PCC_NO_AUTO_PCC1='1',
               PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive))
    p = subprocess.run([sys.executable, '-m', 'pcc.tools.meson_cc', 'cpp', '-O2',
                        '-o', binary, source], env=env, capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    assert check_native_linkage(binary) == []
    subprocess.run([binary], env={'PATH': '/nonexistent'}, check=True, timeout=5)
