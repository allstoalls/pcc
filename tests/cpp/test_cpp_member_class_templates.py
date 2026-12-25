"""Class templates that are members of a class, N4659 [temp.mem], and union templates.

A member of a class template is a template for each specialization of the class.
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
    ('members', 790777174, r'''
#include <cstddef>
''' + RECORDER + r'''
struct Plain {
  template <class T> struct Box { T v; T twice() const { return v * 2; } };
  template <class T, int N = 3> struct Row { T v[N]; static constexpr int size = N; };
  template <class T> struct Declared;
  Box<int> own{4};
};
template <class T> struct Plain::Declared { T v; int size() const { return sizeof(T); } };
template <class A> struct Outer {
  template <class T> struct Pair {
    A a;
    T b;
    Pair(A x, T y) : a(x), b(y) {}
    template <class U> U sum() const { return U(a) + U(b); }
    static int sizes() { return sizeof(A) * 10 + sizeof(T); }
    friend bool operator==(const Pair &x, const Pair &y) { return x.a == y.a && x.b == y.b; }
  };
  template <class T> struct Pair<T *> {
    T *b;
    static int sizes() { return 1000 + sizeof(T); }
  };
  template <class... T> struct Count { static constexpr int value = sizeof...(T) * 10 + sizeof(A); };
  template <class T> using Same = Pair<T>;
  Pair<long> make(A a) const { return Pair<long>(a, 7); }
  template <class T> static T second(Pair<T> p) { return p.b; }
};
template <class A> struct Alloc {
  using value_type = A;
  template <class U> struct rebind { using other = Alloc<U>; };
};
template <class A, class U> using Rebound = typename A::template rebind<U>::other;
struct Derived : Plain {
  Box<short> inherited{5};
};
template <class T> struct Uses : Derived {
  typename Derived::template Box<T> b{8};
};
int cpp_test_entry() {
  Plain p;
  Plain::Row<char> row{{1, 2, 3}};
  Plain::Declared<short> declared{9};
  printf("%d %d %d %d %d\n", p.own.twice(), Plain::Box<long>{6}.twice() == 12, row.v[2], Plain::Row<int, 5>::size, declared.size());
  Outer<int> o;
  Outer<int>::Pair<char> pair(3, 4);
  printf("%ld %d %d %d\n", pair.sum<long>(), Outer<int>::Pair<char>::sizes(), Outer<int>::Pair<char *>::sizes(), Outer<short>::Pair<long>::sizes());
  printf("%ld %d\n", o.make(5).sum<long>(), Outer<int>::second(Outer<int>::Same<short>(1, 2)));
  printf("%d %d\n", pair == Outer<int>::Pair<char>(3, 4), Outer<char>::Count<int, int, long>::value);
  printf("%zu %zu\n", sizeof(Rebound<Alloc<char>, long>::value_type), sizeof(Rebound<Alloc<long>, short>::value_type));
  printf("%d %d\n", Derived().inherited.twice(), Uses<int>().b.v);
  return recorded();
}
'''),
    ('iterator', 2079717666, r'''
#include <type_traits>
''' + RECORDER + r'''
template <class T> class Table {
  T items[4];
 public:
  explicit Table(T first) : items{first, T(first + 1), T(first + 2), T(first + 3)} {}
  template <class V> struct Iterator {
    V *at = nullptr;
    Iterator() = default;
    Iterator(V *p) : at(p) {}
    friend bool operator==(const Iterator &a, const Iterator &b) { return a.at == b.at; }
    friend bool operator!=(const Iterator &a, const Iterator &b) { return !(a == b); }
    Iterator &operator++() { ++at; return *this; }
    Iterator operator++(int) { Iterator old(*this); ++*this; return old; }
    V &operator*() const { return *at; }
    template <class Target = const V, class = std::enable_if_t<!std::is_same_v<Target, V>>>
    operator Iterator<Target>() const { return {at}; }
  };
  using iterator = Iterator<T>;
  using const_iterator = Iterator<const T>;
  iterator begin() { return {items}; }
  iterator end() { return {items + 4}; }
  const_iterator begin() const { return {items}; }
  const_iterator end() const { return {items + 4}; }
};
static int distance(Table<int>::const_iterator from, Table<int>::const_iterator to) {
  int n = 0;
  for (; from != to; from++) ++n;
  return n;
}
int cpp_test_entry() {
  Table<int> t(5);
  const Table<int> &c = t;
  for (int &v : t) v *= 2;
  int sum = 0;
  for (const int &v : c) sum += v;
  Table<int>::iterator i = t.begin();
  ++i;
  Table<int>::const_iterator k = i;
  printf("%d %d %d %d\n", sum, *k, distance(i, t.end()), distance(c.begin(), k));
  return recorded();
}
'''),
    ('arguments', 1478811753, r'''
''' + RECORDER + r'''
template <class A> struct Left {
  template <class T> struct Size { static constexpr int value = sizeof(A) * 10 + sizeof(T); };
  template <class T> using Alias = Size<T *>;
  template <class T> struct Deep { template <class U> struct Size { static constexpr int value = sizeof(A) * 100 + sizeof(T) * 10 + sizeof(U); }; };
  static constexpr int number = sizeof(A);
};
struct Right { template <class T> struct Size { static constexpr int value = sizeof(T); }; };
template <template <class> class C> int of() { return C<int>::value; }
template <int N> int number() { return N; }
template <template <class> class C> struct Holder { C<short> *p = nullptr; int value() const { return C<short>::value; } };
struct regular {
  template <class T> class modifier {
   public:
    int doubled() const { return static_cast<const T *>(this)->v * 2; }
  };
};
struct ordered { template <class T> class modifier; };
template <class T> class ordered::modifier {
 public:
  friend bool operator<(const T &a, const T &b) { return a.v < b.v; }
};
template <class T, class Tag, class... M> struct strong : M::template modifier<strong<T, Tag, M...>>... {
  T v;
  explicit strong(T x) : v(x) {}
};
using width = strong<int, struct width_tag, regular, ordered>;
using height = strong<int, struct height_tag, regular>;
static int kind(width) { return 1; }
static int kind(height) { return 2; }
int cpp_test_entry() {
  printf("%d %d %d\n", of<Left<char>::template Size>(), of<Left<long>::Size>(), of<Right::Size>());
  printf("%d %d %d\n", of<Left<char>::Alias>(), of<Left<char>::Deep<short>::Size>(), number<Left<short>::number>());
  printf("%d\n", Holder<Left<int>::Size>().value());
  printf("%d %d %d %d\n", width(4).doubled(), width(4) < width(5), kind(width(1)), kind(height(1)));
  return recorded();
}
'''),
    ('unions', 489062126, r'''
''' + RECORDER + r'''
template <class A, class B> union Either { A a; B b; };
template <class A> union Either<A, void> { A a; unsigned char bytes[sizeof(A)]; };
template <class T> union Later;
template <class T> union Later { T v; char c; };
template <class T> struct Entry {
  signed char distance = -1;
  union { T value; };
  struct { T low; int high; } range;
  Entry() {}
  Entry(T v) : distance(1), value(v) { range.low = v; range.high = 9; }
  T get() const { return value + range.low; }
  auto &all() { return range; }
};
template <class T> int size(T &) { return sizeof(T); }
int cpp_test_entry() {
  Either<int, long> e;
  e.b = 5;
  Either<unsigned, void> bytes;
  bytes.a = 0x01010101;
  Later<int> l;
  l.v = 7;
  printf("%zu %ld %d %d\n", sizeof(e), e.b, bytes.bytes[2], l.v);
  Entry<int> a(4), b(a);
  Entry<long> c(6);
  b.value = 8;
  printf("%d %d %ld %d\n", a.get(), b.get(), c.get(), b.distance);
  printf("%d %d %d\n", size(a.all()), size(c.all()), a.range.high);
  return recorded();
}
'''),
)
INVALID = (
    'template <class T> struct S { template <class T> struct X {}; }; S<int> s;',
    'template <class T> struct S { template <class T> int f() { return 1; } }; S<int> s;',
    'template <int N> struct S { template <int N> using X = int; }; S<1> s;',
    'template <class T> struct S { template <template <class T> class C> int f() { return 1; } }; S<int> s;',
    'struct S { template <class T> struct S {}; };',
    'struct S { template <class T> struct X {}; template <class T> struct X {}; };',
    'struct S { int X; template <class T> struct X {}; };',
    'class S { template <class T> struct X {}; }; S::X<int> x;',
    'template <class T> union V; template <class T> struct V {};',
    'template <class T> struct V; template <class T> union V<T *> { T a; };',
    'template <template <class> class C> int f() { return 1; } template <class A> struct R { template <class T, class U> struct X {}; }; int g() { return f<R<int>::X>(); }',
    'union u { int a; }; template <class T> struct N { T v; }; N<struct u> g;',
)
GAPS = (
    ('template <class A> struct S { template <class T> struct X; }; template <class A> template <class T> struct S<A>::X { T v; }; S<int>::X<int> x;', 'cpp.unsupported.templates'),
    ('template <class T> struct N { T *v; }; int f() { N<struct local> n; return 1; }', 'cpp.unsupported.classes'),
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
