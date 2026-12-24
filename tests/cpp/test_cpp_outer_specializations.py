"""Specializations of a class template that a qualified name declares in an enclosing namespace.

N4659 [temp.expl.spec]/2, [temp.class.spec]/6, [namespace.def]/7, [basic.lookup.unqual]/7; with inline
definitions of virtual functions after their class. Compared with a reference compiler.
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
    ('specializations-and-inline-virtual-functions', 2136812628, r'''
#include <functional>
#include <unordered_map>
''' + RECORDER + r'''
namespace a {
using word = char;
template <class T> struct Held { int v = 1; };
template <class T> struct Later;
template <class T> struct Outside;
template <class T> struct Signature;
inline namespace v1 { template <class T> struct Versioned { int v = 1; }; namespace deep { template <class T> struct Low { static int id() { return 0; } }; } }
template <class T> struct Versioned<T *> { int v = 2; };
}
struct word { long x; };
template <> struct a::Held<word> { word w{}; int v = 2; int get() const { return v * 10; } };
template <class T> struct a::Held<T *> { int v = 3; word w; };
template <> struct ::a::Later<int> { int v = 4; };
template <class T> struct a::Outside { T v = 5; };
template <class R, class... A> struct a::Signature<R(A...)> { static constexpr int count = sizeof...(A); };
template <> struct a::Versioned<int> { int v = 3; };
template <> struct a::deep::Low<word> { static int id() { return 7; } };
struct Key { int a, b; bool operator==(const Key &o) const { return a == o.a && b == o.b; } };
template <> struct std::hash<Key> { size_t operator()(const Key &k) const { return hash<int>()(k.a) * 31 + k.b; } };
struct Shape { virtual int area() const; virtual inline int sides() const; virtual ~Shape(); };
inline int Shape::area() const { return 1; }
int Shape::sides() const { return 0; }
inline Shape::~Shape() { printf("~Shape\n"); }
struct Box : Shape { int area() const override { return 4; } };
int cpp_test_entry() {
  printf("%zu %zu %d\n", sizeof(a::Held<word>), sizeof(a::Held<int *>), a::Held<word>().get());
  printf("%d %d %d %d\n", a::Later<int>().v, a::Outside<short>().v, a::Signature<int(int, char)>::count, a::deep::Low<word>::id());
  printf("%d %d %d\n", a::Versioned<int>().v, a::Versioned<char *>().v, a::Versioned<char>().v);
  std::unordered_map<Key, int> seen; seen[{1, 2}] = 3; printf("%d %zu\n", seen[Key{1, 2}], seen.size());
  Box box; Shape &shape = box; printf("%d %d\n", shape.area(), shape.sides());
  return recorded();
}
'''),
)
INVALID = (
    'namespace a{template<class T>struct H{int v=1;};}namespace b{template<>struct a::H<int>{};}',
    'namespace a{template<class T>struct H{int v=1;};}template<>struct a::G<int>{};',
    'namespace a{struct H{int v=1;};}template<>struct a::H<int>{};',
    'namespace a{template<class T>struct H{};}template<>struct a::H<int>{};template<>struct a::H<int>{};',
    'namespace a{struct word{};template<class T>struct H{};}template<>struct a::H<word>{};',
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
