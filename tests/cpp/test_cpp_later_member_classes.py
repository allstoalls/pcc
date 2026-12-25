"""In-class function definitions whose signature names a member class that is defined later.

N4659 [class.mem]/6: the class is complete in the body of the function. The
expected values come from the reference compiler.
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
    ('later', 588517680, r'''
''' + RECORDER + r'''
int alive = 0;
struct Plain {
  struct Later;
  union Either;
  int k = 2;
  Later make(int a) { return {a + k}; }
  static int take(Later l) { return l.v; }
  int both(Later a, int) const { return a.v * 10 + k; }
  Later operator()(int a) const noexcept { return {a}; }
  auto user() { return make(3).v; }
  Either either(char c) { Either e; e.c = c; return e; }
  Plain with(Later l) { Plain p; p.k = l.v; return p; }
  struct Later { int v; };
  union Either { char c; short s; };
};
struct Owner {
  struct Counted;
  Counted get(int a) { return Counted(a); }
  int put(Counted a) { return a.v; }
  struct Counted {
    int v;
    explicit Counted(int a) : v(a) { ++alive; }
    Counted(const Counted &o) : v(o.v + 1) { ++alive; }
    ~Counted() { --alive; }
  };
};
template <class T> struct Table {
  struct Iterator { T *p; };
  struct Convertible;
  struct Empty;
  Convertible erase(Iterator i) { return {i.p + 1}; }
  constexpr Empty empty() const { return {}; }
  struct Convertible { T *p; operator Iterator() { return Iterator{p}; } };
  struct Empty {};
};
struct Constant {
  struct Later;
  constexpr Later get(int a) const { return {a}; }
  struct Later { int v; };
};
static_assert(Constant().get(4).v == 4);
int cpp_test_entry() {
  Plain p;
  printf("%d %d %d\n", p.make(4).v, Plain::take({5}), p.both(p(6), 1));
  printf("%d %d %d %d\n", noexcept(p(1)), p.user(), p.either('a').c, p.with({7}).k);
  Owner o;
  {
    Owner::Counted c = o.get(4);
    printf("%d %d\n", o.put(c), alive);
  }
  printf("%d\n", alive);
  int v[2] = {8, 9};
  Table<int> t;
  Table<int>::Iterator i = t.erase({v});
  t.empty();
  printf("%d\n", *i.p);
  return recorded();
}
'''),
)
INVALID = (
    'struct S { struct L; L get() { return *p; } L *p; };',
    'struct S { struct L; int get(L a) { return 1; } }; struct S::L { int v; };',
    'struct L; struct S { L get() { return *p; } L *p; }; struct L { int v; };',
)
GAPS = (
    ('struct S { struct L; virtual L get(int a) { return {a}; } struct L { int v; }; };', 'cpp.unsupported.virtual-functions'),
    ('struct S { struct L; int k; S(L a) : k(a.v) {} struct L { int v; }; };', 'cpp.unsupported.class-value-abi'),
    ('struct O { struct L; struct M { L get(int a) { return {a}; } }; struct L { int v; }; };', 'cpp.unsupported.class-value-abi'),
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
