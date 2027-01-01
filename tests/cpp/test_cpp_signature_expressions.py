"""Expressions over template parameters in signatures, and constants of templates.

Omitted default arguments and expression arguments of a class template-id, a
trailing `decltype`, `static_assert` in a class template, variable templates of
an unnamed namespace with explicit specializations, and repeated alias templates.
N4659 [temp.arg], [temp.deduct.type], [temp.deduct]/8, [temp.func.order],
[temp.expl.spec], [temp.alias]. INVALID must be rejected by both compilers.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_clang_major, reference_rejects, run_owned_cpp,
    run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('pack-deduced-through-a-function-pointer', 42, '''
template <class R, class... A> R call(R (*f)(A...), A... a) { return f(a...); }
static int twice(int x) { return 2 * x; }
static long sum(int a, long b) { return a + b; }
int cpp_test_entry() { return call(twice, 4) + call(sum, 4, 30l); }
'''),
    ('omitted-defaults-and-expression-arguments', 42, '''
template <class T, int N = 16 / sizeof(T)> struct Vec { typedef T Lane; T raw[N]; };
template <class T, int N> struct Tag { typedef T Lane; static constexpr int lanes = N; };
template <class T> static int full(Vec<T> v) { return sizeof(T) * 10 + v.raw[0]; }
template <class T, int N> static int count(Vec<T, N> v) { return N; }
template <class T> static T first(const Vec<T> &v) { return v.raw[0]; }
template <class T> static Vec<T> make(T x) { Vec<T> v; v.raw[0] = x; return v; }
template <class D, class T> static int narrow(D, Vec<T, D::lanes / 2> v) { return sizeof(T) * 100 + D::lanes + v.raw[1]; }
template <class T, int N> static Vec<T, (N + 1) / 2> half(Vec<T, N> v) { Vec<T, (N + 1) / 2> r; r.raw[0] = v.raw[N - 1]; return r; }
template <int N, class T> static int twice(Vec<T, N * 2> v) { return N; }
int cpp_test_entry() {
    Vec<int> a = make(5); Vec<short> b = make((short)3); Vec<short, 2> c; c.raw[1] = 7; Vec<int, 3> d; d.raw[2] = 9;
    if (full(a) != 45 || full(b) != 23 || count(b) != 8 || first(a) != 5) return 1;
    Vec<int, 2> e = half(d);
    if (narrow(Tag<int, 4>(), c) != 211 || e.raw[0] != 9 || twice<4>(b) != 4) return 2;
    return 42;
}
'''),
    ('partial-ordering-with-a-dependent-default', 21, '''
template <class T, int N = 16 / sizeof(T)> struct Vec { typedef T Lane; T raw[N]; };
template <class T> static int f(Vec<T> v) { return 1; }
template <class T, int N> static int f(Vec<T, N> v) { return 2; }
int cpp_test_entry() { Vec<int> a; Vec<int, 2> b; return f(b) * 10 + f(a); }
'''),
    ('trailing-decltype-of-an-operand', 42, '''
struct Mask { int bits; };
static Mask operator==(Mask a, Mask b) { return Mask{a.bits == b.bits ? 7 : 0}; }
template <class V> static auto equal(V a, V b) -> decltype(a == b) { return a == b; }
template <class T> static auto at(T *p) -> decltype(*p) { return *p; }
template <class T> static auto copy(T p) -> decltype(p) { p += 1; return p; }
int g;
auto add(int x) -> decltype(g += x) { return g += x; }
int cpp_test_entry() {
    Mask a{1}, b{1}; int x = 1; at(&x) = 5; add(3) = 7; int &r = add(1);
    if (equal(a, b).bits != 7 || sizeof(equal(1, 1)) != 1 || equal(2, 3)) return 1;
    if (x != 5 || copy(3) != 4 || r != 8 || &r != &g) return 2;
    return 42;
}
'''),
    ('invalid-decltype-operands-remove-the-candidate', 31, '''
struct Box { int v; };
template <class T> static auto eq(T a, T b) -> decltype(a == b) { return a == b; }
template <class T> static int eq(T a, const T *b) { return 3; }
int cpp_test_entry() { Box x{1}; return eq(x, &x) * 10 + eq(2, 2); }
'''),
    ('class-templates-with-assertions-and-expression-arguments', 42, '''
constexpr int floor_log2(int x) { return x < 2 ? 0 : 1 + floor_log2(x / 2); }
template <class T, int N> struct Simd { typedef T Lane; static constexpr int lanes = N; };
template <class T, int L> struct Capped {
    static_assert(L != 0, "no lanes");
    static constexpr int power = 1 << floor_log2(L);
    static constexpr int n = power < 4 ? power : 4;
    using type = Simd<T, ((n) < (8) ? (n) : (8))>;
};
template <class T> struct Pair { Simd<T, sizeof(T) * 2> tag; int lanes() { return tag.lanes; } };
int cpp_test_entry() {
    Capped<int, 0> *unused = nullptr; Pair<short> p;
    if (Capped<short, 3>::type::lanes != 2 || Capped<char, 9>::type::lanes != 4 || p.lanes() != 4 || unused) return 1;
    return 42;
}
'''),
    ('variable-templates-of-an-unnamed-namespace', 42, '''
namespace {
template <class T> constexpr bool supported = 1 != 0;
template <> constexpr bool supported<double> = 0 != 0;
template <class T> constexpr unsigned long lanes = 16 / sizeof(T);
template <class T, int N> constexpr int scaled = N;
template <> constexpr int scaled<int, 2> = 7;
template <class T> T counter = 3;
template <> char counter<int> = 7;
}
template <class T> static constexpr double half = sizeof(T) * 0.5;
template <> const int half<char> = 9;
template <class T> static int both(T) { return scaled<T, 2> * 10 + scaled<T, 3>; }
int cpp_test_entry() {
    int sized[supported<int> ? lanes<short> : 1]; int more[half<char>]; const int *p = &scaled<char, 5>;
    counter<long> += 2; counter<int>++;
    if (sizeof(sized) != 8 * sizeof(int) || sizeof(more) != 9 * sizeof(int) || supported<double>) return 1;
    if (both(1) != 73 || both('c') != 23 || *p != 5 || half<int> != 2.0) return 2;
    if (counter<long> != 5 || counter<int> != 8 || sizeof(counter<int>) != 1) return 3;
    return 42;
}
'''),
    ('variable-templates-of-two-unnamed-namespaces', 46, '''
namespace A { namespace { template <class T> constexpr int k = 3; template <> constexpr int k<char> = 1; }
int f() { return k<int> + k<char>; } }
namespace B { namespace { template <class T> constexpr int k = 5; } int f() { return k<int>; } }
int cpp_test_entry() { return A::f() * 10 + B::f() + A::k<char>; }
'''),
    ('repeated-alias-template-and-an-alias-in-a-body', 42, '''
template <class T, int N> struct Simd { typedef T Lane; T v; int lanes() const { return N; } };
template <class T> using Full = Simd<T, 16 / sizeof(T)>;
template <class T> using Const = const T *;
template <class T> using Const = T const *;
template <class T> using Two = Simd<T, 2>;
template <class T> using Two = Simd<T, 1 + 1>;
template <class U> using Full = Simd<U, 16 / sizeof(U)>;
template <class M> using LaneOf = Full<typename M::Lane>;
template <class M> int bits(M m) { const LaneOf<M> d{}; return d.lanes() * 10 + m.v; }
template <class R, class... A> struct Cache { R r; };
template <class R, class... A> Cache<R, A...> deduce(R (*)(A...)) { return Cache<R, A...>(); }
template <class T> int through(T p) { Const<T> q = &p; return *q; }
int cpp_test_entry() { Full<int> x; x.v = 2; Two<int> y; return bits(x) + through(5) - 3 - y.lanes(); }
'''),
    ('operators-without-a-candidate-are-removed', 42, '''
template<typename T> struct cmplx {
  T r, i;
  cmplx() {}
  cmplx(T r_, T i_) : r(r_), i(i_) {}
  template<typename T2> auto operator*(const T2 &other) const -> cmplx<decltype(r*other)> { return {r*other, i*other}; }
  template<typename T2> auto operator*(const cmplx<T2> &other) const -> cmplx<decltype(r+other.r)> { return {r*other.r-i*other.i, r*other.i + i*other.r}; }
  template<bool fwd, typename T2> auto special_mul(const cmplx<T2> &other) const -> cmplx<decltype(r+other.r)> {
    using Tres = cmplx<decltype(r+other.r)>;
    return fwd ? Tres(r*other.r+i*other.i, i*other.r-r*other.i) : Tres(r*other.r-i*other.i, r*other.i+i*other.r);
  }
};
static int check(){cmplx<float> a(1,2);cmplx<double> b(3,4);auto c=a*b;auto d=a*2.0;auto e=a.special_mul<true>(b);auto f=a.special_mul<false>(b);return (int)(c.r+5+c.i-10+d.r-2+d.i-4+e.r-11+e.i-2+f.r+5+f.i-10)+(int)sizeof(c)-16;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('decltype-of-values', 8148770, r'''
template <class T> auto copyable(T a) -> decltype(new T(a), int{}) { return 42; }
template <class T> auto braced(T a) -> decltype(new T{a}, int{}) { return 43; }
template <class T> auto defaulted(T) -> decltype(new T, int{}) { return 44; }
template <class T> struct Cx { T r; Cx(T a) : r(a) {} template <class U> Cx<decltype(T() * U())> scaled(U u) const { return {r * u}; } };
template <class T, class U> Cx<decltype(T() * U())> operator*(const Cx<T> &x, const Cx<U> &y) { return x.r * y.r; }
template <class T, class U> decltype(T() * U()) product(T a, U b) { return a * b; }
template <class T, class U> int store(const Cx<T> &a, U b, Cx<decltype(T() * U())> *out) { out->r = a.r * b; return sizeof(out->r); }
template <class T, class U> int converts(T, U, Cx<decltype(T() * U())> c, Cx<decltype(T())> *p) { return c.r * 2 + !p; }
struct None {}; struct Any { template <class T> Any(const T &) {} };
template <class T> decltype(T() + 1) pick(T a) { return a + 1; }
int pick(Any) { return 50; }
int cpp_test_entry() {
    if (copyable(1) != 42 || braced(2) != 43 || defaulted(3) != 44) return 0;
    Cx<int> a{3}; Cx<double> b(2.5), out(0);
    int result = (a * b).r * 2 + a.scaled(1.5).r * 10 + product(3, 2.5) * 100 + sizeof(product('a', 'b'));
    result = result * 10 + store(a, 2.5, &out); result = result * 10 + int(out.r);
    return result * 100 + converts(1, 2.0, 7.5, nullptr) + pick(3) + pick(None());
}
'''),
)
INVALID = (
    ('template<class T,int N=16/sizeof(T)>struct V{typedef T E;T r[N];};template<class T>static int f(V<T>v){return 1;}int main(){V<int,2>a;return f(a);}', 'cpp.no-viable-overload'),
    ('template<class T,int N>struct V{typedef T E;T r[N];};struct Q{static constexpr int n=4;};template<class T,class G>static int h(G g,V<T,G::n/2>v){return 1;}int main(){V<short,3>a;return h(Q(),a);}', 'cpp.no-viable-overload'),
    ('template<class T,int L>struct C{static_assert(L!=0,"zero");T a;};int main(){return sizeof(C<int,0>);}', 'cpp.static-assertion-failed'),
    ('namespace{template<class T>constexpr int k=3;}int f(){return k<int>;}namespace{template<>constexpr int k<int> =4;}int main(){return f();}', 'cpp.specialization-after-instantiation'),
    ('namespace{template<class T>constexpr int k=3;template<>constexpr int k<int> =4;template<>constexpr int k<int> =5;}int main(){return k<int>;}', 'cpp.redefinition'),
    ('namespace{template<class T>constexpr int k;}int main(){return k<int>;}', 'cpp.invalid-constexpr-object'),
    ('namespace{template<class T>constexpr int k=3;}int main(){k<int> =4;return 0;}', 'cpp.const-assignment'),
    ('namespace{template<class T>constexpr int k=3;template<>constexpr int k=4;}int main(){return 0;}', 'cpp.template-argument-count'),
    ('namespace{template<class T>constexpr int k=3;}namespace B{template<>constexpr int k<int> =5;}int main(){return 0;}', 'cpp.invalid-explicit-specialization'),
    ('template<class T,int N>struct S{T a[N];};template<class T>using F=S<T,2>;template<class T>using F=S<T,3>;', 'cpp.redeclaration'),
    ('template<class T,int N>struct S{T a[N];};template<class T,class V>using F=S<T,sizeof(V)>;template<class T,class V>using F=S<V,sizeof(T)>;', 'cpp.unsupported.sizeof-types'),
    ('constexpr int c=3;namespace A{template<class T,int N>struct S{T a[N];};template<class T>using F=S<T,c>;constexpr int c=5;template<class T>using F=S<T,c>;}', 'cpp.redeclaration'),
)
def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp')),)


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    assert compile_host_cpp(linux) == compile_host_cpp(linux)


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
    if name == 'partial-ordering-with-a-dependent-default' and reference_clang_major() < 20:
        # [temp.deduct.type]/1, /4: `Vec<T>` cannot be deduced from `Vec<U, M>`,
        # because the default 16 / sizeof(U) is not M. Clang before 20 and GCC 13
        # omit that check, so they find neither template more specialized.
        rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
        assert rejected and 'ambiguous' in message, message
    else:
        assert run_reference_cpp((('unit.cpp', source),), tmp_path) == expected


@pytest.mark.parametrize('source,code', INVALID)
def test_rejected_programs_name_their_diagnostic(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1], 'unit.cpp')
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, message
