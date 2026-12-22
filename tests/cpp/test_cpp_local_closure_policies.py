"""A retained template can own and copy local closure policy subobjects."""
import os
import platform
import subprocess
import sys

import pytest

from pcc.frontends.cpp import CppDiagnostic
from scripts.verify_nolibpython import check_native_linkage
from tests.cpp.test_cpp_class_template_enums import lower


POLICY = r"""
template<class Hash, class Equal> struct PolicyPair {
    Hash hash;
    Equal equal;
    explicit PolicyPair(const Hash& h, const Equal& e) : hash(h), equal(e) {}
    int how_many(const int* a, const int* b) const {
        return equal(a,b) && hash(a)==hash(b) ? 1 : 2;
    }
};
extern "C" int policy_check(int mode) {
    auto hash = [mode](const int* a) -> int { return *a % mode; };
    auto equal = [mode](const int* a, const int* b) -> bool { return *a%mode == *b%mode; };
    PolicyPair<decltype(hash),decltype(equal)> p(hash,equal);
    mode = 1;
    int a=1, b=3;
    return p.how_many(&a,&b);
}
"""


def test_local_closure_policy_definitions_are_internal():
    ir = lower(POLICY)
    assert any(line.startswith('define internal') and 'PolicyPair' in line for line in ir.splitlines())
    assert not any('linkonce_odr' in line and 'PolicyPair' in line for line in ir.splitlines())


def test_indirect_closure_template_argument_cannot_gain_external_linkage():
    with pytest.raises(CppDiagnostic, match='require linkage ownership'):
        lower('template<class T> struct W { typedef T element; }; int main(){int x=3;'
              'auto f=[x](int y)->int{return x+y;}; W<decltype(f)*> wrapper;}')


def test_local_closure_policy_rejects_unmodeled_static_methods():
    source = POLICY.replace('    Hash hash;', '    static int unrelated(){return 3;}\n    Hash hash;')
    with pytest.raises(CppDiagnostic, match='ordinary nonvirtual methods and instance storage'):
        lower(source)


@pytest.mark.integration
def test_closure_policy_specializations_do_not_coalesce_between_tus(tmp_path, pcc_runtime_archive):
    if sys.platform != 'linux' or platform.machine() != 'x86_64':
        pytest.skip('requires owned Linux x86-64 execution')
    one, two, main, binary = [tmp_path / f for f in ('one.cpp', 'two.cpp', 'main.cpp', 'policy')]
    one.write_text(POLICY)
    two.write_text(POLICY.replace('policy_check', 'other_policy_check').replace('b=3', 'b=4'))
    main.write_text('extern "C" int policy_check(int); extern "C" int other_policy_check(int);'
                    'int main(){return (policy_check(2)==1 && policy_check(3)==2 &&'
                    'other_policy_check(2)==2 && other_policy_check(3)==1)?0:1;}')
    env = dict(os.environ, CC='/nonexistent', CXX='/nonexistent', PCC_NO_AUTO_PCC1='1',
               PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive))
    result = subprocess.run([sys.executable, '-m', 'pcc.tools.meson_cc', 'cpp', '-O2',
                             '-o', binary, one, two, main], env=env, capture_output=True,
                            text=True, timeout=90)
    assert result.returncode == 0, result.stderr
    assert check_native_linkage(binary) == []
    subprocess.run([binary], env={'PATH': '/nonexistent'}, check=True, timeout=5)
