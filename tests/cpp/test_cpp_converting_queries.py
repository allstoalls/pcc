"""std::is_convertible and std::is_constructible with conversion functions to a class.

N4659 [meta.rel], [meta.unary.prop], [over.match.copy].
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
    ('conversion-functions', 447860605, r'''
#include <type_traits>
''' + RECORDER + r'''

template<class C> struct V { int n; };
struct W { int n; };
struct Same { int k; Same(int n) : k(n) {} Same(const struct Source &); };
struct Source {
    int k;
    operator V<char>() const { return V<char>{k}; }
    explicit operator W() const noexcept { return W{k}; }
    operator int() const { return k; }
    operator Same() { return Same(1); }
};
struct Refers { W w; operator const W &() const noexcept { return w; } };
struct Changes { operator W() { return W{2}; } };
struct Hidden { private: operator W() const; };

template<class F, class T> void ask(const char *name) {
    printf("%s %d%d%d%d\n", name, std::is_convertible_v<F, T>, std::is_constructible_v<T, F>,
           std::is_nothrow_constructible_v<T, F>, std::is_nothrow_constructible_v<T, F &>);
}
template<class T, std::enable_if_t<std::is_convertible_v<const T &, V<char>>, int> = 0> int read(const T &t) {
    V<char> v = t;
    return v.n;
}

int cpp_test_entry() {
    ask<const Source &, V<char>>("template");
    ask<Source, W>("explicit");
    ask<Source, int>("int");
    ask<const Refers &, W>("reference");
    ask<const Changes &, W>("const");
    ask<Changes, W>("changes");
    ask<Hidden, W>("private");
    ask<Source, V<int>>("other");
    printf("%d\n", read(Source{7}));
  return recorded();
}
'''),
)
INVALID = (
    '#include <type_traits>\nstruct W {}; struct S { explicit operator W() const; }; std::enable_if_t<std::is_convertible_v<S, W>, int> x = 0;',
)


def units(source, target='arm64-apple-darwin', standard='c++17'):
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
    assert run_reference_cpp((('unit.cpp', source),), tmp_path, 'c++17') == expected


@pytest.mark.parametrize('source', INVALID)
def test_invalid_programs_are_rejected(source):
    with pytest.raises(CppDiagnostic):
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])


@pytest.mark.parametrize('source', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path, 'c++17')
    assert rejected, message
