"""Symbol names of functions whose signature contains calls, members, casts and value parameters.

Itanium C++ ABI 5.1.5 and 5.1.6. The expected names are those of the reference compiler, which checks them again.
"""
import pytest

from pcc.frontends.cpp import CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import REFERENCE_UNAVAILABLE, reference_symbols

HEADS = (
    'template <class T> T &&dv(); namespace n { struct O { int k; }; int operator<<(O &, int); long '
    'operator<<(O &, char *); char operator+(O); int operator-(O, O); int one(O &); int operator~(O); '
    'template <class T> int operator*(O, T); namespace m { struct Q {}; int operator/(Q, Q); int '
    'operator/(Q, int); } } struct F { int operator()(int) const; int operator-() const; int '
    'operator-(int) const; template <class T> int operator[](T) const; F *operator->() const; int k; };',
    'template <class T> T &&dv(); template <class T> struct Id { typedef T type; }; namespace n { struct O '
    '{ int k; }; int one(O &); int two(O, int = 3); int two(int, int); template <class T> T three(T, int); '
    'template <class T, int N> T four(T *); } int five(int); struct F { static int s(int); static int '
    'o(int); static int o(long); template <class T> static T t(T); }; int va(int, ...);',
    'template <class T> T &&dv(); template <class T> struct Id { typedef T type; static int o(int); static '
    'int o(long); }; namespace n { struct O { int k; static int o(int); static int o(long); struct I { '
    'static int o(int); static int o(long); }; }; int two(O, int = 3); int two(int, int); } int five(int); '
    'struct F { static int s(int); static int o(int); static int o(long); template <class T> static T '
    't(T); }; int va(int, ...); typedef F G;',
    'struct Key { template <class T> int &operator()(T &x) const { return x.v; } };',
    'template <class T> T &&dv() noexcept; struct H { int operator()(int) const { return 1; } long '
    'operator()(char) const { return 1; } int operator[](int) const { return 1; } int operator+(int) const '
    '{ return 1; } int m(int) const { return 1; } }; struct G { H h() const { return H(); } }; H mk(); H '
    'mk2(int); H gh; template <class T> struct TT { };',
    'template <class T> T &&dv() noexcept; struct H { int operator()(int) const { return 1; } int m(int) '
    'const { return 1; } int n(int, int = 3) const { return 1; } int k; static int s(int) { return 1; } '
    'template <class U> int t(U) const { return 1; } template <class U> int e() const { return 1; } }; '
    'struct G { H h() const { return H(); } H b; H *p() const { return nullptr; } H d(int = 1) const { '
    'return H(); } }; struct D : G { }; struct Pt { H *operator->() const { return nullptr; } }; struct PP '
    '{ Pt operator->() const { return Pt(); } }; H gh; G gg; D gd; H *hp; Pt pt; PP pp; template <class T> '
    'struct TT { };',
    'template <class T> T &&dv() noexcept; struct H { int operator()(int) const { return 1; } operator '
    'int() const { return 1; } }; H gh; const int ci = 3; int *ip;',
)
# The head of the unit, its other declarations and the names of the specializations that it uses.
FORMS = (
    (None, 'template <class T> T &&dv(); struct P { int a, b; constexpr P(int x, int y) : a(x), b(y) {} };  '
     'template <int N> struct K { int k; };\n'
     'template <class T> auto r1(int) -> decltype(long{dv<T>()} == 0) { return true; }\n'
     'template <class T> auto r2(int) -> decltype(long{dv<T>()}) { return 3; }\n'
     'template <class T, int N> auto r3(int) -> K<int{N}> { return {}; }\n'
     'template <class T, int N> auto r4(int) -> K<int{N} + 1> { return {}; }\n'
     'template <class T> auto r7(T v) -> decltype(P(v, v)) { return P(1, 2); }\n'
     'template <class T> auto r8(T v) -> decltype(int{} + v) { return v; }\n'
     'template <class T> auto r9(T v) -> decltype(int{5} + v) { return v; }\n'
     'int cpp_test_entry() { return r1<int>(0) + r2<int>(0) + r3<int, 4>(0).k * 0 + r4<int, 3>(0).k + '
     'r7(1).b + r8(4) + r9(5); }',
     ('_Z2r1IiEDTeqtllcl2dvIT_EEELi0EEi',
      '_Z2r2IiEDTtllcl2dvIT_EEEEi',
      '_Z2r3IiLi4EE1KIXtliT0_EEEi',
      '_Z2r4IiLi3EE1KIXpltliT0_ELi1EEEi',
      '_Z2r7IiEDTcv1P_fp_fp_EET_',
      '_Z2r8IiEDTpltliEfp_ET_',
      '_Z2r9IiEDTpltliLi5EEfp_ET_',)),
    (None, 'template <class T> T &&dv(); struct P { int a, b; constexpr P(int x, int y) : a(x), b(y) {} };  '
     'template <int N> struct K { int k; };\n'
     'template <class T> auto r1(int) -> decltype(long{dv<T>()} == 0) { return true; }\n'
     'int cpp_test_entry() { return r1<int>(0); }',
     ('_Z2r1IiEDTeqtllcl2dvIT_EEELi0EEi',)),
    (None, 'template <class T> T &&dv(); struct P { int a, b; constexpr P(int x, int y) : a(x), b(y) {} };  '
     'template <int N> struct K { int k; };\n'
     'template <class T> auto r2(int) -> decltype(long{dv<T>()}) { return 3; }\n'
     'int cpp_test_entry() { return r2<int>(0); }',
     ('_Z2r2IiEDTtllcl2dvIT_EEEEi',)),
    (None, 'template <class T> T &&dv(); struct P { int a, b; constexpr P(int x, int y) : a(x), b(y) {} };  '
     'template <int N> struct K { int k; };\n'
     'template <class T, int N> auto r3(int) -> K<int{N}> { return {}; }\n'
     'int cpp_test_entry() { return r3<int, 4>(0).k; }',
     ('_Z2r3IiLi4EE1KIXtliT0_EEEi',)),
    (None, 'template <class T> T &&dv(); struct P { int a, b; constexpr P(int x, int y) : a(x), b(y) {} };  '
     'template <int N> struct K { int k; };\n'
     'template <class T, int N> auto r4(int) -> K<int{N} + 1> { return {}; }\n'
     'int cpp_test_entry() { return r4<int, 3>(0).k; }',
     ('_Z2r4IiLi3EE1KIXpltliT0_ELi1EEEi',)),
    (None, 'template <class T> T &&dv(); struct P { int a, b; constexpr P(int x, int y) : a(x), b(y) {} };  '
     'template <int N> struct K { int k; };\n'
     'template <class T> auto r5(T) -> decltype(P(dv<T>(), 1).a) { return 1; }\n'
     'int cpp_test_entry() { return r5(3); }',
     ('_Z2r5IiEDtdtcv1P_cl2dvIT_EELi1EE1aES1_',)),
    (None, 'template <class T> T &&dv(); struct P { int a, b; constexpr P(int x, int y) : a(x), b(y) {} };  '
     'template <int N> struct K { int k; };\n'
     'template <class T> auto r6(T) -> decltype(P{dv<T>(), 1}.a) { return 1; }\n'
     'int cpp_test_entry() { return r6(3); }',
     ('_Z2r6IiEDtdttl1Pcl2dvIT_EELi1EE1aES1_',)),
    (None, 'template <class T> T &&dv(); struct P { int a, b; constexpr P(int x, int y) : a(x), b(y) {} };  '
     'template <int N> struct K { int k; };\n'
     'template <class T> auto r7(T v) -> decltype(P(v, v)) { return P(1, 2); }\n'
     'int cpp_test_entry() { return r7(1).b; }',
     ('_Z2r7IiEDTcv1P_fp_fp_EET_',)),
    (None, 'template <class T> T &&dv(); struct P { int a, b; constexpr P(int x, int y) : a(x), b(y) {} };  '
     'template <int N> struct K { int k; };\n'
     'template <class T> auto r8(T v) -> decltype(int{} + v) { return v; }\n'
     'int cpp_test_entry() { return r8(4); }',
     ('_Z2r8IiEDTpltliEfp_ET_',)),
    (None, 'template <class T> T &&dv(); struct P { int a, b; constexpr P(int x, int y) : a(x), b(y) {} };  '
     'template <int N> struct K { int k; };\n'
     'template <class T> auto r9(T v) -> decltype(int{5} + v) { return v; }\n'
     'int cpp_test_entry() { return r9(5); }',
     ('_Z2r9IiEDTpltliLi5EEfp_ET_',)),
    (None, 'template <unsigned long I> struct St { static const unsigned long at = I; }; template <int I> int '
     'h(St<I>) { return I; } template <class T, int I> St<I> *k(T, St<I> *) { return 0; }\n'
     'int cpp_test_entry() { return h<3>(St<3>()) + (k<int, 4>(1, nullptr) == nullptr); }',
     ('_Z1hILi3EEi2StIXT_EE',
      '_Z1kIiLi4EEP2StIXT0_EET_S2_',)),
    (None, 'namespace n { template <class T> struct Box { T t; operator T() const { return t; } template <class '
     'U> operator U *() const { return 0; } }; }\n'
     'template <class T> T &&dv();\n'
     'template <class T, class U> int a1(char (*)[sizeof(dv<U>().operator n::Box<T>())]) { return 1; }\n'
     'template <class T> auto a2(const T &t) -> decltype(t.operator int()) { return t.operator int(); }\n'
     'template <class T> auto a3(const T *t) -> decltype(t->operator int()) { return t->operator int(); }\n'
     'template <class T, class U> auto a4(const T &t, U) -> decltype(t.operator U *()) { return t.operator '
     'U *(); }\n'
     'template <class T, int N> int a5(T (&)[N + 1]) { return N; }\n'
     'template <class T> int a6(const T (*)[sizeof(T) + 1]) { return 1; }\n'
     'template <class T> char (&a7(T))[sizeof(T) * 2];\n'
     'template <class T> char (&a7(T))[sizeof(T) * 2] { static char b[sizeof(T) * 2]; return b; }\n'
     'template <class T, int N> int a8(T (*)[2][N * 2]) { return 1; }\n'
     'template <class T> int a9(T, char (*)[sizeof(T{} + 1)]) { return 1; }\n'
     'struct K { operator n::Box<int>() { return {}; } };\n'
     'int cpp_test_entry() {\n'
     '  n::Box<int> b = {5}; int arr[4]; char c5[5];\n'
     "  return a1<int, K>(0) + a2(b) + a3(&b) + (a4(b, 'c') == 0) + a5<int, 3>(arr) + a6<int>(0) + "
     'sizeof(a7(3)) + a8<int, 3>(0) + a9<short>(1, 0);\n}',
     ('_Z2a1Ii1KEiPAszcldtcl2dvIT0_EEoncvN1n3BoxIT_EEE_c',
      '_Z2a2IN1n3BoxIiEEEDTcldtfp_oncviEERKT_',
      '_Z2a3IN1n3BoxIiEEEDTclptfp_oncviEEPKT_',
      '_Z2a4IN1n3BoxIiEEcEDTcldtfp_oncvPT0_EERKT_S3_',
      '_Z2a5IiLi3EEiRAplT0_Li1E_T_',
      '_Z2a6IiEiPAplstT_Li1E_KS0_',
      '_Z2a8IiLi3EEiPA2_AmlT0_Li2E_T_',
      '_Z2a9IsEiT_PAszpltlS0_ELi1E_c',
      '_ZNK1n3BoxIiEcvPT_IcEEv',
      '_ZNK1n3BoxIiEcviEv',)),
    (None, 'struct S { typedef int type; int v; };\n'
     'template <class...> using V = void;\n'
     'template <class T, class U = typename T::type> using E = T;\n'
     'template <class T, class U> using P = T;\n'
     'template <class T> V<typename T::type> f(T) {}\n'
     'template <class T, V<typename T::type> * = nullptr> int g(T) { return 1; }\n'
     'template <class T> int h(E<T> a) { return a.v; }\n'
     'template <class T> P<int, typename T::type> k(T) { return 1; }\n'
     'template <class T> P<T, typename T::type> *l(T *a) { return a; }\n'
     'int go() { S s = {3}; f(s); return g(s) + h(s) + k(s) + l(&s)->v; }',
     ('_Z1fI1SEvT_',
      '_Z1gI1STnPvLPv0EEiT_',
      '_Z1hI1SEiT_',
      '_Z1kI1SEiT_',
      '_Z1lI1SEPT_S2_',)),
    (None, 'int x; int a[3]; const int y = 1; void f(); struct C { void m() noexcept; void n(); static const int '
     's; };\n'
     'template <const auto &P> struct R {}; template <const auto *P> struct Q {}; template <auto P> struct '
     'N {}; template <auto &P> struct M {};\n'
     'template <const auto &P> int r() { return 1; }\n'
     'template <auto P> int n() { return 1; }\n'
     'void t1(R<x>) {} void t2(Q<&x>) {} void t3(R<y>) {} void t4(Q<a>) {} void t5(N<a>) {} void t6(N<&a>) '
     '{} void t7(N<f>) {} void t8(M<a>) {} void t9(M<f>) {} void u1(N<&C::m>) {}\n'
     'void u2(N<&C::s>) {} void u3(M<C::s>) {}\n'
     'int go() { r<a>(); r<y>(); r<f>(); n<a>(); n<&a>(); n<f>(); n<&f>(); n<&C::m>(); return 1; }',
     ('_Z1nITnDaXadL_Z1aEEEiv',
      '_Z1nITnDaXadL_Z1fvEEEiv',
      '_Z1nITnDaXadL_ZN1C1mEvEEEiv',
      '_Z1nITnDaXadsoiL_Z1aEEEEiv',
      '_Z1rITnRKDaL_Z1fvEEiv',
      '_Z1rITnRKDaL_ZL1yEEiv',
      '_Z1rITnRKDaXcvRA3_KiL_Z1aEEEiv',)),
    (None, 'int a[3]; int b[2][3]; const int c[2] = {1, 2}; struct S { int v; }; S s[2]; struct D : S {}; D d; '
     'struct C { void m() noexcept; };\n'
     'template <int *P> int n() { return 1; } template <const int *P> int q() { return 1; } template <int '
     '(*P)[3]> int m() { return 1; } template <S *P> int o() { return 1; }\n'
     'template <const int (&P)[3]> int r() { return 1; } template <void (C::*M)()> int e() { return 1; } '
     'template <class T, T *P> int z() { return 1; } template <class T, const T *P> int y() { return 1; }\n'
     'template <const int *P> struct Q {}; void g1(Q<a>) {} \n'
     'int go() { n<a>(); q<a>(); q<c>(); m<&a>(); m<b>(); o<s>(); r<a>(); e<&C::m>(); z<int, a>(); y<int, '
     'a>(); y<int, c>(); return 1; }',
     ('_Z1eIXcvM1CFvvEadL_ZNS0_1mEvEEEiv',
      '_Z1mIXadL_Z1aEEEiv',
      '_Z1mIXadsoA3_iL_Z1bEEEEiv',
      '_Z1nIXadsoiL_Z1aEEEEiv',
      '_Z1oIXadso1SL_Z1sEEEEiv',
      '_Z1qIXadsoKiL_Z1aEEEEiv',
      '_Z1qIXadsoKiL_ZL1cEEEEiv',
      '_Z1rIXcvRA3_KiL_Z1aEEEiv',
      '_Z1yIiTnPKT_XadsoKiL_Z1aEEEEiv',
      '_Z1yIiTnPKT_XadsoKiL_ZL1cEEEEiv',
      '_Z1zIiTnPT_XadsoiL_Z1aEEEEiv',)),
    (None, 'int x; int a[3]; struct C { void m() noexcept; int v; }; void f() noexcept;\n'
     'template <const int *P> struct Q {}; template <const int &P> struct R {}; template <void (C::*X)()> '
     'struct M {}; template <void (*X)()> struct F {}; template <const int (&P)[3]> struct A {};\n'
     'void g1(Q<&x>) {} void g2(R<x>) {} void g3(M<&C::m>) {} void g4(F<f>) {} void g5(A<a>) {} void '
     'g6(Q<a>) {}\n'
     'template <const int *P> constexpr int v = 1; const int *p() { return &v<&x>; }\n'
     'template <auto M> struct AM {}; template <void (*F)()> int cf() { return 1; } template <int C::*M> '
     'int cd() { return 1; }\n'
     'void h1(AM<&C::m>) {} void h2(AM<f>) {} int go() { cf<f>(); cd<&C::v>(); return 1; }',
     ('_Z1vIXadL_Z1xEEE',
      '_Z2cdIXadL_ZN1C1vEEEEiv',
      '_Z2cfIXcvPFvvEadL_Z1fvEEEiv',)),
    (None, 'template <auto N> struct S {}; enum class E { a, b }; struct C { int m(int); static void s(); }; int '
     'x;\n'
     'template <auto N> int f() { return 1; }\n'
     'template <auto N> int h(S<N>) { return 1; }\n'
     'template <class T, T N> int k() { return 1; }\n'
     'template <auto... N> int p() { return 1; }\n'
     'template <auto *P> int q() { return 1; }\n'
     'template <template <auto> class T> int t() { return 1; }\n'
     'template <auto N> auto r() -> S<N> { return S<N>(); }\n'
     'template <int N> int o() { return 1; }\n'
     'template <auto N, decltype(N) M> int u() { return 1; }\n'
     'int a(S<3>) { return 1; } int b(S<E::b>) { return 1; } int c(S<&C::m>) { return 1; } int '
     'd(S<nullptr>) { return 1; } int e(S<&x>) { return 1; } int i(S<&C::s>) { return 1; }\n'
     "int g() { f<3>(); f<'a'>(); f<E::b>(); f<&C::m>(); f<nullptr>(); f<&x>(); h(S<3>()); h(S<&C::m>()); "
     "k<int, 3>(); p<1, 'a', E::b>(); p<>(); q<&x>(); t<S>(); r<4>(); o<3>(); u<3, 4>(); return 1; }",
     ('_Z1fITnDaL1E1EEiv',
      '_Z1fITnDaLDn0EEiv',
      '_Z1fITnDaLc97EEiv',
      '_Z1fITnDaLi3EEiv',
      '_Z1fITnDaXadL_Z1xEEEiv',
      '_Z1fITnDaXadL_ZN1C1mEiEEEiv',
      '_Z1hITnDaLi3EEi1SIXT_EE',
      '_Z1hITnDaXadL_ZN1C1mEiEEEi1SIXT_EE',
      '_Z1kIiTnT_Li3EEiv',
      '_Z1oILi3EEiv',
      '_Z1pITpTnDaJEEiv',
      '_Z1pITpTnDaJLi1ELc97EL1E1EEEiv',
      '_Z1qITnPDaXadL_Z1xEEEiv',
      '_Z1rITnDaLi4EE1SIXT_EEv',
      '_Z1tI1SEiv',
      '_Z1uITnDaLi3ETnDtT_ELi4EEiv',)),
    (None, 'template <auto N> struct S {}; struct C { int m(int); }; int x;\n'
     'template <int N> decltype(N) a() { return 1; }\n'
     'template <auto N> decltype(N) b() { return 1; }\n'
     'template <auto N> auto c() -> decltype((N)) { return 1; }\n'
     'template <class T, T N> decltype(N) d() { return 1; }\n'
     'template <auto N> S<N + 1> e() { return {}; }\n'
     'template <auto... N> void f(S<N>...) {}\n'
     'template <class R, class T, class A, R (T::*M)(A)> int g(S<M>) { return 1; }\n'
     'template <auto &P> int h() { return 1; }\n'
     'template <const auto &P> int i() { return 1; }\n'
     'template <const auto *P> int j() { return 1; }\n'
     'template <class T, auto N, class U> int k(T, U) { return N; }\n'
     'template <template <auto...> class T, auto... N> int l(T<N...>) { return 1; }\n'
     'template <auto... N> struct V {};\n'
     'template <auto N> struct W { template <auto M> static int w() { return N + M; } template <class U> '
     'int u(U, S<N>) { return 1; } };\n'
     "int go() { a<3>(); b<3>(); c<3>(); d<int, 3>(); e<3>(); f(S<1>(), S<'a'>()); g(S<&C::m>()); h<x>(); "
     "i<x>(); j<&x>(); k<int, 3>(1, 2L); l(V<1, 'a'>()); W<1>::w<'a'>(); W<1>().u(3, {}); return 1; }",
     ('_Z1aILi3EEDtT_Ev',
      '_Z1bITnDaLi3EEDtT_Ev',
      '_Z1cITnDaLi3EEDTT_Ev',
      '_Z1dIiTnT_Li3EEDtT0_Ev',
      '_Z1eITnDaLi3EE1SIXplT_Li1EEEv',
      '_Z1fITpTnDaJLi1ELc97EEEvDp1SIXT_EE',
      '_Z1gIi1CiTnMT0_FT_T1_EXadL_ZNS0_1mEiEEEi1SIXT2_EE',
      '_Z1hITnRDaL_Z1xEEiv',
      '_Z1iITnRKDaXcvRKiL_Z1xEEEiv',
      '_Z1jITnPKDaXcvPKiadL_Z1xEEEiv',
      '_Z1kIiTnDaLi3ElEiT_T1_',
      '_Z1lI1VTpTnDaJLi1ELc97EEEiT_IJXspT0_EEE',
      '_ZN1WILi1EE1uIiEEiT_1SILi1EE',
      '_ZN1WILi1EE1wITnDaLc97EEEiv',)),
    (0, 'template <class T> decltype(n::operator<<(dv<n::O &>(), dv<const T &>())) f(char) { return 0; }\n'
     'void g() { f<int>(1); }',
     ('_Z1fIiEDTclsr1nEonlsclL_Z2dvIRN1n1OEEOT_vEEcl2dvIRKS4_EEEEc',)),
    (0, 'template <class T> decltype(operator<<(dv<n::O &>(), dv<T>())) f(char) { return 0; }\n'
     'void g() { f<char *>(1); }',
     ('_Z1fIPcEDTclonlsclL_Z2dvIRN1n1OEEOT_vEEcl2dvIS5_EEEEc',)),
    (0, 'template <class T> decltype(dv<T>().operator-(2)) f(char) { return 0; }\nvoid g() { f<F>(1); }',
     ('_Z1fI1FEDTcldtcl2dvIT_EEonngLi2EEEc',)),
    (0, 'template <class T> decltype(n::operator*(dv<n::O>(), dv<T>())) f(char) { return 0; }\n'
     'void g() { f<int>(1); }',
     ('_Z1fIiEDTclsr1nEonmlclL_Z2dvIN1n1OEEOT_vEEcl2dvIS3_EEEEc',)),
    (0, 'template <class T> decltype(n::operator*<T>(dv<n::O>(), dv<T>())) f(char) { return 0; }\n'
     'void g() { f<int>(1); }',
     ('_Z1fIiEDTclsr1nEonmlIT_EclL_Z2dvIN1n1OEEOS0_vEEcl2dvIS0_EEEEc',)),
    (0, 'template <class T> decltype(dv<T *>()->operator()(1)) f(char) { return 0; }\nvoid g() { f<F>(1); }',
     ('_Z1fI1FEDTclptcl2dvIPT_EEonclLi1EEEc',)),
    (0, 'template <class T> decltype(n::operator+(dv<T &>())) f(char) { return 0; }\nvoid g() { f<n::O>(1); }',
     ('_Z1fIN1n1OEEDTclL_ZNS0_psES1_Ecl2dvIRT_EEEEc',)),
    (0, 'template <class T> decltype(n::operator-(dv<T>(), dv<T>())) f(char) { return 0; }\n'
     'void g() { f<n::O>(1); }',
     ('_Z1fIN1n1OEEDTclL_ZNS0_miES1_S1_Ecl2dvIT_EEcl2dvIS2_EEEEc',)),
    (0, 'template <class T> decltype(n::one(dv<T &>())) f(char) { return 0; }\nvoid g() { f<n::O>(1); }',
     ('_Z1fIN1n1OEEDTclL_ZNS0_3oneERS1_Ecl2dvIRT_EEEEc',)),
    (0, 'template <class T> decltype(::n::one(dv<T &>())) f(char) { return 0; }\nvoid g() { f<n::O>(1); }',
     ('_Z1fIN1n1OEEDTclL_ZNS0_3oneERS1_Ecl2dvIRT_EEEEc',)),
    (0, 'template <class T> decltype(n::operator~(dv<T>())) f(char) { return 0; }\nvoid g() { f<n::O>(1); }',
     ('_Z1fIN1n1OEEDTclL_ZNS0_coES1_Ecl2dvIT_EEEEc',)),
    (0, 'template <class T> decltype(n::m::operator/(dv<T>(), 1)) f(char) { return 0; }\n'
     'void g() { f<n::m::Q>(1); }',
     ('_Z1fIN1n1m1QEEDTclsr1n1mEondvcl2dvIT_EELi1EEEc',)),
    (0, 'template <class T> decltype(dv<T>().operator()(1)) f(char) { return 0; }\nvoid g() { f<F>(1); }',
     ('_Z1fI1FEDTcldtcl2dvIT_EEonclLi1EEEc',)),
    (0, 'template <class T> decltype(dv<T>().operator-()) f(char) { return 0; }\nvoid g() { f<F>(1); }',
     ('_Z1fI1FEDTcldtcl2dvIT_EEonmiEEc',)),
    (1, 'template <class T> decltype(n::one(dv<T &>())) f(char) { return 0; }\nvoid g() { f<n::O>(1); }',
     ('_Z1fIN1n1OEEDTclL_ZNS0_3oneERS1_Ecl2dvIRT_EEEEc',)),
    (1, 'template <class T> decltype(one(dv<T &>())) f(char) { return 0; }\nvoid g() { f<n::O>(1); }',
     ('_Z1fIN1n1OEEDTcl3onecl2dvIRT_EEEEc',)),
    (1, 'template <class T> decltype(dv<T>() + F::o(1L)) f(char) { return 0; }\nvoid g() { f<int>(1); }',
     ('_Z1fIiEDTplcl2dvIT_EEclL_ZN1F1oElELl1EEEc',)),
    (1, 'template <class T> decltype(dv<T>() + F::t(1L)) f(char) { return 0; }\nvoid g() { f<int>(1); }',
     ('_Z1fIiEDTplcl2dvIT_EEclL_ZN1F1tIlEES0_S0_ELl1EEEc',)),
    (1, 'template <class T> decltype(dv<T>() + va(1, 2)) f(char) { return 0; }\nvoid g() { f<int>(1); }',
     ('_Z1fIiEDTplcl2dvIT_EEclL_Z2vaizELi1ELi2EEEc',)),
    (1, 'template <class T> decltype(dv<T>() + *dv<int *>()) f(char) { return 0; }\nvoid g() { f<int>(1); }',
     ('_Z1fIiEDTplcl2dvIT_EEdeclL_Z2dvIPiEOS0_vEEEc',)),
    (1, 'template <class T> decltype(F::s(dv<T>())) f(char) { return 0; }\nvoid g() { f<int>(1); }',
     ('_Z1fIiEDTclL_ZN1F1sEiEcl2dvIT_EEEEc',)),
    (1, 'template <class T> decltype(F::o(dv<T>())) f(char) { return 0; }\nvoid g() { f<int>(1); }',
     ('_Z1fIiEDTclsr1FE1ocl2dvIT_EEEEc',)),
    (1, 'template <class T> decltype(dv<T>() + n::three(dv<const long &>(), five(n::two(1, 2)))) f(char) { '
     'return 0; }\nvoid g() { f<int>(1); }',
     ('_Z1fIiEDTplcl2dvIT_EEclL_ZN1n5threeIlEES0_S0_iEclL_Z2dvIRKlEOS0_vEEclL_Z4fiveiEclL_ZNS1_3twoEiiELi1ELi2EEEEEc',)),
    (1, 'template <class T> decltype((five)(dv<T>())) f(char) { return 0; }\nvoid g() { f<int>(1); }',
     ('_Z1fIiEDTclL_Z4fiveiEcl2dvIT_EEEEc',)),
    (1, 'template <class T> decltype(five(dv<T>())) f(char) { return 0; }\nvoid g() { f<int>(1); }',
     ('_Z1fIiEDTcl4fivecl2dvIT_EEEEc',)),
    (1, 'template <class T> decltype(dv<T>() + n::two(1, 2)) f(char) { return 0; }\nvoid g() { f<int>(1); }',
     ('_Z1fIiEDTplcl2dvIT_EEclL_ZN1n3twoEiiELi1ELi2EEEc',)),
    (1, 'template <class T> decltype(dv<T>() + n::three(1, 2)) f(char) { return 0; }\nvoid g() { f<int>(1); }',
     ('_Z1fIiEDTplcl2dvIT_EEclL_ZN1n5threeIiEES0_S0_iELi1ELi2EEEc',)),
    (1, 'template <class T> decltype(dv<T>() + n::three(1L, 2)) f(char) { return 0; }\nvoid g() { f<int>(1); }',
     ('_Z1fIiEDTplcl2dvIT_EEclL_ZN1n5threeIlEES0_S0_iELl1ELi2EEEc',)),
    (1, 'template <class T> decltype(dv<T>() + n::four<int, 7>(nullptr)) f(char) { return 0; }\n'
     'void g() { f<int>(1); }',
     ('_Z1fIiEDTplcl2dvIT_EEclL_ZN1n4fourIiLi7EEES0_PS0_ELDnEEEc',)),
    (1, 'template <class T> decltype(dv<T>() + F::s(1)) f(char) { return 0; }\nvoid g() { f<int>(1); }',
     ('_Z1fIiEDTplcl2dvIT_EEclL_ZN1F1sEiELi1EEEc',)),
    (2, 'template <class T> decltype(n::two(dv<T>())) f(char) { return 0; }\nvoid g() { f<n::O>(1); }',
     ('_Z1fIN1n1OEEDTclsr1nE3twocl2dvIT_EEEEc',)),
    (2, 'template <class T> decltype(F::o(dv<T>())) f(char) { return 0; }\nvoid g() { f<int>(1); }',
     ('_Z1fIiEDTclsr1FE1ocl2dvIT_EEEEc',)),
    (2, 'template <class T> decltype(F::t(dv<T>())) f(char) { return 0; }\nvoid g() { f<int>(1); }',
     ('_Z1fIiEDTclsr1FE1tcl2dvIT_EEEEc',)),
    (2, 'template <class T> decltype(va(1, dv<T>())) f(char) { return 0; }\nvoid g() { f<int>(1); }',
     ('_Z1fIiEDTcl2vaLi1Ecl2dvIT_EEEEc',)),
    (2, 'template <class T> decltype(::va(1, dv<T>())) f(char) { return 0; }\nvoid g() { f<int>(1); }',
     ('_Z1fIiEDTclL_Z2vaizELi1Ecl2dvIT_EEEEc',)),
    (2, 'template <class T> decltype(dv<T>() + Id<int>::o(3L)) f(char) { return 0; }\nvoid g() { f<int>(1); }',
     ('_Z1fIiEDTplcl2dvIT_EEclL_ZN2IdIiE1oElELl3EEEc',)),
    (2, 'template <class T> decltype(dv<T>() + n::O::I::o(3L)) f(char) { return 0; }\nvoid g() { f<int>(1); }',
     ('_Z1fIiEDTplcl2dvIT_EEclL_ZN1n1O1I1oElELl3EEEc',)),
    (2, 'template <class T> decltype((n::two)(dv<T>(), 1)) f(char) { return 0; }\nvoid g() { f<int>(1); }',
     ('_Z1fIiEDTclsr1nE3twocl2dvIT_EELi1EEEc',)),
    (2, 'template <class T> decltype(n::O::o(dv<T>())) f(char) { return 0; }\nvoid g() { f<int>(1); }',
     ('_Z1fIiEDTclsr1n1OE1ocl2dvIT_EEEEc',)),
    (2, 'template <class T> decltype(n::O::I::o(dv<T>())) f(char) { return 0; }\nvoid g() { f<int>(1); }',
     ('_Z1fIiEDTclsr1n1O1IE1ocl2dvIT_EEEEc',)),
    (2, 'template <class T> decltype(::n::O::o(dv<T>())) f(char) { return 0; }\nvoid g() { f<int>(1); }',
     ('_Z1fIiEDTclgssr1n1OE1ocl2dvIT_EEEEc',)),
    (2, 'template <class T> decltype(G::o(dv<T>())) f(char) { return 0; }\nvoid g() { f<int>(1); }',
     ('_Z1fIiEDTclsr1GE1ocl2dvIT_EEEEc',)),
    (2, 'template <class T> decltype(Id<int>::o(dv<T>())) f(char) { return 0; }\nvoid g() { f<int>(1); }',
     ('_Z1fIiEDTclsr2IdIiEE1ocl2dvIT_EEEEc',)),
    (2, 'template <class T> decltype(Id<T>::o(1)) f(char) { return 0; }\nvoid g() { f<int>(1); }',
     ('_Z1fIiEDTclsr2IdIT_EE1oLi1EEEc',)),
    (2, 'template <class T> decltype(F::t<T>(dv<T>())) f(char) { return 0; }\nvoid g() { f<int>(1); }',
     ('_Z1fIiEDTclsr1FE1tIT_Ecl2dvIS0_EEEEc',)),
    (3, 'struct Slot { int v; };\n'
     'struct Pol { template <class F> static decltype(auto) apply(F f, Slot &s) { return f(s); } };\n'
     'template <class Policy> struct Tr {\n'
     '  using slot_type = Slot;\n'
     '  static Slot &element(slot_type *s) { return *s; }\n'
     '  template <class P = Policy> static auto key(slot_type *slot) -> decltype(P::apply(Key(), '
     'Tr::element(slot))) { return P::apply(Key(), Tr::element(slot)); }\n'
     '  template <class P = Policy> static auto key2(slot_type *slot) -> decltype(P::apply(Key(), '
     'element(slot))) { return P::apply(Key(), element(slot)); }\n'
     '};\nint cpp_test_entry() { Slot s = {4}; Tr<Pol>::key(&s) += 3; return s.v * 10 + Tr<Pol>::key2(&s); }',
     ('_ZN2TrI3PolE3keyIS0_EEDTclsrT_5applycv3Key_EclL_ZNS1_7elementEP4SlotEfp_EEES6_',
      '_ZN2TrI3PolE4key2IS0_EEDTclsrT_5applycv3Key_EclL_ZNS1_7elementEP4SlotEfp_EEES6_',
      '_ZN2TrI3PolE7elementEP4Slot',
      '_ZN3Pol5applyI3KeyEEDcT_R4Slot',
      '_ZNK3KeyclI4SlotEERiRT_',)),
    (3, 'struct Slot { int v; };\n'
     'struct Pol { template <class F> static decltype(auto) apply(F f, Slot &s) { return f(s); } static '
     'Slot &element(Slot *s) { return *s; } };\n'
     'template <class Policy, class = void> struct Base { using slot_type = Slot; template <class P = '
     'Policy> static constexpr auto element(slot_type *s) -> decltype(P::element(s)) { return '
     'P::element(s); }\n'
     '  template <class T, class U = T> static constexpr T two(U u) { return u; } static int one(int); };\n'
     'template <class Policy, class = void> struct Tr : Base<Policy> {\n'
     '  using slot_type = Slot;\n'
     '  template <class P = Policy> static auto key(slot_type *slot) -> decltype(P::apply(Key(), '
     'Tr::element(slot))) { return P::apply(Key(), Tr::element(slot)); }\n'
     '};\nint cpp_test_entry() { Slot s = {4}; Tr<Pol>::key(&s) += 3; return s.v * 10; }',
     ('_ZN2TrI3PolvE3keyIS0_EEDTclsrT_5applycv3Key_EclL_ZN4BaseIS0_vE7elementIS0_EEDTclsrS3_7elementfL0p_EEP4SlotEfp_EEESA_',
      '_ZN3Pol5applyI3KeyEEDcT_R4Slot',
      '_ZN4BaseI3PolvE7elementIS0_EEDTclsrT_7elementfp_EEP4Slot',
      '_ZNK3KeyclI4SlotEERiRT_',)),
    (3, 'struct Slot { int v; };\n'
     'struct Pol { template <class F> static decltype(auto) apply(F f, Slot &s) { return f(s); } static '
     'Slot &element(Slot *s) { return *s; } };\n'
     'template <class Policy, class = void> struct Base { using slot_type = Slot; template <class P = '
     'Policy> static constexpr auto element(slot_type *s) -> decltype(P::element(s)) { return '
     'P::element(s); }\n'
     '  template <class T, class U = T> static constexpr T two(U u) { return u; } static int one(int); };\n'
     'template <class Policy, class = void> struct Tr : Base<Policy> {\n'
     '  using slot_type = Slot;\n'
     '  template <class P = Policy> static auto key(slot_type *slot) -> decltype(P::apply(Key(), '
     'Base<Policy>::element(slot))) { return P::apply(Key(), Tr::element(slot)); }\n'
     '};\nint cpp_test_entry() { Slot s = {4}; Tr<Pol>::key(&s) += 3; return s.v * 10; }',
     ('_ZN2TrI3PolvE3keyIS0_EEDTclsrT_5applycv3Key_EclL_ZN4BaseIS0_vE7elementIS0_EEDTclsrS3_7elementfL0p_EEP4SlotEfp_EEESA_',
      '_ZN3Pol5applyI3KeyEEDcT_R4Slot',
      '_ZN4BaseI3PolvE7elementIS0_EEDTclsrT_7elementfp_EEP4Slot',
      '_ZNK3KeyclI4SlotEERiRT_',)),
    (3, 'struct Slot { int v; };\n'
     'struct Pol { template <class F> static decltype(auto) apply(F f, Slot &s) { return f(s); } static '
     'Slot &element(Slot *s) { return *s; } };\n'
     'template <class Policy, class = void> struct Base { using slot_type = Slot; template <class P = '
     'Policy> static constexpr auto element(slot_type *s) -> decltype(P::element(s)) { return '
     'P::element(s); }\n'
     '  template <class T, class U = T> static constexpr T two(U u) { return u; } static int one(int); };\n'
     'template <class Policy, class = void> struct Tr : Base<Policy> {\n'
     '  using slot_type = Slot;\n'
     '  template <class P = Policy> static auto key(slot_type *slot) -> decltype(P::apply(Key(), '
     'Tr::template element<P>(slot))) { return P::apply(Key(), Tr::element(slot)); }\n'
     '};\nint cpp_test_entry() { Slot s = {4}; Tr<Pol>::key(&s) += 3; return s.v * 10; }',
     ('_ZN2TrI3PolvE3keyIS0_EEDTclsrT_5applycv3Key_Eclsr2TrE7elementIS3_Efp_EEEP4Slot',
      '_ZN3Pol5applyI3KeyEEDcT_R4Slot',
      '_ZN4BaseI3PolvE7elementIS0_EEDTclsrT_7elementfp_EEP4Slot',
      '_ZNK3KeyclI4SlotEERiRT_',)),
    (3, 'struct Slot { int v; };\n'
     'struct Pol { template <class F> static decltype(auto) apply(F f, Slot &s) { return f(s); } static '
     'Slot &element(Slot *s) { return *s; } };\n'
     'template <class Policy, class = void> struct Base { using slot_type = Slot; template <class P = '
     'Policy> static constexpr auto element(slot_type *s) -> decltype(P::element(s)) { return '
     'P::element(s); }\n'
     '  template <class T, class U = T> static constexpr T two(U u) { return u; } static int one(int); };\n'
     'template <class Policy, class = void> struct Tr : Base<Policy> {\n'
     '  using slot_type = Slot;\n'
     '  template <class P = Policy> static auto key(slot_type *slot) -> decltype(P::apply(Key(), '
     'Tr::template element<>(slot))) { return P::apply(Key(), Tr::element(slot)); }\n'
     '};\nint cpp_test_entry() { Slot s = {4}; Tr<Pol>::key(&s) += 3; return s.v * 10; }',
     ('_ZN2TrI3PolvE3keyIS0_EEDTclsrT_5applycv3Key_EclL_ZN4BaseIS0_vE7elementIS0_EEDTclsrS3_7elementfL0p_EEP4SlotEfp_EEESA_',
      '_ZN3Pol5applyI3KeyEEDcT_R4Slot',
      '_ZN4BaseI3PolvE7elementIS0_EEDTclsrT_7elementfp_EEP4Slot',
      '_ZNK3KeyclI4SlotEERiRT_',)),
    (3, 'struct Slot { int v; };\n'
     'struct Pol { template <class F> static decltype(auto) apply(F f, Slot &s) { return f(s); } static '
     'Slot &element(Slot *s) { return *s; } };\n'
     'template <class Policy, class = void> struct Base { using slot_type = Slot; template <class P = '
     'Policy> static constexpr auto element(slot_type *s) -> decltype(P::element(s)) { return '
     'P::element(s); }\n'
     '  template <class T, class U = T> static constexpr T two(U u) { return u; } static int one(int); };\n'
     'template <class Policy, class = void> struct Tr : Base<Policy> {\n'
     '  using slot_type = Slot;\n'
     '  template <class P = int> static auto key(P x) -> decltype(x + Tr::template two<long>(3)) { return '
     '3; }\n};\nint cpp_test_entry() { Slot s = {4}; s.v += Tr<Pol>::key(1); return s.v * 10; }',
     ('_ZN2TrI3PolvE3keyIiEEDTplfp_clL_ZN4BaseIS0_vE3twoIliEET_T0_ELi3EEES6_',)),
    (3, 'struct Slot { int v; };\n'
     'struct Pol { template <class F> static decltype(auto) apply(F f, Slot &s) { return f(s); } static '
     'Slot &element(Slot *s) { return *s; } };\n'
     'template <class Policy, class = void> struct Base { using slot_type = Slot; template <class P = '
     'Policy> static constexpr auto element(slot_type *s) -> decltype(P::element(s)) { return '
     'P::element(s); }\n'
     '  template <class T, class U = T> static constexpr T two(U u) { return u; } static int one(int); };\n'
     'template <class Policy, class = void> struct Tr : Base<Policy> {\n'
     '  using slot_type = Slot;\n'
     '  template <class P = int> static auto key(P x) -> decltype(x + Tr::one(3)) { return 3; }\n'
     '};\nint cpp_test_entry() { Slot s = {4}; s.v += Tr<Pol>::key(1); return s.v * 10; }',
     ('_ZN2TrI3PolvE3keyIiEEDTplfp_clL_ZN4BaseIS0_vE3oneEiELi3EEET_',)),
    (3, 'struct Slot { int v; };\n'
     'struct Pol { template <class F> static decltype(auto) apply(F f, Slot &s) { return f(s); } static '
     'Slot &element(Slot *s) { return *s; } };\n'
     'template <class Policy, class = void> struct Base { using slot_type = Slot; template <class P = '
     'Policy> static constexpr auto element(slot_type *s) -> decltype(P::element(s)) { return '
     'P::element(s); }\n'
     '  template <class T, class U = T> static constexpr T two(U u) { return u; } static int one(int); };\n'
     'template <class Policy, class = void> struct Tr : Base<Policy> {\n'
     '  using slot_type = Slot;\n'
     '  template <class P = int> static auto key(P x, int i) -> decltype(x + Tr::one(i)) { return 3; }\n'
     '};\nint cpp_test_entry() { Slot s = {4}; s.v += Tr<Pol>::key(1, 2); return s.v * 10; }',
     ('_ZN2TrI3PolvE3keyIiEEDTplfp_clL_ZN4BaseIS0_vE3oneEiEfp0_EET_i',)),
    (None, 'template <class T> auto g(T x) -> decltype(x + 1) { return x; } int cpp_test_entry() { return g(3); }',
     ('_Z1gIiEDTplfp_Li1EET_',)),
    (None, 'template <class T> auto f(T x) -> decltype(x + 1) (*)() { return nullptr; } int cpp_test_entry() { '
     'return f(1) == nullptr; }',
     ('_Z1fIiEPFDTplfL0p_Li1EEvET_',)),
    (None, 'template <class T> auto f(T x) -> void (*)(decltype(x + 1)) { return nullptr; } int cpp_test_entry() '
     '{ return f(1) == nullptr; }',
     ('_Z1fIiEPFvDTplfL1p_Li1EEET_',)),
    (None, 'template <class T> auto g(T x) -> decltype(x + 1) { return x; } template <int (*F)(int)> int f() { '
     'return F(3); } int cpp_test_entry() { return f<&g<int>>(); }',
     ('_Z1fIXadL_Z1gIiEDTplfL0p_Li1EET_EEEiv',
      '_Z1gIiEDTplfp_Li1EET_',)),
    (None, 'template <class T> auto g(T x) -> decltype(x + 1) { return x; } template <int (*F)(int)> int f(int) '
     '{ return F(3); } template <int (*F)(int)> int h() { return F(3); } int cpp_test_entry() { return '
     'h<&f<&g<int>>>(); }',
     ('_Z1fIXadL_Z1gIiEDTplfL0p_Li1EET_EEEii',
      '_Z1gIiEDTplfp_Li1EET_',
      '_Z1hIXadL_Z1fIXadL_Z1gIiEDTplfL1p_Li1EET_EEEiiEEEiv',)),
    (None, 'template <class T> auto g(T x) -> decltype(x + 1) { return x; } template <class T, int (*F)(int)> '
     'auto h(T x) -> decltype(x + 1) { return F(3); } int cpp_test_entry() { return h<int, &g<int>>(1); }',
     ('_Z1gIiEDTplfp_Li1EET_',
      '_Z1hIiXadL_Z1gIiEDTplfL0p_Li1EET_EEES1_S2_',)),
    (None, 'template <class T> auto g(T x) -> decltype(x + 1) { return x; } template <int (&F)(int)> int h() { '
     'return F(3); } int cpp_test_entry() { return h<g<int>>(); }',
     ('_Z1gIiEDTplfp_Li1EET_',
      '_Z1hIL_Z1gIiEDTplfL0p_Li1EET_EEiv',)),
    (4, 'template <class T> decltype(dv<const H &>()(dv<T>())) f(T t) { return 1; } int g() { return f(3) + '
     "f('a'); }",
     ('_Z1fIcEDTclclL_Z2dvIRK1HEOT_vEEcl2dvIS4_EEEES4_',
      '_Z1fIiEDTclclL_Z2dvIRK1HEOT_vEEcl2dvIS4_EEEES4_',)),
    (4, 'template <class T> decltype(dv<const H &>() + dv<T>()) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTplclL_Z2dvIRK1HEOT_vEEcl2dvIS4_EEES4_',)),
    (4, 'template <class K> struct R { template <class T, class... A> TT<decltype(dv<const K &>()(dv<const T '
     '&>()))> *f(const T &t, const A &...) const { return nullptr; } }; int g() { R<H>().f(3, 4, 5); '
     'R<H>().f(3); return 0; }',
     ('_ZNK1RI1HE1fIiJEEEP2TTIDTclclL_Z2dvIRKS0_EOT_vEEcl2dvIRKS7_EEEEESA_DpRKT0_',
      '_ZNK1RI1HE1fIiJiiEEEP2TTIDTclclL_Z2dvIRKS0_EOT_vEEcl2dvIRKS7_EEEEESA_DpRKT0_',)),
    (4, 'template <class T> decltype(static_cast<const H &>(gh)(dv<T>())) f(T t) { return 1; } int g() { '
     'return f(3); }',
     ('_Z1fIiEDTclscK1HL_Z2ghEcl2dvIT_EEEES2_',)),
    (4, 'template <class T> decltype(dv<const H &>().m(dv<T>())) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTcldtclL_Z2dvIRK1HEOT_vEE1mcl2dvIS4_EEEES4_',)),
    (4, 'template <class T> decltype(gh.m(dv<T>())) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTcldtL_Z2ghE1mcl2dvIT_EEEES0_',)),
    (4, 'template <class T> decltype(dv<const G &>().h()(dv<T>())) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTclcldtclL_Z2dvIRK1GEOT_vEE1hEcl2dvIS4_EEEES4_',)),
    (5, 'template <class T> decltype(gg.b(dv<T>())) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTcldtL_Z2ggE1bcl2dvIT_EEEES0_',)),
    (5, 'template <class T> decltype(hp->m(dv<T>())) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTclptL_Z2hpE1mcl2dvIT_EEEES0_',)),
    (5, 'template <class T> decltype(pt->m(dv<T>())) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTclptL_Z2ptE1mcl2dvIT_EEEES0_',)),
    (5, 'template <class T> decltype(pp->m(dv<T>())) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTclptL_Z2ppE1mcl2dvIT_EEEES0_',)),
    (4, 'template <class K> struct R { template <class T> decltype(dv<const K &>()(dv<const T &>())) f(T t) { '
     "return 1; } }; int g() { return R<H>().f(3) + R<H>().f('a'); }",
     ('_ZN1RI1HE1fIcEEDTclclL_Z2dvIRKS0_EOT_vEEcl2dvIRKS6_EEEES6_',
      '_ZN1RI1HE1fIiEEDTclclL_Z2dvIRKS0_EOT_vEEcl2dvIRKS6_EEEES6_',)),
    (5, 'template <class T> decltype(gg.p()->m(dv<T>())) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTclptcldtL_Z2ggE1pE1mcl2dvIT_EEEES0_',)),
    (5, 'template <class T> decltype(gd.h().m(dv<T>())) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTcldtcldtL_Z2gdE1hE1mcl2dvIT_EEEES0_',)),
    (5, 'template <class T> decltype(gh.k + dv<T>()) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTpldtL_Z2ghE1kcl2dvIT_EEES0_',)),
    (5, 'template <class T> decltype(gh.s(dv<T>())) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTcldtL_Z2ghE1scl2dvIT_EEEES0_',)),
    (5, 'template <class T> decltype(gh.t(dv<T>())) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTcldtL_Z2ghE1tcl2dvIT_EEEES0_',)),
    (5, 'template <class T> decltype(gh.template e<T>()) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTcldtL_Z2ghE1eIT_EEES0_',)),
    (5, 'template <class T> decltype(gh.t<T>(T())) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTcldtL_Z2ghE1tIT_EcvS0__EEES0_',)),
    (5, 'template <class T> decltype(dv<T>() + gh.m(1)) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTplcl2dvIT_EEcldtL_Z2ghE1mLi1EEES0_',)),
    (4, 'template <class T> decltype(H()(dv<T>())) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTclcv1H_Ecl2dvIT_EEEES1_',)),
    (5, 'template <class T> auto f2(T t, const H &h) -> decltype(h.m(t)) { return 1; } int g() { return f2(3, '
     'gh); }',
     ('_Z2f2IiEDTcldtfp0_1mfp_EET_RK1H',)),
    (5, 'template <class T> auto f2(T t, const H &h) -> decltype(h.m(1) + t) { return 1; } int g() { return '
     'f2(3, gh); }',
     ('_Z2f2IiEDTplcldtfp0_1mLi1EEfp_ET_RK1H',)),
    (5, 'template <class T> auto f2(T t, const Pt &h) -> decltype(h->m(t)) { return 1; } int g() { return '
     'f2(3, pt); }',
     ('_Z2f2IiEDTclptfp0_1mfp_EET_RK2Pt',)),
    (5, 'template <class T> auto f2(T t, const H &h) -> decltype(h.k + t) { return 1; } int g() { return '
     'f2(3, gh); }',
     ('_Z2f2IiEDTpldtfp0_1kfp_ET_RK1H',)),
    (5, 'template <class T> decltype((gh.m)(dv<T>())) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTcldtL_Z2ghE1mcl2dvIT_EEEES0_',)),
    (5, 'template <class T> decltype(gg.p()->k + T()) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTplptcldtL_Z2ggE1pE1kcvT__EES0_',)),
    (4, 'template <class T> decltype(H{}(dv<T>())) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTcltl1HEcl2dvIT_EEEES1_',)),
    (4, 'template <class T> decltype(mk()(dv<T>())) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTclclL_Z2mkvEEcl2dvIT_EEEES0_',)),
    (4, 'template <class T> decltype(mk2(1)(dv<T>())) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTclclL_Z3mk2iELi1EEcl2dvIT_EEEES0_',)),
    (4, 'template <class T> decltype(gh(dv<T>())) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTclL_Z2ghEcl2dvIT_EEEES0_',)),
    (4, 'template <class T> decltype((gh)(dv<T>())) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTclL_Z2ghEcl2dvIT_EEEES0_',)),
    (4, 'template <class T> decltype(dv<const H &>()[dv<T>()]) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTixclL_Z2dvIRK1HEOT_vEEcl2dvIS4_EEES4_',)),
    (6, 'template <class T> decltype(static_cast<T &&>(dv<T>())) f(T t);template <class T> '
     'decltype(static_cast<T &&>(dv<T>())) f(T t) { return static_cast<T &&>(*(T *)nullptr); } int g() { '
     'f(3); }',
     ('_Z1fIiEDTscT_cl2dvIS0_EEES0_',)),
    (6, 'template <class T> using R = const T &; template <class T> decltype(R<T>(dv<T &>()) + 1) f(T t) { '
     'return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTplcvKT_cl2dvIRS0_EELi1EES0_',)),
    (6, 'template <class T> using R = const T &; template <class T> decltype(static_cast<R<T>>(dv<T &>()) + '
     '1) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTplscKT_cl2dvIRS0_EELi1EES0_',)),
    (6, 'template <class T> decltype(static_cast<const T>(dv<T &>()) + 1) f(T t) { return 1; } int g() { '
     'return f(3); }',
     ('_Z1fIiEDTplscKT_cl2dvIRS0_EELi1EES0_',)),
    (6, 'template <class T> decltype(static_cast<const int>(dv<T>()) + 1) f(T t) { return 1; } int g() { '
     'return f(3); }',
     ('_Z1fIiEDTplscicl2dvIT_EELi1EES0_',)),
    (6, 'template <class T> decltype((const int)(dv<T>()) + T()) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTplcvicl2dvIT_EEcvS0__EES0_',)),
    (6, 'template <class T> decltype((const T *)(dv<T *>()) + 1) f(T t) { return nullptr; } int g() { return '
     'f(3) != nullptr; }',
     ('_Z1fIiEDTplcvPKT_cl2dvIPS0_EELi1EES0_',)),
    (6, 'template <class T> decltype(static_cast<const T &>(dv<T &>()) + 1) f(T t) { return 1; } int g() { '
     'return f(3); }',
     ('_Z1fIiEDTplscKT_cl2dvIRS0_EELi1EES0_',)),
    (6, 'template <class T> decltype((const T &)(dv<T &>()) + 1) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTplcvKT_cl2dvIRS0_EELi1EES0_',)),
    (6, 'template <class T> decltype(const_cast<T &>(dv<const T &>()) + 1) f(T t) { return 1; } int g() { '
     'return f(3); }',
     ('_Z1fIiEDTplccT_cl2dvIRKS0_EELi1EES0_',)),
    (6, 'template <class T> decltype(reinterpret_cast<T &>(dv<const T *&>()) + 1) f(T t) { return 1; } int '
     'g() { return f(3); }',
     ('_Z1fIiEDTplrcT_cl2dvIRPKS0_EELi1EES0_',)),
    (6, 'template <class T> decltype(static_cast<int>(dv<T>()) + 1) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTplscicl2dvIT_EELi1EES0_',)),
    (6, 'template <class T> decltype(static_cast<int &&>(dv<T>()) + 1) f(T t) { return 1; } int g() { return '
     'f(3); }',
     ('_Z1fIiEDTplscicl2dvIT_EELi1EES0_',)),
    (6, 'template <class T> decltype((int)dv<T>()) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTcvicl2dvIT_EEES0_',)),
    (6, 'template <class T> decltype(T(dv<T>())) f(T t) { return 1; } int g() { return f(3); }',
     ('_Z1fIiEDTcvT_cl2dvIS0_EEES0_',)),
    (None, 'struct K { int n; int (*f)(int); }; static int dbl(int v) { return v * 2; } static const K one = {5, '
     'dbl}; extern const K two; const K two = {6, nullptr}; template <const K &KEM> struct Ad { Ad() = '
     'delete; static int run(int v) { return KEM.f ? KEM.f(v) + KEM.n : KEM.n; } static constexpr const K '
     '*p = &KEM; }; int cell = 3; template <int &R> int bump() { return ++R; } template <int *P, class T> '
     'struct Pt { T get() { return *P; } };\n'
     'int cpp_test_entry() { int r = Ad<one>::run(4) + Ad<two>::run(1) * 100 + (Ad<one>::p == &one) * '
     '1000; r += bump<cell>() * 10000; Pt<&cell, long> p; return r + p.get() * 100000; }',
     ('_Z4bumpIL_Z4cellEEiv',
      '_ZN2AdIL_Z3twoEE3runEi',
      '_ZN2AdIL_ZL3oneEE3runEi',
      '_ZN2PtIXadL_Z4cellEElE3getEv',)),
)


def unit(head, declarations):
    return ('' if head is None else HEADS[head] + '\n') + declarations


@pytest.mark.parametrize('head,declarations,names', FORMS, ids=[row[2][0] for row in FORMS])
def test_names_are_those_of_the_abi(head, declarations, names):
    parser = CppParser('arm64-apple-darwin')
    parser.parse(preprocess_cpp(unit(head, declarations), target_triple='arm64-apple-darwin', source_name='unit.cpp'))
    found = {getattr(entry.value, 'c_name', None) for entry in parser.instance_registry.entries.values()}
    assert not set(names) - found


@pytest.mark.parametrize('head,declarations,names', FORMS, ids=[row[2][0] for row in FORMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_uses_the_same_names(head, declarations, names, tmp_path):
    symbols = reference_symbols(unit(head, declarations), tmp_path)
    assert not {name for name in names if not {name, '_' + name} & symbols}
