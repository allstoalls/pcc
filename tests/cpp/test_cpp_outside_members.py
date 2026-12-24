"""Members of class templates and of their specializations that are defined after the class.

N4659 [temp.mem.func], [temp.static], [temp.mem], [temp.expl.spec]/5,14, [temp.explicit]/10,
[temp.param]/10-12, [dcl.align], [class.static.data] with thread_local.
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
    ('functions', 73836728, r'''
#include <type_traits>
#include <stdio.h>
''' + RECORDER + r'''
template <class T> struct Counted {
  Counted(int v);
  Counted();
  ~Counted();
  Counted &operator=(const Counted &other);
  Counted &operator+=(T v);
  bool operator==(const Counted &other) const;
  T operator()(T a) const;
  operator int() const;
  auto twice() const -> T;
  T *address() noexcept;
  T unused();
  static int size(int extra);
  static int live;
  T n;
};
int early(Counted<int> &c) { return c.twice() + Counted<int>::live; }
template <class T> int Counted<T>::live = 0;
template <class T> Counted<T>::Counted(int v) : n(v) { ++live; }
template <class T> Counted<T>::Counted() : Counted(5) {}
template <class U> Counted<U>::~Counted() { --live; }
template <class U> Counted<U> &Counted<U>::operator=(const Counted<U> &other) { U sum = other.n + 1; n = sum; return *this; }
template <class T> Counted<T> &Counted<T>::operator+=(T v) { n += v; return *this; }
template <class T> bool Counted<T>::operator==(const Counted &other) const { return n == other.n; }
template <class T> T Counted<T>::operator()(T a) const { return n * a; }
template <class T> Counted<T>::operator int() const { return (int)n; }
template <class T> auto Counted<T>::twice() const -> T { return n + n; }
template <class T> T *Counted<T>::address() noexcept { return &n; }
template <class T> T Counted<T>::unused() { return T::missing; }
template <class T> inline int Counted<T>::size(int extra) { return (int)sizeof(T) + extra; }

template <class T, bool Large = (sizeof(T) > 4)> struct Kind { int f(); };
template <class T> struct Kind<T, false> { int f(); int g(); };
template <class T> struct Kind<T *, true> { int f(); };
template <class T, bool Large> int Kind<T, Large>::f() { return 1; }
template <class T> int Kind<T, false>::f() { return 2; }
template <class T> int Kind<T, false>::g() { return f() + 1; }
template <class U> int Kind<U *, true>::f() { return (int)sizeof(U) * 10; }

namespace outer {
template <class T> struct Box {
  template <class U> T add(U u);
  template <class U> static int bytes(U u);
  template <class A, class B> static int same(A *a, B *b, std::enable_if_t<std::is_same_v<std::remove_const_t<A>, B>> * = nullptr);
  static const int width;
  T n;
};
int offset = 3;
}
template <class T> template <class U> T outer::Box<T>::add(U u) { return n + u + offset; }
template <class T> template <class U> int outer::Box<T>::bytes(U) { return sizeof(U) + sizeof(T); }
template <class T> template <class A, class B>
int outer::Box<T>::same(A *a, B *b, std::enable_if_t<std::is_same_v<std::remove_const_t<A>, B>> *) { return *a + *b; }
template <class T> const int outer::Box<T>::width = sizeof(T);

template <class T> struct Shape { virtual T area(); virtual ~Shape(); T side = 4; };
template <class T> T Shape<T>::area() { return side; }
template <class T> Shape<T>::~Shape() { printf("shape\n"); }
template <class T> struct Square : Shape<T> { T area() override; };
template <class T> T Square<T>::area() { return this->side * Shape<T>::area(); }

int cpp_test_entry() {
  {
    Counted<int> a(3), b;
    printf("%d %d %d\n", (int)a, (int)b, Counted<int>::live);
    a = b;
    a += 4;
    printf("%d %d %d %d\n", a(3), a == b, a.twice(), *a.address());
    printf("%d %d\n", early(a), Counted<char>::size(3));
    Counted<double> d(2);
    printf("%d %d\n", (int)d(1.5), Counted<double>::live);
  }
  printf("%d %d\n", Counted<int>::live, Counted<double>::live);
  printf("%d %d %d %d\n", Kind<long>().f(), Kind<int>().f(), Kind<char>().g(), Kind<short *>().f());
  outer::Box<int> box{4};
  int one = 1;
  const int two = 2;
  printf("%d %d %d %d\n", box.add('\1'), outer::Box<char>::bytes(2.0), outer::Box<int>::same(&two, &one), outer::Box<double>::width);
  Shape<int> *shape = new Square<int>;
  printf("%d\n", shape->area());
  delete shape;
  return recorded();
}
'''),
    ('objects-and-specializations', 652558244, r'''
#include <stdio.h>
''' + RECORDER + r'''
struct Pair { int a, b; };
int number = 6;
template <class T> struct Table {
  static Pair pair;
  static T values[3];
  static const char *name;
  static const char *names[2];
  static T *place;
  static T value;
  static double real;
  static thread_local int local;
  static thread_local Pair both;
};
template <class T> Pair Table<T>::pair = {1, 2};
template <class T> T Table<T>::values[3] = {1, 2, 3};
template <class T> const char *Table<T>::name = "ab";
template <class T> const char *Table<T>::names[2] = {"x", "yz"};
template <class T> T *Table<T>::place = &Table<T>::value;
template <class T> T Table<T>::value = 7;
template <class T> double Table<T>::real = 2.5;
template <class T> thread_local int Table<T>::local = 8;
template <class T> thread_local Pair Table<T>::both = {3, 4};
struct Plain { static thread_local int count; thread_local static const char *text; static int next() { return ++count; } };
thread_local int Plain::count = 5;
thread_local const char *Plain::text;

template <class T> struct Full { int f() { return 0; } };
template <> struct Full<int> {
  Full(int);
  Full();
  ~Full();
  int f();
  static int g(int);
  bool operator==(int) const;
  int k;
};
int Full<int>::f() { return g(1); }
Full<int>::Full(int a) : k(a) {}
inline Full<int>::Full() : Full(3) {}
Full<int>::~Full() { number = k; }
int Full<int>::g(int a) { return a + 1; }
bool Full<int>::operator==(int a) const { return k == a; }

template <class T> struct Replaced { int f() { return 0; } int g(); int h(); static int k; };
template <class T> int Replaced<T>::h() { return 7; }
template <> int Replaced<int>::k = 6;
template <> inline int Replaced<int>::g() { return k; }
template <> int Replaced<int>::f() { return g() + 2; }
template <> int Replaced<int>::h() { return 1; }
template <class T> int Replaced<T>::g() { return T::missing; }

template <class T> struct Whole { T f(); T g() { return n; } T undefined(); static int k; T n; };
template <class T> T Whole<T>::f() { return n + 1; }
template <class T> int Whole<T>::k = 3;
template class Whole<int>;
extern template struct Whole<short>;

template <class T, unsigned N> struct Storage;
template <class T> struct Best { static constexpr unsigned value = 64 / sizeof(T); };
template <class T, unsigned N = Best<T>::value> struct Storage { alignas(T) char bytes[N * sizeof(T)]; };
template <class T> struct alignas(T) Storage<T, 0> {};
template <class T> struct alignas(2 * sizeof(T)) Wide { T t; };
struct alignas(64) Line { char c; int at() const { return (int)((unsigned long)this % 64); } };
Line line_of(int c) { Line l{(char)c}; return l; }
static Line fixed;
int depth(int n) { char c[16]; c[0] = n; Line l{1}; int s = l.at() + line_of(n).at(); return n ? s + depth(n - 1) + c[0] - n : s; }

int cpp_test_entry() {
  Table<int>::pair.a = 5;
  ++*Table<int>::place;
  printf("%d %d %d\n", Table<int>::pair.a, Table<char>::pair.a, Table<int>::pair.b);
  printf("%d %s %s %d %d\n", Table<char>::values[2], Table<int>::name, Table<int>::names[1], Table<int>::value, (int)(Table<int>::real * 2));
  Table<int>::local++;
  printf("%d %d %d\n", Table<int>::local, Table<char>::local, Table<int>::both.b);
  Plain::next();
  printf("%d %d\n", Plain::next(), Plain::text == nullptr);
  {
    Full<int> full;
    printf("%d %d %d\n", full.f(), full == 3, Full<char>().f());
  }
  printf("%d\n", number);
  Replaced<int> replaced;
  printf("%d %d %d %d\n", replaced.f(), replaced.h(), Replaced<char>().f(), Replaced<char>().h());
  Whole<char> whole{2};
  printf("%d %d\n", whole.f(), Whole<int>::k);
  printf("%d %d %d %d\n", (int)sizeof(Storage<int>), (int)sizeof(Storage<double, 0>), (int)alignof(Storage<short, 0>), (int)sizeof(Storage<char, 3>));
  printf("%d %d %d %d\n", (int)alignof(Wide<int>), (int)alignof(Line), fixed.at(), depth(5));
  return recorded();
}
'''),
)
INVALID = (
    'template<class T> struct C { T n; }; template<class T> T C<T>::get(int k) { return n + k; }',
    'template<class T> struct C { T get(); }; template<class T> T C<T>::get(int k) { return k; } C<int> c;',
    'template<class T> struct C { T get(); }; template<class T> T C<T>::get() { return 1; } template<class T> T C<T>::get() { return 1; } C<int> c;',
    'template<class T> struct C { T get() { return 0; } }; template<class T> T C<T>::get() { return 1; } C<int> c;',
    'namespace a { template<class T> struct C { T get(); }; } namespace b { template<class T> T a::C<T>::get() { return 1; } }',
    'template<class T> struct C { static T n; }; template<class T> T C<T>::n = 1; template<class T> T C<T>::n = 2; C<int> c;',
    'template<class T> struct C { T n; }; template class C<int>; template class C<int>;',
    'template<class T> struct C { T f(); }; int C<int>::f() { return 1; }',
    'template<class T> struct C { T f(); }; template<> struct C<int> { int f(); }; template<> int C<int>::f() { return 1; }',
    'template<class T> struct C { T f() { return 0; } }; int g() { return C<int>().f(); } template<> int C<int>::f() { return 1; }',
    'struct S { static thread_local int a; }; int S::a = 5;',
    'struct S { static int a; }; thread_local int S::a = 5;',
    'struct S { thread_local int f(); };',
    'struct S { thread_local int f; };',
    'template<class T, class U = int> struct V; template<class T, class U = int> struct V { };',
    'template<class T, class U> struct V; template<class T = int, class U> struct V { };',
    'template<class T> struct alignas(3) S { T t; }; S<int> s;',
)
GAPS = (
    ('int f(); template<class T> struct C { static int p; }; template<class T> int C<T>::p = f(); int g() { return C<int>::p; }', 'cpp.unsupported.dynamic-initialization'),
    ('int f(); struct S { static thread_local int a; }; thread_local int S::a = f();', 'cpp.unsupported.dynamic-initialization'),
    ('template<class T> struct C { T f(); }; template<> int C<int>::f();', 'cpp.unsupported.explicit-specialization'),
    ('template<class T> struct C { C(); }; template<class T> C<T>::C() = default; C<int> c;', 'cpp.unsupported.inline-member-functions'),
    ('template<class T> struct C { template<class U> int f(U); }; template<class A> template<class U> int C<A>::f(U) { return 1; } C<int> c;', 'cpp.unsupported.class-templates'),
    ('template<class T> struct C { template<class... U> int f(U...); }; template<class T> template<class... U> int C<T>::f(U...) { return 1; } C<int> c;', 'cpp.unsupported.class-templates'),
    ('template<class... T> struct C { int f(); }; template<class... T> int C<T...>::f() { return 1; } C<int> c;', 'cpp.unsupported.class-templates'),
    ('template<class T> struct C { constexpr int f() const; }; template<class T> constexpr int C<T>::f() const { return 1; } C<int> c;', 'cpp.unsupported.inline-member-declarations'),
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
