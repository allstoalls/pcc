"""Deduction guides of the standard containers and value-dependent defaults.

N4659 [over.match.class.deduct], [array.cons], [tuple.cnstr].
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
    ('array-guide', 3278, r'''
typedef __SIZE_TYPE__ sz;
template <class T, sz N>
struct arr {
  T v[N];
  constexpr sz size() const { return N; }
};
template <bool B, class T>
struct en {};
template <class T>
struct en<true, T> {
  typedef T type;
};
template <class T, class U>
struct same {
  static constexpr bool value = false;
};
template <class T>
struct same<T, T> {
  static constexpr bool value = true;
};
template <class T, class... U>
arr(T, U...) -> arr<typename en<(same<T, U>::value && ...), T>::type, 1 + sizeof...(U)>;
int f1() { return 1; }
int f2() { return 2; }
inline auto get() { return arr{f1(), f2(), 7}; }
int cpp_test_entry() {
  auto a = get();
  arr b{1.5, 2.5};
  int s = 0;
  for (int x : a.v) s = s * 10 + x;
  return s * 10 + a.size() + b.size() * 1000 + (int)(b.v[1] * 2);
}
'''),
    ('array-of-classes', 203457, r'''
#include <array>
const int *f1() {
  static int a = 4;
  return &a;
}
const int *f2() {
  static const int b = 5;
  return &b;
}
inline auto get() { return std::array{f1(), f2()}; }
int cpp_test_entry() {
  auto a = get();
  std::array b{1.5, 2.5, 3.5};
  std::array c = {1, 2};
  int s = 0;
  for (auto *x : a) s = s * 10 + *x;
  return s * 10 + a.size() + b.size() * 1000 + (int)(b[1] * 2) + c[1] * 100000;
}
'''),
)
VALID = (
    '#include <array>\n'
    'int g() { std::array a{1, 2}; std::array b = a; std::array c{a}; '
    'static_assert(std::is_same_v<decltype(c), std::array<int, 2>>, ""); return b.size(); }',
    '#include <array>\n'
    'struct A { int x; }; int g() { A x{3}; const A y{4}; std::array a{x, y, A{5}}; return a[2].x; }',
    '#include <array>\nint f1(); int g() { return std::array{f1(), f1()}.size(); }',
    '#include <array>\nint f1(); auto h() { return std::array{f1(), f1(), 3}; } int g() { return h()[2]; }',
    '#include <array>\n'
    'template <class... T> auto h(T... t) { return std::array{t...}; } int g() { return h(1, 2, 3)[2]; }',
    '#include <array>\n'
    'template <class T> auto h(T t) { std::array a{t, t}; return a; } int g() { return h(3)[1]; }',
    '#include <tuple>\nauto f() { return std::tuple(); } static_assert(sizeof(f()) == 1, "");',
    '#include <tuple>\n'
    'auto f(int a, char b) { return std::tuple(a, b); } static_assert(sizeof(f(1, \'a\')) == 8, "");',
    '#include <tuple>\nauto f(int a) { return std::tuple(a); } static_assert(sizeof(f(1)) == 4, "");',
    '#include <tuple>\n'
    'auto f() { return std::tuple("abc", 1); } int g() { return std::get<1>(f()) + std::get<0>(f())[1]; }',
    '#include <tuple>\n'
    'template <class... L> auto f(L... l) { return std::tuple(l...); } int g() { return std::get<1>(f(1, 2)); }',
    '#include <tuple>\n'
    'template <class... L> auto f(L... l) { return std::tuple<L...>(l...); } int g() { return '
    'std::get<1>(f(1, 2)); }',
    '#include <tuple>\n'
    'auto f(std::tuple<int, char> t) { return std::tuple(t); } int g() { return '
    "std::get<0>(f(std::tuple<int, char>(1, 'c'))); }",
    '#include <tuple>\n'
    '#include <utility>\n'
    'auto f(std::pair<int, char> t) { return std::tuple(t); } int g() { return '
    "std::get<0>(f(std::pair<int, char>(1, 'c'))); }",
    'template <class T> struct C { template <class U, class S = C> C(T t, U u, S *s = nullptr) {} T v; }; '
    'int g() { C c(1, 2); return sizeof(c); }',
    '#include <string_view>\n'
    'int f() { std::string_view s("abc"); std::basic_string_view t("abc"); std::basic_string_view u(s); '
    'return t.size() + u.size(); }',
    '#include <mutex>\n'
    'int f(std::mutex &m) { std::lock_guard g(m); return 1; } int h(std::mutex &m) { std::unique_lock '
    'g(m); std::scoped_lock s(m); return 1; }',
    '#include <iterator>\nint g(int *p) { std::reverse_iterator r(p); std::move_iterator m(p); return *m; }',
    '#include <atomic>\nint g() { std::atomic a(3); return a.load(); }',
    'template <class... T> struct C { }; template <class... T, class S = C<T...>> int f(const T &...) { '
    'return sizeof(S); } int g() { return f(1, 2); }',
    'template <class... T> struct C { }; template <class... T, class S = C<T...>, class U = S> int f(const '
    'T &...) { return sizeof(U); } int g() { return f(1, 2); }',
    'template <class T> struct C { T t; }; template <class T, class S = C<T>, int N = sizeof(S)> int '
    'f(const T &) { return N; } static_assert(sizeof(f(1)) == 4, "");',
    'template <bool B, class T = void> struct E {}; template <class T> struct E<true, T> { using type = T; '
    '}; template <class A, class B> struct is { static constexpr bool value = false; }; template <class A> '
    'struct is<A, A> { static constexpr bool value = true; }; template <class A, class B> struct P { A a; '
    'B b; template <class U = A, typename E<is<U, A>::value, int>::type = 0> P(const A &x, const B &y) : '
    "a(x), b(y) {} }; int g() { P p(1, 'a'); return sizeof(p); }",
    'template <class A> struct Alloc {}; template <class T, class A = Alloc<T>> struct V { typedef '
    'unsigned long size_type; typedef T value_type; T *p; V(size_type n, const T &v) {} V(size_type n, '
    'const value_type &v, int) {} explicit V(const A &a) {} V(T *a, T *b) {} }; int g(int *q) { V v(3, '
    "'a'); V w(q, q); V x(3, 1L, 2); return sizeof(*v.p) + sizeof(*w.p) + sizeof(*x.p); }",
    'template <class T> struct Alloc { using value_type = T; }; template <class It, class A = Alloc<int>> '
    'struct R { }; template <class T, class A = Alloc<T>> struct V { T *p; template <class It> V(It a, It '
    'b, const A & = A()) {} }; template <class It, class A = Alloc<int>> V(It, It, A = A()) -> V<int, A>; '
    'int g(char *q) { V v(q, q); return *v.p; }',
    'template <class T, int N> struct C { T v[N]; }; template <class T, int N, class S = C<T, 7>> int '
    'f(const T (&)[N]) { return sizeof(S); } int g() { int a[3]; return f(a); }',
    'template <class T, int N> struct C { T v[N]; }; template <class T, int N = 3, class S = C<T, 5>> '
    'struct D { S s; }; static_assert(sizeof(D<int>) == 20, "");',
    'template <class... T> struct C { }; template <class... T, class S = C<T *...>> int f(const T &...) { '
    'return sizeof(S); } int g() { return f(1, 2); }',
    'template <class... T> struct C { C(const T &...); }; template <class... U> C(U...) -> C<U...>; int '
    "g(int a) { C c(a, 'b'); return sizeof(c); }",
    'template <class... T> struct C { template <class S = C, int = 0> C(const T &...); }; template '
    "<class... U> C(U...) -> C<U...>; int g(int a) { C c(a, 'b'); return sizeof(c); }",
    'template <class T> struct C { C(const T &); }; template <class U> C(U) -> C<U>; int g(int a) { C '
    'c(a); return sizeof(c); }',
    'template <class T> struct C { template <class S = C, int = 0> C(const T &); }; template <class U> '
    'C(U) -> C<U>; int g(int a) { C c(a); return sizeof(c); }',
    'template <class... T> struct C { C(const T &...); template <class... U, class S = C> C(U &&...); }; '
    "template <class... U> C(U...) -> C<U...>; int g(int a) { C c(a, 'b'); return sizeof(c); }",
    '#include <utility>\n'
    'auto f(int a, char b) { return std::pair(a, b); } static_assert(sizeof(f(1, \'a\')) == 8, ""); int g() '
    '{ std::pair p{1, 2L}; std::pair q(p); return p.first + q.second; }',
    '#include <utility>\nauto f(int a) { return std::pair("abc", a).first[1]; }',
    '#include <optional>\n'
    'auto f(int a) { return std::optional(a); } int g() { std::optional o = 3L; std::optional p(o); '
    'return *f(1) + *o + *p; }',
    '#include <vector>\n'
    "int f() { std::vector v{1, 2, 3}; std::vector w(v.begin(), v.end()); std::vector x(3, 'a'); "
    'std::vector y(v); return v.size() + w[1] + x[0] + y[0]; }',
    '#include <map>\n'
    '#include <vector>\n'
    '#include <utility>\n'
    'int g(std::vector<std::pair<int, char>> &v) { std::map m(v.begin(), v.end()); std::map n(m); return '
    'm.size() + n.size(); }',
    '#include <set>\n'
    '#include <vector>\n'
    'int g(std::vector<int> &v) { std::set m(v.begin(), v.end()); std::set n{1, 2}; return m.size() + '
    'n.size(); }',
)
GAPS = (
    ('#include <array>\nint g() { std::array a{1, 2.0}; return a.size(); }',
     'cpp.unsupported.class-template-deduction'),
    ('#include <array>\n'
     'int g() { constexpr std::array a{\'a\', \'b\'}; static_assert(a[1] == \'b\' && a.size() == 2, ""); return '
     'a.size(); }',
     'cpp.unsupported.class-templates'),
    ('#include <array>\nint g() { std::array a(1, 2); return a.size(); }',
     'cpp.unsupported.syntax'),
    ('template <class... T> struct C { static constexpr int v = sizeof...(T); }; template <class... T, '
     'class S = C<T...>, int N = S::v> char (*f(const T &...))[N]; static_assert(sizeof(*f(1, 2, 3)) == 3, "");',
     'cpp.unsupported.variadic-templates'),
    ('template <class T, int N> struct C { T v[N]; }; template <class T, int N, class S = C<T, N>> int '
     'f(const T (&)[N]) { return sizeof(S); } int g() { int a[3]; return f(a); }',
     'cpp.unsupported.class-templates'),
    ('template <class T, int N> struct C { T v[N]; }; template <class T, int N, class S = C<T, N + 1>> int '
     'f(const T (&)[N]) { return sizeof(S); } int g() { int a[3]; return f(a); }',
     'cpp.unsupported.template-constant-expression'),
    ('template <class T, int N> struct C { T v[N]; }; template <class T, int N = 3, class S = C<T, N>> '
     'struct D { S s; }; static_assert(sizeof(D<int>) == 12, "");',
     'cpp.unsupported.class-templates'),
    ('template <class T, class S = C<S>> struct D { };',
     'cpp.unsupported.syntax'),
    ('template <int... N> struct C { static constexpr int v = sizeof...(N); }; template <int... N, class S '
     '= C<N...>> int f(C<N...>) { return S::v; } int g() { return f(C<1, 2, 3>()); }',
     'cpp.unsupported.class-templates'),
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


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        parse(source)
    assert caught.value.code == code
