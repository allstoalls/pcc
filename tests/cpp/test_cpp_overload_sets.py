"""Names of overloaded functions and function templates as values.

N4659 [over.over], [temp.deduct.call]/6, [temp.deduct.funcaddr]: the target type selects the function.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY
PROGRAMS = (
    ('overload-sets', 576876284, r'''
''' + RECORDER + r'''
template<class C> struct Out {
    C n = 0;
    Out &operator<<(Out &(*f)(Out &)) { return f(*this); }
    Out &operator<<(int k) { n += k; return *this; }
};
template<class C> inline Out<C> &twice(Out<C> &o) { o.n *= 2; return o; }
int f(int a) { return a; }
int f(long a) { return 100; }
int f(char *, int) { return 200; }
int call(int (*p)(int)) { return p(3); }
int call(double (*p)(double)) { return 50; }
int refer(int (&p)(int)) { return p(4); }
template<class R> inline R apply(R (*g)(char *, int)) { return g(nullptr, 1); }
template<class T> inline T sum(T a) { return a + a; }
template<class T> inline T both(T a) { return a + a; }
inline int both(int a) { return a; }
int cpp_test_entry() {
    Out<int> o;
    o << 2 << twice << 1;
    int (&r)(int) = f;
    int (*q)(int) = sum;
    double (*d)(double) = &sum;
    int (*plain)(int) = both;
    long (*from)(long) = both;
    printf("%d %d %d %d %d\n", o.n, call(f), call(&f), refer(f), r(9));
    printf("%d %d %g %d %ld %d\n", apply(f), q(2), d(1.5), plain(2), from(2), static_cast<int (*)(long)>(f)(1));
  return recorded();
}
'''),
)
INVALID = (
    'int f(int a); int f(char *a); int g(double (*p)(double)); int h() { return g(f); }',
    'int f(int a); int f(double a); int g(int (*p)(int)); int g(int (*p)(double)); int h() { return g(f); }',
    'int f(int a); int f(double a); template<class T> void g(T t); void h() { g(f); }',
    'int f(int a); int f(double a); void h() { auto g = f; }',
    'template<class T> T f(T a); int (*p)(double) = f;',
)


def units(source, target='arm64-apple-darwin', standard='c++20'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=' + standard])),)


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    artifact = compile_host_cpp(linux, owned_support_assembly=(LIBRARY,))
    assert artifact == compile_host_cpp(linux, owned_support_assembly=(LIBRARY,))


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_programs_run_natively_with_owned_compile_assemble_and_link(name, expected, source, tmp_path, monkeypatch):
    assert run_owned_cpp(units(source), tmp_path, monkeypatch) == expected


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_returns_the_same_value(name, expected, source, tmp_path):
    assert run_reference_cpp((('unit.cpp', source),), tmp_path, 'c++20') == expected


@pytest.mark.parametrize('source', INVALID)
def test_invalid_programs_are_rejected(source):
    with pytest.raises(CppDiagnostic):
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])


@pytest.mark.parametrize('source', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path, 'c++20')
    assert rejected, message
