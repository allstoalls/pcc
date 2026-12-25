"""Conversion function templates, N4659 [temp.deduct.conv], [temp.mem]/5, [over.match.conv].

The type that a conversion needs gives the template arguments. The expected
values come from the reference compiler.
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
    ('values', 1131155280, r'''
#include <type_traits>
''' + RECORDER + r'''
struct Size { template <class T> operator T() const { return T(sizeof(T)); } };
struct Explicit { int v; template <class T> explicit operator T() const { return T(v); } };
struct Preferred { template <class T> operator T() const { return T(1); } operator int() const { return 2; } };
struct Pointer {
  int v;
  template <class T> operator T *() { return reinterpret_cast<T *>(&v); }
  template <class T> operator const T *() const { return reinterpret_cast<const T *>(&v); }
};
struct Reference { int v; template <class T> operator T &() { return v; } };
struct Pair { int a; long b; };
template <class T> struct Box { T v; };
struct Any {
  template <class T> operator T() const { return T{3}; }
  template <class T> operator Box<T>() const { return Box<T>{T(5)}; }
};
struct Constant { int v; template <class T> constexpr operator T() const { return T(v); } };
constexpr Constant five{5};
constexpr long as_long = five;
static_assert(as_long == 5);
static int take(int v) { return v; }
static int first(Pair p) { return p.a; }
int cpp_test_entry() {
  Size s;
  long l = s;
  short h = s;
  printf("%ld %d %d\n", l, h, take(s));
  printf("%d %ld %d\n", static_cast<int>(Explicit{7}), (long)Explicit{8}, Explicit{0} ? 1 : 2);
  int exact = Preferred();
  long other = Preferred();
  printf("%d %ld\n", exact, other);
  Pointer p{9};
  const Pointer q{10};
  int *i = p;
  const int *j = q;
  printf("%d %d\n", *i, *j);
  Reference r{11};
  int &alias = r;
  alias = 12;
  printf("%d\n", r.v);
  Any any;
  Pair pair = any;
  Box<int> box = any;
  printf("%d %d %d\n", pair.a, first(any), box.v);
  int array[int(five)];
  printf("%zu %ld\n", sizeof(array) / sizeof(int), as_long);
  return recorded();
}
'''),
    ('classes', 650329573, r'''
#include <type_traits>
''' + RECORDER + r'''
template <class T> struct Ref {
  T *p;
  template <class U = const T, class = std::enable_if_t<std::is_convertible_v<T *, U *>>>
  operator Ref<U>() const { return Ref<U>{p}; }
  template <class U> explicit operator U *() const { return static_cast<U *>(p); }
};
static int read(Ref<const int> r) { return *r.p; }
struct Base { int b; };
struct Derived : Base { int d; };
static int base(Ref<Base> r) { return r.p->b; }
template <class T> struct Checked {
  template <class U> operator U() const { static_assert(sizeof(U) == sizeof(T)); return U(sizeof(U)); }
};
int alive = 0;
struct Counted {
  int v;
  Counted(int a) : v(a) { ++alive; }
  Counted(const Counted &o) : v(o.v) { ++alive; }
  ~Counted() { --alive; }
};
struct Maker { int v; template <class T> operator T() const { return T(v); } };
int cpp_test_entry() {
  int v = 8;
  Ref<int> r{&v};
  Ref<const int> c = r;
  printf("%d %d\n", read(r), *c.p);
  Derived d;
  d.b = 4;
  d.d = 5;
  printf("%d %d\n", base(Ref<Derived>{&d}), std::is_convertible_v<Ref<Base>, Ref<Derived>>);
  printf("%d\n", *static_cast<int *>(r));
  int checked = Checked<int>();
  printf("%d\n", checked);
  {
    Counted made = Maker{6};
    printf("%d %d\n", made.v, alive);
  }
  printf("%d\n", alive);
  return recorded();
}
'''),
)
INVALID = (
    'struct S { template <class T> explicit operator T() const { return T(1); } }; int f() { S s; int a = s; return a; }',
    'struct S { template <class T> operator T() const { return T(1); } template <class T, class = T> operator T() const { return T(2); } }; int f() { S s; int a = s; return a; }',
    'struct A {}; struct S { template <class T, class = typename T::type> operator T() const { return T(); } }; int f() { S s; A a = s; return 1; }',
    'struct S { template <class T> operator T() { return T(1); } }; int f() { const S s{}; int a = s; return a; }',
    'template <class T> struct C { template <class U> operator U() const { static_assert(sizeof(U) == sizeof(T)); return U(); } }; int f() { char a = C<int>(); return a; }',
    'struct S { template <class T> operator T(int) const { return T(1); } };',
)
GAPS = (
    ('struct S { template <class T> operator T() const; }; template <class T> S::operator T() const { return T(1); }', 'cpp.unsupported.member-templates'),
    ('struct S { template <class T> operator T() const { return T(1); } }; int f() { S s; return s << 1; }', 'cpp.unsupported.class-operators'),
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
