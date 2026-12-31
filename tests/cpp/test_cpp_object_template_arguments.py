"""Template parameters that are references or pointers to objects.

N4659 [temp.arg.nontype], [temp.deduct.type].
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
    ('addresses-of-objects', 441613, r'''
struct K {
  int n;
  int (*f)(int);
};
static int dbl(int v) { return v * 2; }
static const K one = {5, dbl};
extern const K two;
const K two = {6, nullptr};
template <const K &KEM>
struct Ad {
  Ad() = delete;
  static int run(int v) { return KEM.f ? KEM.f(v) + KEM.n : KEM.n; }
  static constexpr const K *p = &KEM;
};
int cell = 3;
template <int &R>
static int bump() {
  return ++R;
}
template <int *P, class T>
struct Pt {
  T get() { return *P; }
};
int cpp_test_entry() {
  int r = Ad<one>::run(4) + Ad<two>::run(1) * 100 + (Ad<one>::p == &one) * 1000;
  r += bump<cell>() * 10000;
  Pt<&cell, long> p;
  return r + p.get() * 100000;
}
'''),
    ('references-and-pointers', 1120749, r'''
#include <type_traits>
namespace n {
struct K {
  int n;
  constexpr int twice() const { return n * 2; }
  int bump() { return ++n; }
};
constexpr K c = {21};
K m = {5};
extern const int e;
const int e = 9;
inline constexpr int i = 4;
namespace {
int h = 8;
}
} // namespace n
static int g[4] = {1, 2, 3, 4};
static const char text[] = "abc";
struct S {
  static int s;
  static constexpr int k = 6;
  static const n::K z;
};
int S::s = 7;
const int S::k;
const n::K S::z = {13};
template <const n::K &R>
struct At {
  static constexpr int t = R.twice();
};
template <const n::K &R>
struct A {
  static int v() { return R.n; }
  static_assert(std::is_same_v<decltype(R), const n::K &> && std::is_same_v<decltype((R)), const n::K &>);
};
template <n::K &R>
static int inc() {
  return R.bump();
}
template <int (&R)[4]>
static int sum() {
  int r = 0;
  for (int x : R) r += x;
  return r + sizeof(R);
}
template <const char *P>
static int len() {
  int r = 0;
  while (P[r]) ++r;
  return r + P[0];
}
template <class T, T *P>
struct D {
  static T get() { return *P; }
};
template <const int *P>
struct Q {
  static int get() { return P ? *P : -1; }
};
template <const int &R>
struct V {
  static int get() { return R; }
};
template <const int &R>
constexpr int vt = R + 1;
template <int (&F)(int)>
static int call(int v) {
  return F(v);
}
static int neg(int v) { return -v; }
template <const n::K &R, class T>
struct P2 {
  static constexpr int k = 0;
};
template <class T>
struct P2<n::c, T> {
  static constexpr int k = 1;
};
template <const n::K &R>
struct P2<R, int> {
  static constexpr int k = 2;
};
template <const n::K &R>
struct Fwd : A<R> {
  static int w() { return A<R>::v() + 1; }
};
template <const n::K &R>
static int ded(Fwd<R>) {
  return R.n;
}
struct Mem {
  template <int &R>
  int add(int x) {
    return R += x;
  }
};
template <int &R = n::h>
static int dflt() {
  return R;
}
template <const int &R>
static int any() {
  return R;
}
constexpr const int &alias = n::e;
template <const n::K &>
struct Un {
  static constexpr int q = 3;
};
int cpp_test_entry() {
  int r = At<n::c>::t + A<n::m>::v() * 100;
  r += inc<n::m>() * 1000 + sum<g>() * 7 + len<text>();
  r += D<int, &n::h>::get() * 3 + D<const int, &n::e>::get() * 5;
  r += Q<&n::h>::get() + Q<nullptr>::get() * 11 + Q<g>::get() * 13 + Q<&S::s>::get() * 17;
  r += V<S::k>::get() * 19 + V<n::e>::get() * 23 + V<n::h>::get() * 29 + vt<n::i> * 31 + V<alias>::get() * 1000;
  r += call<neg>(3) * 37 + P2<n::c, long>::k * 41 + P2<n::m, int>::k * 43 + P2<n::m, long>::k * 47 +
       Fwd<n::c>::w() * 53 + ded(Fwd<S::z>()) * 59;
  Mem m;
  r += m.add<S::s>(4) * 61 + dflt() * 67 + any<n::h>() * 71 + any<n::i>() * 73 + Un<n::m>::q;
  static_assert(At<n::c>::t == 42 && vt<n::i> == 5 && std::is_same_v<V<alias>, V<n::e>> &&
                !std::is_same_v<A<n::c>, A<n::m>>);
  return r + S::s * 100000;
}
'''),
    ('null-defaults', 26771626, r'''
namespace std {
template <bool B, class T = void>
struct enable_if {};
template <class T>
struct enable_if<true, T> {
  typedef T type;
};
} // namespace std
template <class T>
struct is_int {
  static constexpr bool value = false;
};
template <>
struct is_int<int> {
  static constexpr bool value = true;
};
template <typename Int, typename std::enable_if<is_int<Int>::value, char *>::type = nullptr>
int app(Int v) {
  return v + 1;
}
template <typename Int, typename std::enable_if<!is_int<Int>::value, char *>::type = nullptr>
int app(Int v) {
  return int(v) + 2;
}
template <typename T, typename std::enable_if<(sizeof(T) > 4), int *>::type = nullptr>
struct Big {
  static const int v = 5;
};
template <class T, T *P = nullptr>
int isnull() {
  return P == nullptr;
}
int obj;
template <class T, int (*F)(T) = nullptr>
int call(T v) {
  return F ? F(v) : 77;
}
int twice(int x) { return x * 2; }
template <class T, int T::*M = nullptr>
int mem(T v) {
  return M == nullptr ? 3 : v.*M;
}
struct S {
  int k;
};
template <char *P = nullptr>
struct Plain {
  static int f() { return P == nullptr ? 8 : 9; }
};
template <class T, class = void, T *P = nullptr>
struct Later {
  static int f() { return P ? 1 : 2; }
};
int cpp_test_entry() {
  S s{6};
  return app(3) + app(4L) * 10 + Big<long>::v * 100 + isnull<int>() * 1000 + isnull<int, &obj>() * 5000 +
         call(1) * 10000 + call<int, twice>(3) * 1000000 + 20000000 + mem(s) * 3 + mem<S, &S::k>(s) * 7 +
         Plain<>::f() + Later<int>::f() + Later<int, void, &obj>::f();
}
'''),
    ('array-specializations', 70020052, r'''
template <class T>
struct E {
  using type = typename T::value;
  static constexpr int k = 0;
};
template <class T, unsigned long N>
struct E<T (&)[N]> {
  using type = T;
  static constexpr int k = N;
};
template <class T, unsigned long N>
struct E<T (*)[N]> {
  using type = T;
  static constexpr int k = N * 10;
};
template <class T, unsigned long N>
struct E<T (&&)[N]> {
  using type = T;
  static constexpr int k = N * 100;
};
struct V {
  using value = long;
};
template <class T>
static int f(T &&t) {
  return E<T>::k;
}
int cpp_test_entry() {
  int a[3];
  const char b[4] = "abc";
  E<int (&)[3]>::type x = 1;
  E<V>::type y = 2;
  return f(a) + f(b) * 10 + E<char (*)[2]>::k * 1000 + E<char (&&)[7]>::k * 100000 + sizeof(E<decltype((b))>::type) +
         sizeof(y);
}
'''),
    ('function-and-member-specializations', 104310, r'''
template <class T>
struct G {
  static constexpr int k = 0;
};
template <class R, class A>
struct G<R (&)(A)> {
  static constexpr int k = 1 + sizeof(A);
};
template <class R, class A>
struct G<R (*)(A)> {
  static constexpr int k = 10 + sizeof(A);
};
template <class C, class R>
struct G<R C::*> {
  static constexpr int k = 100 + sizeof(R);
};
template <class C, class R, class... A>
struct G<R (C::*)(A...)> {
  static constexpr int k = 200 + sizeof...(A);
};
template <class T, unsigned N, unsigned M>
struct G<T (&)[N][M]> {
  static constexpr int k = N * 10 + M;
};
template <class T>
struct G<T (&)[]> {
  static constexpr int k = 7;
};
struct S {
  int x;
  void f(int, int);
};
int cpp_test_entry() {
  int r = G<int (&)(char)>::k + G<int (*)(long)>::k * 10;
  r += G<int S::*>::k * 1000 + (G<decltype(&S::f)>::k - 200) * 3;
  return r + G<int (&)[2][3]>::k * 5 + G<char (&)[]>::k + G<int>::k;
}
'''),
)
VALID = (
    'template <class T, unsigned long I> struct St { static const unsigned long at = I; T v; }; template '
    '<class T> struct Tu { template <int I> using S = St<T, I>; int f() { return S<3>::at + sizeof(S<4>); '
    '} }; int g() { return Tu<int>().f(); }',
    'template <unsigned long I> struct St { static const unsigned long at = I; }; template <int I> int '
    'h(St<I>) { return I; } int g() { return h<3>(St<3>()); }',
    'template <unsigned char I> struct St { static const int at = I; }; template <class T> struct Tu { '
    'template <int I> using S = St<I>; }; int g() { return Tu<int>::S<3>::at; }',
    'template <bool B> struct St { static const int at = B; }; template <class T> struct Tu { template '
    '<int I> using S = St<I>; }; int g() { return Tu<int>::S<1>::at; }',
    'template <unsigned long I> struct St { static const int at = I; }; template <int I> using S = St<I>; '
    'template <int I, class T> S<I> mk(T) { return S<I>(); } int g() { return mk<7>(1).at + S<4>::at; }',
)
INVALID = (
    ('template <unsigned char I> struct St { static const int at = I; }; template <class T> struct Tu { '
     'template <int I> using S = St<I>; }; int g() { return Tu<int>::S<300>::at; }',
     'cpp.narrowing-template-argument'),
)
GAPS = (
    ('template <unsigned long I> struct St { static const unsigned long at = I; }; template <int I> int '
     'h(St<I>) { return I; } int g() { return h(St<3>()); }',
     'cpp.unsupported.non-type-template-deduction'),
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
