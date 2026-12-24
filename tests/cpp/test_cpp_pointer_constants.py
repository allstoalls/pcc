"""Pointers in constant expressions: null, objects and functions with static storage.

N4659 [expr.const], [expr.eq]/3, [conv.ptr].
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
    ('values', 1521960647, r'''
''' + RECORDER + r'''
template <class T> struct NullType {
  static constexpr T *singleton() noexcept { return nullptr; }
};
template <class T, class N = NullType<T>> class Handle {
  static_assert(N::singleton() == N::singleton(), "a constant");
  T *target;

public:
  Handle() noexcept : target(N::singleton()) {}
  explicit Handle(T *t) : target(t) {}
  bool defined() const { return target != N::singleton(); }
};
struct Node { Handle<Node> next; int value; Node(int v) : value(v) {} };
struct Base { int b; };
struct Derived : Base { int d; };

constexpr int first = 3, second = 4;
constexpr const int *pick(bool one) { return one ? &first : &second; }
constexpr const int *find(int n) {
  if (n == 3) return &first;
  if (n == 4) return &second;
  return nullptr;
}
constexpr Derived *none() { return nullptr; }
constexpr Base *none_base() { return none(); }
constexpr int size(const char *text) { return text ? 1 : 0; }
constexpr int takes(decltype(nullptr)) { return 5; }
int one(int x) { return x + 1; }
int two(int x) { return x + 2; }
using Function = int (*)(int);
constexpr Function choose(bool b) { return b ? one : &two; }

constexpr const int *missing = find(9);
constexpr const int *found = &second;
int numbers[4];
static_assert(find(3) == &first && find(4) != &first && !find(5));
static_assert(missing == nullptr && found != nullptr && found == pick(false));
static_assert(numbers != nullptr && (void *)numbers == (void *)&numbers);
static_assert(none_base() == nullptr && static_cast<Base *>(none()) == nullptr);
static_assert(size(nullptr) == 0 && takes(nullptr) == 5);
static_assert(choose(true) == one && choose(false) != &one && choose(false));
int guarded() noexcept(find(1) == nullptr) { return 1; }

template <class T> int kind(T *) {
  if constexpr (NullType<T>::singleton() == nullptr) return 1;
  else return 2;
}

int cpp_test_entry() {
  Node node(7);
  Handle<Node> to(&node);
  printf("%d %d %d\n", node.next.defined(), to.defined(), node.value);
  static constexpr const int *local = &second;
  static_assert(local == find(4));
  printf("%d %d %d\n", *local, *find(3), missing == nullptr);
  printf("%d %d\n", choose(true)(1), choose(false)(1));
  printf("%d %d %d\n", noexcept(guarded()), kind(numbers), none_base() == nullptr);
  const int *read = pick(true);
  printf("%d %d\n", *read, read == found ? 1 : 0);
  return recorded();
}
'''),
)
INVALID = (
    'constexpr int *g() { return nullptr; } static_assert(g() != nullptr);',
    'int a, b; static_assert(&a == &b);',
    'void g(); void h(); static_assert(&g == &h);',
    'int *q; static_assert(q == nullptr);',
    'int *const q = nullptr; static_assert(q == nullptr);',
    'int *g(); static_assert(g() == nullptr);',
    'static_assert((int *)8 != nullptr);',
    'constexpr int *p = nullptr; bool b{p};',
    'int f(int *p) { static_assert(p == p); return 0; }',
    'constexpr int *g(int *p) { return p; } int f(int *p) { static_assert(g(p) == p); return 0; }',
)
GAPS = (
    ('struct S { int a, b; }; S s; static_assert(&s.a != &s.b);', 'cpp.unsupported.static-assert'),
    ('int a[2]; static_assert(&a[0] != &a[1]);', 'cpp.unsupported.static-assert'),
    ('int a[2]; static_assert(a < a + 1);', 'cpp.unsupported.static-assert'),
    ('struct A { int a; }; struct B { int b; }; struct C : A, B { }; C c; static_assert(static_cast<B *>(&c) == &c);', 'cpp.unsupported.static-assert'),
    ('constexpr int v = 3; constexpr const int *g() { return &v; } constexpr const int *p = g();', 'cpp.unsupported.static-initialization-analysis'),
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
