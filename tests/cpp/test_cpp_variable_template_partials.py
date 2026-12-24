"""Partial and explicit specializations of constexpr variable templates.

N4659 [temp.class.spec], [temp.expl.spec]: they match and order like those of a
class template. The primary template keeps its value elsewhere.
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
    ('deduced-packs-and-explicit-arguments', 1566908774, r'''
#include <type_traits>
#include <tuple>
''' + RECORDER + r'''
template <class T> struct Box { T v; }; template <class A, class B> struct Two {};
namespace a { namespace r { template <class T> inline constexpr bool open = false; template <class T, int N> inline constexpr int size = -1; } }
namespace a::r { template <typename T> inline constexpr bool open<Box<T>> = true; template <> inline constexpr bool open<int> = true; template <class T> inline constexpr int size<T *, 3> = sizeof(T); }
template <class T> constexpr int rank = 0; template <class T> constexpr int rank<T[]> = 1 + rank<T>; template <class T, unsigned long N> constexpr int rank<T[N]> = 1 + rank<T>; template <class T> inline constexpr int rank<T *> = 10 + rank<T>; template <class T> constexpr int rank<const T *> = 20;
template <class T, class = void> inline constexpr bool has_type = false; template <class T> inline constexpr bool has_type<T, std::void_t<typename T::type>> = true;
template <class T> inline constexpr unsigned long count = 0; template <class... T> inline constexpr unsigned long count<std::tuple<T...>> = sizeof...(T);
template <class T> constexpr double pi = 3.0; template <> constexpr double pi<float> = 3.25; template <class T> constexpr float pi<T *> = 3.5f;
template <class... T> inline constexpr int many = sizeof...(T); template <class T, class... U> inline constexpr int many<Box<T>, U...> = 100 + sizeof...(U);
template <class T> static constexpr int local = 1; template <class T> constexpr int local<T *> = 2;
template <class T> inline bool ask(T) { return a::r::open<T>; } template <class T> static int sizes(T) { return a::r::size<T, 3> + rank<T>; }
template <class T> struct Holder { static constexpr bool value = a::r::open<T>; using type = T; };
static_assert(a::r::open<Box<char>> && !a::r::open<Two<int, int>> && a::r::open<int> && !a::r::open<const int>); static_assert(rank<int[2][3]> == 2 && rank<const int *> == 20 && rank<int *> == 10);
static_assert(std::is_same_v<decltype(pi<int *>), const float> && std::is_same_v<decltype(pi<int>), const double>);
int cpp_test_entry() {
  Box<int> b = {1}; printf("%d %d %d\n", ask(b), ask(1L), ask(3)); printf("%d %d %d\n", sizes((long *)0), sizes(1), a::r::size<char *, 2>); printf("%d%d%d\n", has_type<Holder<int>>, has_type<Box<int>>, has_type<int>);
  printf("%lu %lu %lu\n", count<std::tuple<>>, count<std::tuple<int, char, long>>, count<int>); printf("%g %g %g\n", pi<int>, pi<float>, pi<char *>); printf("%d %d %d\n", many<int, int>, many<Box<int>>, many<Box<int>, int, int>); printf("%d %d\n", local<int>, local<int *>);
  printf("%d%d\n", Holder<Box<Box<int>>>::value, Holder<char>::value); const int &r = rank<int **>; printf("%d\n", r);
  return recorded();
}
'''),
)
INVALID = (
    'template<class T> constexpr bool v = false; template<class T> constexpr bool v<T *> = true; template<class T> constexpr bool v<T *> = false;',
    'template<class T> constexpr bool v = false; template<class T> constexpr bool v<T> = true;',
    'template<class T> constexpr bool v = false; template<class T, class U> constexpr bool v<T *> = true;',
    'template<class T, class U> constexpr int v = 0; template<class T> constexpr int v<T, int> = 1; template<class T> constexpr int v<int, T> = 2; int f() { return v<int, int>; }',
    'template<class T> constexpr bool v = false; bool a = v<int>; template<> constexpr bool v<int> = true;',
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


def test_a_partial_specialization_after_a_matching_use_is_rejected():
    source = 'template<class T> constexpr bool v = false; bool a = v<int *>; template<class T> constexpr bool v<T *> = true;'
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(source)
    assert caught.value.code == 'cpp.specialization-after-instantiation'
