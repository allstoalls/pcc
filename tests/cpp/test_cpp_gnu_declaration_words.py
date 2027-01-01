"""`__restrict`, `__thread`, the order of specifiers and array new of arrays.

N4659 [dcl.spec]/1, [dcl.ref], [expr.new]/6, [basic.stc.dynamic.deallocation]. GCC manual, "Restricted Pointers" and "Thread-Local".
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
    '_ZdlPvSt11align_val_t', '_ZnwmSt11align_val_t', 'free', 'malloc', 'nan', 'nanf', 'strcpy', 'strlen'))

PROGRAMS = (
    ('arrays-of-arrays', 15617, r'''
int live, made;
struct S {
  int a = 7;
  S() {
    ++live;
    ++made;
  }
  ~S() { --live; }
};
typedef unsigned Row[5];
typedef S Trio[3];
template <class T>
T *make(int n) {
  return new T[n]();
}
int cpp_test_entry() {
  Row *rows = new Row[4]();
  rows[3][4] = 6;
  int r = rows[3][4] + rows[0][0] + (int)((char *)&rows[2] - (char *)rows);
  delete[] rows;
  int n = 3;
  int (*grid)[2][4] = new int[n][2][4]();
  grid[2][1][3] = 5;
  r = r * 10 + grid[2][1][3] + grid[1][1][1] + sizeof(*grid);
  delete[] grid;
  S *trio = new Trio;
  r = r * 10 + live + trio[2].a;
  delete[] trio;
  r = r * 10 + live;
  Trio *many = new Trio[2];
  many[1][2].a = 9;
  r = r * 100 + live + many[1][2].a;
  delete[] many;
  S(*wide)[2] = new S[n + 1][2]{};
  r = r * 10 + live + wide[3][1].a;
  delete[] wide;
  unsigned *one = new Row{};
  r = r * 10 + one[4];
  delete[] one;
  Row *t = make<Row>(2);
  r += t[1][4];
  delete[] t;
  return (int)((unsigned)r % 1000003) * 100 + made + live;
}
'''),
    ('payloads-of-nans', 486988728, r'''
#include <cstdint>
#include <cstring>
template <class F>
F tagged(const char *t);
template <>
double tagged<double>(const char *t) {
  return __builtin_nan(t);
}
template <>
float tagged<float>(const char *t) {
  return __builtin_nanf(t);
}
int cpp_test_entry() {
  const char *names[] = {"", "0x12", "3", "017", "abc"};
  long r = 0;
  for (const char *n : names) {
    double d = tagged<double>(n);
    float f = tagged<float>(n);
    std::uint64_t a;
    std::uint32_t b;
    std::memcpy(&a, &d, 8);
    std::memcpy(&b, &f, 4);
    r = (r * 31 + (long)(a % 1000003) + (long)(b % 10007) + (d != d) + (f != f)) % 1000000007;
  }
  return r;
}
'''),
    ('comparisons_in_a_template_header', 50, '''
typedef unsigned long size_t;
template <bool C> struct EnableIfT {}; template <> struct EnableIfT<true> { using type = void; };
template <bool C> using EnableIf = typename EnableIfT<C>::type;
template <class T, size_t N> struct Simd { using type = T; static constexpr size_t lanes() { return N; } };
template <class T, size_t N> struct Vec { T raw[N]; };
template <class D> using VecOf = Vec<typename D::type, D::lanes()>;
template <class D, EnableIf<((sizeof(typename D::type) * D::lanes()) < (16) ? 8 : 16) / 4 == (2)> * = nullptr>
inline VecOf<D> within(D, VecOf<D> v) { v.raw[0] += 10; return v; }
template <class D, EnableIf<((16) > (4 * D::lanes()) ? 8 : 16) / 4 == (4)> * = nullptr>
constexpr inline VecOf<D> within(D, VecOf<D> v) { v.raw[0] += 20; return v; }
template <class T, int N = (1 < 2 ? 3 : 4)> T static pick(T a) { return a + N; }
int cpp_test_entry() {
  Vec<int, 2> a{{3, 4}}; Vec<int, 4> b{{5, 6, 7, 8}};
  return within(Simd<int, 2>(), a).raw[0] + within(Simd<int, 4>(), b).raw[0] + pick(9);
}
'''),
)
VALID = (
    'struct S { int a; }; int f(const S & __restrict s, S &__restrict__ t, S *__restrict p, int '
    '&restrict); int g() { S a{1}, b{2}; return f(a, b, &a, a.a); }',
    'struct S { int a; int f(const S &__restrict s) const { return s.a; } }; int f(const S & __restrict s) '
    '{ return s.a; } int g() { S a{1}; return f(a) + a.f(a); }',
    'template <class T> int f(const T & __restrict s, T *__restrict t) { return s.a + t->a; } struct S { '
    'int a; }; int g() { S a{1}; return f(a, &a); }',
    'int f(const int &); int f(const int &__restrict); int g() { return f(1); }',
    'using A = unsigned[256]; A *g() { A *t = new A[4]; t[1][2] = 3; delete[] t; return nullptr; }',
    'int g() { int (*t)[3] = new int[4][3]; t[1][2] = 3; int r = t[1][2]; delete[] t; return r; }',
    'int g(int n) { int (*t)[3] = new int[n][3](); int r = t[n - 1][2]; delete[] t; return r; }',
    'using A = int[3]; int g() { int *t = new A; t[2] = 3; int r = t[2]; delete[] t; return r; }',
    'struct S { S(); ~S(); int a; }; using A = S[3]; int g() { S *t = new A; int r = t[2].a; delete[] t; A '
    '*u = new A[2]; delete[] u; return r; }',
    'static __thread int recursive = 0; int g() { return recursive++; }',
    '__thread int k; extern __thread int m; struct S { static __thread int n; }; __thread int S::n = 2; '
    'int g() { static __thread int q = 4; return ++k + S::n + q; }',
    'struct L { enum class T { a, b }; template <T t> void c(int); template <T t> void c(char, long); '
    'template <T t> void c(char *); }; template <L::T t> void L::c(int) {} template void '
    'L::c<L::T::a>(int); template void L::c<L::T::b>(int); template <L::T t> void L::c(char, long) {} '
    'template void L::c<L::T::a>(char, long); template <L::T t> void L::c(char *) {} template void '
    'L::c<L::T::a>(char *); int g() { return 0; }',
    'struct L { enum class T { a, b }; template <T t> void c(int); template <T t> void c(char, long); }; '
    'template <L::T t> void L::c(int) {} template void L::c<L::T::a>(int); template <L::T t> void '
    'L::c(char, long) {} template void L::c<L::T::a>(char, long); int g() { return 0; }',
    'struct L { template <int t> void c(int); template <int t> void c(char *); void r() { c<1>("a"[0]); '
    'c<1>((char *)0); } }; template <int t> void L::c(int) {} template void L::c<1>(int); template <int t> '
    'void L::c(char *) {} template void L::c<1>(char *); int g() { return 0; }',
    'constexpr int m(int a) { return a; } namespace n { class alignas(m(16)) P { int a; P() {} friend int '
    'k(); }; class alignas(m(int{8})) Q; class alignas(m(int{8})) Q { }; } int g() { return alignof(n::P) '
    '+ alignof(n::Q); }',
    'class alignas(8) alignas(16) P { }; struct alignas(double) Q { }; int g() { return alignof(P); }',
    'int g() { auto constexpr m = 3; auto const n = 4; const auto constexpr p = 5; constexpr auto q = 1; '
    'static auto constexpr r = 5; static_assert(m + p + r == 13, ""); return m + n + p + q; }',
    'auto constexpr m = 3; auto static k = 4; int constexpr v = 5; int static constexpr w = 6; '
    'static_assert(m + v + w == 14, ""); int g() { return m + k; }',
    'enum class M { a, b }; int f(M); int g() { auto constexpr method = M::b; int constexpr v = 5; int '
    'static const constexpr w = 6; return f(method) + v + w; }',
    'struct S { auto static constexpr m = 3; int static constexpr n = 3; int constexpr static p = 3; }; '
    'int g() { return S::m + S::n + S::p; }',
    'double f(const char *t) { return __builtin_nan(t); } float h(const char *t) { return '
    '__builtin_nanf(t); } int g() { return 0; }',
    'double f() { return __builtin_nan("0x12") + __builtin_nanf("3") + __builtin_nan("abc"); } int g() { '
    'return 0; }',
    'template <class T> struct F; template <> struct F<double> { static double M(const char *t) { return '
    '__builtin_nan(t); } }; template <> struct F<float> { static float M(const char *t) { return '
    '__builtin_nanf(t); } }; int g() { return F<double>::M("") == 1; }',
    '#include <vector>\n'
    'namespace n { struct A { int k; }; } std::vector<int> static v; n::A static inline *f() { return '
    'nullptr; } struct S { std::vector<int> static *w; int virtual g() { return 1; } unsigned long inline '
    'friend h(S) { return 2; } bool mutable b; }; decltype(1) constexpr z = 2; int typedef I; long '
    'unsigned I2(); int extern q; int g() { S s; return s.g() + h(s) + z + (f() == nullptr); }',
    'struct S { S const static &r; template <class T> T constexpr static f(T a) { return a; } }; template '
    '<class T> T constexpr inline k(T a) { return a; } int g() { return S::f(3) + k(4); }',
    'template <class T> static T a(T b) { return b; } int g() { return (3 > 2) + a(1L); }',
    'int g() { auto f = [](int a) mutable { return a; }; auto const h = [=](int a) constexpr { return a; '
    '}; return f(1) + h(2); }',
    'int constexpr static f(int a) { return a; } static_assert(f(3) == 3, ""); extern "C" int inline k(int '
    'a) { return a; } int g() { return k(2); }',
    'using A = const int[2]; int g() { const int *t = new A(); return t[1]; }',
    'int g() { char (*t)[4] = new char[2][4]; delete t; return 0; }',
    'struct S { void *operator new[](unsigned long); void operator delete[](void *, unsigned long); ~S(); '
    '}; int g() { S (*t)[4] = new S[2][4]; delete[] t; return 0; }',
)
INVALID = (
    ('struct S { S(); }; __thread S s; int g() { return 0; }',
     'cpp.nonconstant-constinit'),
    ('int h(); __thread int s = h(); int g() { return 0; }',
     'cpp.nonconstant-constinit'),
    ('struct L { template <int t> void c(int); template <int t> void c(char *); }; template <int t> void '
     'L::c(int) {} template void L::c<1>(int); template void L::c<1>(char *); int g() { return 0; }',
     'cpp.template-definition'),
    ('int g(int n) { int (*t)[3] = new int[3][n]; return 0; }',
     'cpp.invalid-new-array-bound'),
    ('int g(int n) { int (*t)[3] = new int[3][0]; return 0; }',
     'cpp.invalid-new-array-bound'),
    ('int g(int n) { int (*t)[3] = new int[3][-1]; return 0; }',
     'cpp.invalid-new-array-bound'),
    ('int g(int n) { int (*t)[3] = new int[3][2]; return 0; }',
     'cpp.invalid-conversion'),
    ('struct S { S(int); }; int g(int n) { auto t = new S[3][2]; return 0; }',
     'cpp.no-viable-overload'),
    ('int g() { const int (*t)[2] = new const int[2][2]; return t[1][0]; }',
     'cpp.const-initializer'),
)
GAPS = (
    ('#include <algorithm>\n'
     'class alignas(std::max(sizeof(long), unsigned long{32})) P { public: int a; }; int g() { return '
     'alignof(P); }',
     'cpp.unsupported.syntax'),
    ('#include <algorithm>\n'
     'class alignas(std::max(sizeof(long), unsigned long{32})) P final { public: int a; }; int g() { '
     'return alignof(P); }',
     'cpp.unsupported.syntax'),
    ('int g() { int (*t)[2] = new int[2][2]{{1, 2}, {3, 4}}; return t[1][0]; }',
     'cpp.unsupported.allocation'),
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
