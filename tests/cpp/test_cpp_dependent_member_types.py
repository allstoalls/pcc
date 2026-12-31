"""Member types of dependent member types in signatures.

N4659 [temp.res]/3, [temp.names]/4, [temp.dep.type]. Their symbol names follow the Itanium C++ ABI 5.1.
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
    ('types-of-types', 7044848, r'''
struct Box {
  using value = long;
  struct inner {
    using value = short;
    struct deep {
      int d;
    };
  };
  template <class U, int N = 2>
  struct arr {
    U u[N];
    using value = U;
  };
  template <class U>
  using ptr = U *;
};
template <class T>
struct id {
  using type = T;
  template <class U>
  using with = U;
};
template <class T>
using nested = typename id<T>::type::inner::value;
template <class T>
nested<T> chained(T) {
  return 7;
}
template <class T>
typename id<T>::type::inner::deep deep(T, typename id<T>::type::value v) {
  return {int(v) + 1};
}
template <class T>
typename T::template arr<int, 3> make(T, int a) {
  return {{a, a + 1, a + 2}};
}
template <class T>
typename id<T>::type::template arr<char>::value first(T, typename id<T>::type::template arr<char> *p) {
  return p->u[0];
}
template <class T>
typename id<T>::template with<long> wide(T) {
  return sizeof(typename id<T>::template with<long>);
}
template <class T, class V>
V load(T, typename T::template ptr<V> p) {
  return *p;
}
template <class T, class R = typename id<T>::type::inner::value>
R shorter(T, int v) {
  return v;
}
template <class T>
int pick(T, typename id<T>::type::missing *) {
  return 1;
}
template <class T>
int pick(T, ...) {
  return 2;
}
template <class T, class F = T()>
struct call {
  F *f;
  T run() { return f(); }
};
template <class T, class F = int(T, long) noexcept>
struct call2 {
  F *f;
};
static int five() { return 5; }
static int add(char a, long b) noexcept { return a + b; }
int cpp_test_entry() {
  Box b;
  Box::arr<char> chars{{'q', 'r'}};
  int k = 40;
  int r = chained(b) * 100 + sizeof(chained(b));
  r = r * 10 + deep(b, 6).d;
  r = r * 10 + make(b, 1).u[2] + sizeof(make(b, 1));
  r = r + first(b, &chars) + wide(b) + load<Box, int>(b, &k) + pick(b, nullptr);
  r = r * 10 + shorter(b, 65537 + 3);
  call<int> c{five};
  call2<char> d{add};
  return r * 10 + c.run() + d.f(1, 2);
}
'''),
)
VALID = (
    'template <class T> struct A { using t = T; }; struct P { using f = int; }; template <class T> using K '
    '= typename A<T>::t::f; template <class T> K<T> h(T) { return 3; } int g() { return h(P()); }',
    'template <class T> struct A { using t = T; }; struct P { using f = int; }; template <class T> '
    'typename A<T>::t::f h(T) { return 3; } int g() { return h(P()); }',
    'template <class T> struct A { using t = T; }; struct P { using f = int; }; template <class T> struct '
    'C { static const int c = 1; }; template <class T> struct Rc { using type = T; }; template <class T> '
    'using Rt = typename Rc<T>::type; template <class T> using K = Rt<typename A<T>::t::f>; template '
    '<class T, class U = C<K<T>>> int h(T) { return U::c; } int g() { return h(P()); }',
    'template <class T> struct Al {}; template <class T, class A = Al<T>> struct V { V(T, T) {} V(const V '
    '&) {} }; int g() { V v(1, 2); V w(v); return 0; }',
    'template <class T> struct Tr {}; template <class T> struct Tr<T *> { using x = T; }; template <class '
    'T> struct Al {}; template <class T, class A = Al<T>> struct V { V(int, T) {} template <class I> V(I, '
    'I, const A & = A()) {} }; template <class I, class A = Al<typename Tr<I>::x>, class = typename '
    'Tr<I>::x> V(I, I, A = A()) -> V<typename Tr<I>::x, A>; int g() { int k[2]; V v(1, 2L); V w(v); V z(k, '
    'k + 2); V<int> &q = z; return 0; }',
    '#include <vector>\nint g() { std::vector v{1, 2, 3}; return v[1]; }',
    '#include <vector>\nint g() { std::vector v{1, 2, 3}; std::vector w(v); return v[1]; }',
    '#include <vector>\nint g() { int k[] = {1, 2}; std::vector y(k, k + 2); return y[1]; }',
    "#include <vector>\nint g() { std::vector y(3, 'a'); return y[1]; }",
    'template <class T> struct A { using t = T; }; struct P { using f = int; struct Q { using f = long; }; '
    '}; template <class T> typename A<T>::t::Q::f h(T, typename A<T>::t::f *) { return 3; } int g() { '
    'return h(P(), nullptr); }',
    'template <class T> struct A { using t = T; }; struct P { template <class U> struct f { U u; }; }; '
    'template <class T> typename A<T>::t::template f<int> h(T) { return {3}; } int g() { return h(P()).u; }',
    'template <class T> struct A { using t = T; }; struct P { int f; }; template <class T> int h(int '
    'A<T>::t::*p, T t) { return t.*p; } int g() { return h<P>(&P::f, P{3}); }',
    'template <class T> struct A { using t = T; }; struct P { using f = int; }; template <class T, class U '
    '= typename A<T>::t::f> int h(T) { return sizeof(U); } template <class T> int k(T, typename A<T>::t::g '
    '* = nullptr) { return 1; } template <class T> int k(T, ...) { return 2; } int g() { return h(P()) + '
    'k(P()); }',
    'struct P { template <class U> struct f { U u; }; }; template <class T> typename T::template f<int> '
    'h(T) { return {3}; } int g() { return h(P()).u; }',
    'struct P { template <class U> struct f { U u; }; }; template <class T> struct A { using t = T; '
    'template <class U> struct f { U u; }; }; template <class T> typename A<T>::template f<int> h(T) { '
    'return {3}; } int g() { return h(P()).u; }',
    'struct P { template <class U> struct f { U u; }; }; template <class T> int h(T, typename T::template '
    'f<int> *) { return 3; } int g() { return h(P(), nullptr); }',
    'struct P { template <class U> struct f { U u; }; }; template <class T> struct A { using t = T; '
    'template <class U> struct f { U u; }; }; template <class T> int h(T, typename A<T>::template f<int> '
    '*) { return 3; } int g() { return h(P(), nullptr); }',
    'struct P { template <class U> struct f { U u; }; }; template <class T> struct A { using t = T; '
    'template <class U> struct f { U u; }; }; template <class T> int h(T, typename A<T>::t::template '
    'f<int> *) { return 3; } int g() { return h(P(), nullptr); }',
    'struct P { template <class U> struct f { using r = U; }; }; template <class T> typename T::template '
    'f<int>::r h(T) { return {3}; } int g() { return h(P()); }',
    'template <class T> struct Tr {}; template <class T> struct Tr<T *> { using x = T; }; template <class '
    'I, class = typename Tr<I>::x> int h(I) { return 1; } int g() { int k[2]; return h(k); }',
    'template <class T> struct Tr {}; template <class T> struct Tr<T *> { using x = T; }; template <class '
    'T> struct Al { T t; }; template <class I, class A = Al<typename Tr<I>::x>> int h(I) { return '
    'sizeof(A); } int g() { int k[2]; return h(k); }',
    'template <class T> struct Tr {}; template <class T> struct Tr<T *> { using x = T; }; template <class '
    'T> struct Al {}; template <class T, class A = Al<T>> struct V { V(int, T) {} template <class I> V(I, '
    'I, const A & = A()) {} }; int g() { int k[2]; V<int> z(k, k + 2); return 0; }',
    'template <class T> struct Al {}; template <class T, class A = Al<T>> struct V { V(int, T) {} template '
    '<class I> V(I, I, const A & = A()) {} }; int g() { V v(1, 2L); return 0; }',
    'template <class T> struct Al {}; template <class T, class A = Al<T>> struct V { V(int, T, const A & = '
    'A()) {} }; int g() { V v(1, 2L); return 0; }',
    'template <class T> struct Al {}; template <class T, class A = Al<T>> struct V { V(int, T, A = A()) {} '
    '}; int g() { V v(1, 2L); return 0; }',
    'template <class T> struct Al {}; template <class T, class A = Al<T>> int f(int, T, A = A()) { return '
    'sizeof(T); } int g() { return f(1, 2L); }',
    'template <class T> struct Al {}; template <class T, class A = Al<T>> int f(int, T, const A & = A()) { '
    'return sizeof(T); } int g() { return f(1, 2L); }',
    'struct P { template <class U, int N> struct f { U u; struct r { int a; }; }; struct q { struct s { '
    'int b; }; }; }; template <class T> int h(T, typename T::template f<int, 3> *, typename T::template '
    'f<T, 3>::r *, typename T::template f<int, 3>::r *, typename T::q::s *) { return 3; } int g() { return '
    'h(P(), nullptr, nullptr, nullptr, nullptr); }',
    'struct P { template <class U, int N> struct f { U u; struct r { int a; }; }; struct q { struct s { '
    'int b; }; }; }; template <class T> struct A { using t = T; }; template <class T> int h(T, typename '
    'A<T>::t::template f<int, 3> *, typename A<T>::t::template f<T, 3>::r *, typename A<T>::t::q::s *, '
    'typename A<T>::t::q *) { return 3; } int g() { return h(P(), nullptr, nullptr, nullptr, nullptr); }',
    'struct P { template <class U> using f = U; template <class U> struct k { U u; }; }; template <class '
    'T, class V> int h(T, V, typename T::template f<V> *, typename T::template k<V *> *, typename '
    'T::template k<typename T::template f<V>> *) { return 3; } int g() { return h(P(), 1, nullptr, '
    'nullptr, nullptr); }',
    'struct P { struct q { using t = q; struct s { int b; }; }; }; template <class T> int h(T, typename '
    'T::q *, typename T::q::s *, typename T::q *, typename T::q::t *, typename T::q::t::s *, typename '
    'T::q::t *, typename T::q::s *) { return 3; } int g() { return h(P(), nullptr, nullptr, nullptr, '
    'nullptr, nullptr, nullptr, nullptr); }',
)
INVALID = (
    ('template <class T> struct Al {}; template <class T, class A> struct V { V(T, A) {} }; template '
     '<class T, class A = Al<T>> V(int, T, A = A()) -> V<T, A>; int g() { V v(1, 2L); return 0; }',
     'cpp.no-viable-overload'),
)
GAPS = (
    ('template <class T> struct Al {}; template <class T, class A = Al<T>> struct V { V(T, T) {} V(const V '
     '&) {} }; template <class I, class A = Al<typename I::x>> V(I, I, A = A()) -> V<typename I::x, A>; '
     'struct S { using x = int; operator int(); }; int g() { V v(1, 2); V w(v); V z(S(), S()); return 0; }',
     'cpp.unsupported.block-function-declarations'),
    ('template <class T> struct A { using t = T; }; struct P { int f; }; template <class T> int h(int '
     'typename A<T>::t::*p, T t) { return t.*p; } int g() { return h<P>(&P::f, P{3}); }',
     'cpp.unsupported.templates'),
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
