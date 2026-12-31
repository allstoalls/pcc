"""Constructor and conversion templates that are declared first.

N4659 [temp.mem], [class.ctor], [class.conv.fct].
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

# The Linux artifacts are only linked, not run: their library functions trap.
LIBRARY = TRAPPING_LIBRARY + ''.join('.globl %s\n%s:\n  ud2\n' % (name, name) for name in (
    '_ZdlPvSt11align_val_t', '_ZnwmSt11align_val_t', 'free', 'malloc', 'strcpy', 'strlen'))

PROGRAMS = (
    ('constructor-templates', 3073224, r'''
template <class T>
struct Same {
  typedef T type;
};
typedef void (*Thunk)();
int used = 0;
struct Cond {
  template <class T>
  Cond(bool (*f)(T *), T *arg);
  template <class T, class = void>
  Cond(bool (*f)(T *), typename Same<T>::type *arg);
  template <class T>
  Cond(T *object, bool (Same<T>::type::*method)());
  template <class T>
  Cond(const T *object, bool (Same<T>::type::*method)() const);
  template <class T>
  explicit Cond(const T *obj) : Cond(obj, static_cast<bool (T::*)() const>(&T::operator())) {}
  explicit Cond(const bool *flag);
  bool eval() const { return call(this); }
  bool (*call)(const Cond *);
  void *arg;
  Thunk store;
  long member[2];
  template <class T>
  static bool cast_call(const Cond *c) {
    return ((bool (*)(T *))c->store)(static_cast<T *>(c->arg));
  }
  template <class T, class M>
  static bool cast_method(const Cond *c) {
    M m;
    char *to = (char *)&m;
    const char *from = (const char *)c->member;
    for (unsigned i = 0; i < sizeof(m); i++) to[i] = from[i];
    return (static_cast<T *>(c->arg)->*m)();
  }
  template <class M>
  void keep(M m) {
    char *to = (char *)member;
    const char *from = (const char *)&m;
    for (unsigned i = 0; i < sizeof(m); i++) to[i] = from[i];
  }
};
struct Base {
  int n;
  bool odd() { return n & 1; }
  bool big() const { return n > 100; }
  bool operator()() const { return n == 7; }
};
struct Derived : Base {};
bool positive(const int *p) { return *p > 0; }
bool even(Base *b) { return b->n % 2 == 0; }
Cond early(Base *b) { return Cond(even, b); }
template <class T>
inline Cond::Cond(bool (*f)(T *), T *arg)
    : call(&cast_call<T>), arg(const_cast<void *>(static_cast<const void *>(arg))), store((Thunk)f) {
  used += 1;
}
template <class T, class>
inline Cond::Cond(bool (*f)(T *), typename Same<T>::type *arg) : Cond(f, arg) {
  used += 10;
}
template <class T>
inline Cond::Cond(T *object, bool (Same<T>::type::*method)())
    : call(&cast_method<T, decltype(method)>), arg(object), store(nullptr) {
  keep(method);
  used += 100;
}
template <class T>
inline Cond::Cond(const T *object, bool (Same<T>::type::*method)() const)
    : call(&cast_method<const T, decltype(method)>),
      arg(reinterpret_cast<void *>(const_cast<T *>(object))),
      store(nullptr) {
  keep(method);
  used += 1000;
}
Cond::Cond(const bool *flag) : call(nullptr), arg((void *)flag), store(nullptr) {}
int cpp_test_entry() {
  int i = 3, j = -3;
  Base b;
  b.n = 7;
  Derived d;
  d.n = 102;
  const Base &cb = b;
  int r = Cond(positive, (const int *)&i).eval();
  r = r * 2 + Cond(positive, &j).eval();
  r = r * 2 + early(&b).eval();
  r = r * 2 + Cond(even, &d).eval();
  r = r * 2 + Cond(&b, &Base::odd).eval();
  r = r * 2 + Cond(&d, &Base::odd).eval();
  r = r * 2 + Cond(&cb, &Base::big).eval();
  r = r * 2 + Cond(&d, &Base::big).eval();
  r = r * 2 + Cond(&cb).eval();
  return r * 10000 + used;
}
'''),
    ('conversion-functions-by-name', 209552, r'''
struct B {
  long v;
  operator long() const { return v; }
};
struct S : B {
  int i;
  operator int() { return i; }
  operator int() const { return i + 100; }
  explicit operator bool() const { return i > 2; }
  operator int &() { return i; }
  operator const char *() const { return "xyz"; }
  template <class T>
  operator T *() {
    return reinterpret_cast<T *>(&i);
  }
  static S make(int k) {
    S s;
    s.v = k;
    s.i = k + 1;
    return s;
  }
};
enum E { e0, e5 = 5 };
struct F {
  operator E() const { return e5; }
  operator B() const {
    B b;
    b.v = 77;
    return b;
  }
};
template <class T>
T &&dv();
template <class T>
struct Q {
  T t;
  operator T() const { return t; }
};
template <class T, class U>
char has(char (*)[sizeof(dv<T>().operator U())]);
template <class T, class U>
long has(...);
template <class T, class U>
U conv(const T &t) {
  return t.operator U();
}
int cpp_test_entry() {
  S s;
  s.v = 40;
  s.i = 7;
  const S c = S::make(3);
  S *p = &s;
  F f;
  int r = s.operator int() + c.operator int() * 2 + (int)s.operator long() * 3 + (int)p->operator long() * 5 +
          c.operator bool() * 7;
  s.operator int &() = 9;
  r = r * 10 + s.i + p->operator int &() + c.operator const char *()[1];
  r = r * 3 + *s.operator int *() + f.operator E() * 11 + (int)f.operator B().v + (int)S::make(5).operator long() +
      S::make(8).operator int();
  r = r * 10 + sizeof(has<S, long>(0)) * 4 + sizeof(has<S, F>(0)) + sizeof(has<int, int>(0));
  Q<int> q = {12};
  r += conv<Q<int>, int>(q) * 100 + conv<B, long>(s) * 1000 + q.operator int();
  return r;
}
'''),
)
VALID = (
    'struct S { template <class T> S(T); }; S s(4);',
    'struct S { template <class T> S(T, int = 3); }; template <class T> S::S(T, int) {} S s(4);',
    'namespace n { struct S { template <class T> S(T); }; } template <class T> n::S::S(T) {} n::S s(4);',
    'struct S { int v; template <class T> S(T); private: struct In { int k; }; template <class T> S(T, '
    'In); }; template <class T> S::S(T t, In i) : v(t + i.k) {} template <class T> S::S(T t) : S(t, In{2}) '
    '{} int f() { return S(3).v; }',
    'struct S { template <class T, class = void> S(T, long); template <class T> S(T, int); }; template '
    '<class T, class> S::S(T, long) {} template <class T> S::S(T, int) {}',
    'struct S { S(S &&) = default; template <class... T> S(T...); int v; }; template <class... T> '
    'S::S(T... t) : v((0 + ... + t)) {} int f() { return S(1, 2L).v; }',
    'struct S { template <class T> S(T) noexcept(sizeof(T) == 4); int v; }; template <class T> S::S(T t) '
    'noexcept(sizeof(T) == 4) : v((int)t) {} static_assert(noexcept(S(1)) && !noexcept(S(1L)), "");',
    'struct S { template <class T> constexpr S(T); int v; }; template <class T> constexpr S::S(T t) : '
    'v((int)t) {} constexpr S s(4); static_assert(s.v == 4, "");',
    'template <class U> struct S { template <class T> S(T); U v; }; template <class U> template <class T> '
    'S<U>::S(T t) : v((int)t) {} int f() { return S<long>(1).v; }',
    'template <class U> struct S { template <class... T> S(U, T...); U v; }; template <class U> template '
    '<class... T> S<U>::S(U u, T... t) : v((u + ... + t)) {} int f() { return S<long>(1, 2, 3).v; }',
    'struct C { template <class T> C(T &&x); int v; }; template <class T> C::C(T &&x) : v(x) {} template '
    'C::C(int &&); template C::C(const int &x); int g() { return C(3).v; }',
    'struct C { template <class T> C(T &&x); int v; }; extern template C::C(int &&x); template <class T> '
    'C::C(T &&x) : v(x) {} int g() { return C(3).v; }',
    'struct C { template <class T> C(T &&x); int v; }; extern template C::C(int &&x); template <class T> '
    'C::C(T &&x) : v(x) {} template C::C(int &&x); int g() { return C(3).v; }',
    'namespace n { class C { template <class T> C(T *x); int v; }; template <class T> C::C(T *x) : v(*x) '
    '{} } template n::C::C(int *x);',
    'namespace n { class C { template <class... T> C(T *... x); int v; }; template <class... T> C::C(T '
    '*... x) : v(sizeof...(T)) {} template C::C(int *, char *); }',
    'struct C { template <class T> C(T *x); struct D { template <class T> D(T x) {} }; }; template '
    'C::D::D(int);',
    'template <class T> struct A { template <class U> A(U u) : v(u) {} T v; }; template A<int>::A(char); '
    "int g() { return A<int>('a').v; }",
    'template <class T> struct A { A(T u) : v(u) {} T v; }; template A<int>::A(int); int g() { return '
    "A<int>('a').v; }",
    'struct Any { template <class T> operator T() const; }; struct P { int a; }; int g() { return '
    'sizeof(P{Any()}); }',
    'struct Any { template <class T> operator T() const; }; int g() { return Any(); }',
    'struct Any { template <class T> constexpr operator T() const; }; int g() { return Any(); }',
    'struct Any { template <class T> operator T *() const; }; int *g() { return Any(); }',
)
INVALID = (
    ('struct S { template <class T> explicit S(T); }; template <class T> explicit S::S(T) {}',
     'cpp.invalid-explicit-constructor'),
    ('struct S { template <class T> S(T); }; template <class T> S::S(T *) {}',
     'cpp.no-matching-member'),
    ('struct S { template <class T> S(T); }; template <class T> S::S(T) {} template <class T> S::S(T) {}',
     'cpp.redefinition'),
    ('struct S { template <class T> S(T); }; template <class T> constexpr S::S(T) {}',
     'cpp.conflicting-constexpr'),
    ('struct S { template <class T> S(T); }; template <class T> S::S(T) noexcept {}',
     'cpp.conflicting-exception-specification'),
    ('struct S { template <class T> S(T); template <class T> S(T); };',
     'cpp.redeclaration'),
    ('struct S { template <class T> S(T); }; template <int N> S::S(int) {}',
     'cpp.no-matching-member'),
    ('struct S { template <class T> S(T); }; template <class T> S::S(T);',
     'cpp.member-definition-required'),
    ('namespace n { struct S { template <class T> S(T); }; } namespace m { template <class T> n::S::S(T) {} }',
     'cpp.member-definition-namespace'),
    ('struct C { template <class T> C(T *x); int v; }; template <class T> C::C(T *x) : v(*x) {} template '
     'C::C(int x);',
     'cpp.no-matching-function'),
    ('struct C { template <class T> C(T *x); int v; }; template C::C(int *x);',
     'cpp.template-definition'),
    ('struct C { template <class T> C(T *x); int v; }; template <class T> C::C(T *x) : v(*x) {} template '
     'C::C(int *x); template C::C(int *x);',
     'cpp.redefinition'),
    ('struct C { C(int); }; template C::C(int);',
     'cpp.invalid-explicit-instantiation'),
)
GAPS = (
    ('struct S { explicit S(int); }; explicit S::S(int) {}',
     'cpp.unsupported.syntax'),
    ('struct A { int k; }; struct S : A { template <class T> S(T, int); int m; }; template <class T> '
     "S::S(T t, int) try : A{(int)t}, m(k) {} catch (...) {} int f() { return S('a', 1).m; }",
     'cpp.unsupported.exceptions'),
    ('struct A { int k; A(int i) : k(i) {} }; struct S : A { S(int); int m; }; S::S(int t) try : A(t), '
     'm(k) {} catch (...) {}',
     'cpp.unsupported.exceptions'),
    ('struct A { int k; A(int i) : k(i) {} }; struct S : A { S(int t) try : A(t), m(k) {} catch (...) {} '
     'int m; };',
     'cpp.unsupported.exceptions'),
    ('struct S { S(int t) try : m(t) {} catch (...) {} int m; };',
     'cpp.unsupported.exceptions'),
    ('struct S { ~S() try {} catch (...) {} int m; };',
     'cpp.unsupported.inline-member-functions'),
    ('struct Any { template <class T> operator T() const; }; template <class T> Any::operator T() const { '
     'return T(7); } int g() { return Any(); }',
     'cpp.unsupported.overload'),
    ('struct Any { template <class T> operator T() const = delete; }; int g() { return Any(); }',
     'cpp.unsupported.member-templates'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=c++17'])),)


def parse(source):
    return CppParser('arm64-apple-darwin').parse(units(source)[0][1])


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
    assert run_reference_cpp((('unit.cpp', source),), tmp_path) == expected


def test_valid_forms_are_accepted():
    refused = []
    for source in VALID:
        try:
            parse(source)
        except CppDiagnostic as error:
            refused.append((str(error), source))
    assert not refused


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_accepts_the_same_forms(tmp_path):
    forms = [(str(index) + '.cpp', source) for index, source in enumerate(VALID)]
    rejected, message = reference_rejects(forms, tmp_path)
    assert not rejected, message


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        parse(source)
    assert caught.value.code == code


@pytest.mark.parametrize('source,code', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, code, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected, message


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        parse(source)
    assert caught.value.code == code
