"""Templates whose signature has a pointer to a function, written out or named by an alias.

N4659 [temp.mem], [temp.fct]: member templates, static ones, those of a class template and free ones.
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
    ('deleters-and-steps', 1431384953, r'''
''' + RECORDER + r'''
using Deleter = void (*)(void *);
using Step = int (*)(int);
static int freed;
void release(void *p) { freed += *static_cast<int *>(p); }
void other(void *) {}
int twice(int x) { return x * 2; }
long wide(long x) { return x + 100; }
struct Pointer {
    Deleter deleter; void *data;
    template<typename T> T *cast(Deleter expected) const { if (expected != deleter) return nullptr; return static_cast<T *>(data); }
    template<typename T> bool replace(Deleter expected, Deleter fresh, T *value) { if (expected != deleter) return false; deleter = fresh; data = value; return true; }
    template<typename T> Deleter get(const T &) const { return deleter; }
    template<typename T> static int apply(Step step, T value) { return step(int(value)); }
    template<typename T> T written(T (*step)(T), T value) const { return step(value); }
};
template<typename T> struct Owner { Step step; template<typename U> T call(Step extra, U v) const { return T(extra(step(int(v)))); } };
template<typename T> int apply(Step step, T value) { return step(int(value)) + 1; }
template<typename T> Step pick(T value, Step a, Step b) { return value ? a : b; }
int negate(int x) { return -x; }
int cpp_test_entry() {
    int n = 5, m = 6; Pointer p{release, &n};
    printf("%d %d\n", *p.cast<int>(release), p.cast<int>(other) == nullptr);
    printf("%d %d", int(p.replace(other, other, &m)), int(p.replace(release, other, &m))); p.get(1)(&m); printf(" %d %d\n", freed, *p.cast<int>(other));
    release(&n); printf("%d %d %d %ld %d\n", freed, Pointer::apply(twice, 4L), Pointer::apply(negate, 'a'), p.written(wide, 5L), p.written(twice, 8));
    Owner<long> o{twice}; printf("%ld %d %d %d\n", o.call(negate, 3.5), apply(twice, 3L), pick(1, twice, negate)(9), pick(false, twice, negate)(9));
  return recorded();
}
'''),
    ('member-defined-outside', 42, r'''
using F = int (*)(int); struct P { template<class T> int call(F e, T v) const; }; template<class T> int P::call(F e, T v) const { return e(v); }
int twice(int a) { return a * 2; } int cpp_test_entry() { return P().call(twice, 21L); }
'''),
    ('returned-callbacks', 718805, r'''
int one(int a) { return a + 1; } int two(int a) { return a * 2; }
template<class T> int (*pick(T v))(int) { return v > 2 ? one : two; }
template<class T> T (*same(T (*f)(T)))(T) { return f; }
struct P { template<class T> int (*at(T i) const)(int) { return i ? one : two; } };
int cpp_test_entry() { return pick(3)(4) + pick(1L)(40) * 10 + same(two)(9) * 1000 + (*P().at(true))(6) * 100000; }
'''),
)
INVALID = (
    'using F = int (*)(int); struct P { template<class T> int call(F e, T v) const { return e(v); } }; long g(long); int f() { P p; return p.call(g, 3); }',
)
GAPS = (
    ('int f(int, ...); template<class T> int (*pick(T v))(int, ...) { return f; } int h() { return pick(3)(4); }', 'cpp.unsupported.variadic-functions'),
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


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_parts_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code
