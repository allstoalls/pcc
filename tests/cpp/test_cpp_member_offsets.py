"""offsetof, N4659 [support.types.layout], also for a class that is not of standard layout.

The expected values come from the reference compiler.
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
    ('offsets', 1573255152, r'''
#include <cstddef>
#include <type_traits>
''' + RECORDER + r'''
struct Record { char a; int b; short c[3]; struct { char x; long d; } e; int &r; bool f; };
union Either { int a; char b; };
struct Variant { char c; union { int x; char y; }; Either e[2]; };
struct Nested { struct Item { char a; long b; }; Item items[4]; int grid[4][3]; };
struct First { int a; int b; };
struct Second { long c; };
struct Joined : First, Second { int d; };
struct Table { int b; virtual int f() { return 1; } int c; };
class Hidden { int a; int b; public: static std::size_t at() { return offsetof(Hidden, b); } };
struct Used : private First { using First::b; };
template <class T> struct Aligned { alignas(long) char base[sizeof(long)]; alignas(T) char first[sizeof(T)]; };
template <class T> struct Vector {
  T *begin;
  const void *first() const { return reinterpret_cast<const char *>(this) + offsetof(Aligned<T>, first); }
  std::size_t at() const { return offsetof(Aligned<T>, first); }
};
constexpr int two = 2;
template <std::size_t N> int constant() { return N; }
static_assert(offsetof(Record, b) == 4 && std::is_same_v<decltype(offsetof(Record, a)), std::size_t>);
int cpp_test_entry() {
  printf("%zu %zu %zu %zu\n", offsetof(Record, a), offsetof(Record, c), offsetof(Record, c[2]), offsetof(Record, e.d));
  printf("%zu %zu\n", offsetof(struct Record, r), offsetof(Record, f));
  printf("%zu %zu %zu %zu\n", offsetof(Either, b), offsetof(Variant, x), offsetof(Variant, y), offsetof(Variant, e[1].b));
  printf("%zu %zu %zu\n", offsetof(Nested::Item, b), offsetof(Nested, items[2].b), offsetof(Nested, grid[two][two - 1]));
  printf("%zu %zu %zu %zu\n", offsetof(Joined, b), offsetof(Joined, c), offsetof(Joined, d), offsetof(Table, c));
  printf("%zu %zu %d\n", Hidden::at(), offsetof(Used, b), constant<offsetof(Record, b)>());
  Vector<short> v{};
  printf("%zu %zu %d\n", Vector<char>().at(), Vector<long>().at(), int(static_cast<const char *>(v.first()) - reinterpret_cast<const char *>(&v)));
  int array[offsetof(Record, b)];
  printf("%zu\n", sizeof(array) / sizeof(int));
  return recorded();
}
'''),
    ('stddef-header', 1965715669, r'''
#include <stddef.h>
''' + RECORDER + r'''
template <class T> struct Header { char tag; T value; T more[2]; };
template <class T, size_t at = offsetof(Header<T>, value)> int start() { return at; }
int cpp_test_entry() {
  printf("%d %d %d\n", start<char>(), start<short>(), start<double>());
  printf("%d %d\n", (int)offsetof(Header<int>, more[1]), (int)offsetof(Header<long>, more));
  return recorded();
}
'''),
)
INVALID = (
    '#include <cstddef>\nstruct S { static int a; }; std::size_t n = offsetof(S, a);',
    '#include <cstddef>\nstruct S { int a(); }; std::size_t n = offsetof(S, a);',
    '#include <cstddef>\nclass S { int a; }; std::size_t n = offsetof(S, a);',
    '#include <cstddef>\nstruct S { int a; }; std::size_t n = offsetof(S, b);',
    '#include <cstddef>\nstruct S { int a; bool f : 1; }; std::size_t n = offsetof(S, f);',
    '#include <cstddef>\nstruct S; std::size_t n = offsetof(S, f);',
    '#include <cstddef>\nstd::size_t n = offsetof(int, f);',
    '#include <cstddef>\nstruct S { int a; }; std::size_t n = offsetof(S, a[0]);',
    '#include <cstddef>\nstruct B { int b; }; struct D : virtual B {}; std::size_t n = offsetof(D, b);',
)
GAPS = (
    ('#include <cstddef>\nstruct S { int a[4]; }; std::size_t f(int i) { return offsetof(S, a[i]); }', 'cpp.unsupported.offsetof'),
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
