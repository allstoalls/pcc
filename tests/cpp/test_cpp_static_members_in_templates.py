"""Function templates that name static members and aliases of their body.

N4659 [temp.res], [class.static].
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
    ('static-constant', 4, r'''
struct C {
  static int total;
};
int C::total = 0;
template <class T>
int two(T t) {
  C::total += t;
  return C::total;
}
int cpp_test_entry() { return two(4); }
'''),
    ('static-array', 12, r'''
struct C {
  static int total;
};
int C::total = 0;
template <class T>
int two(T t) {
  C::total = 5;
  C::total++;
  C::total += 2;
  C::total += sizeof(T);
  return C::total;
}
int cpp_test_entry() { return two(4); }
'''),
    ('inherited-static-member', 4, r'''
struct C {
  static int total;
};
int C::total = 0;
template <class T>
int two(T t) {
  C::total = t;
  return C::total;
}
int cpp_test_entry() { return two(4); }
'''),
    ('static-member-of-an-argument', 9, r'''
struct C {
  static int total;
  template <class K>
  static int DoIt() {
    total += int(sizeof(K));
    return total;
  }
};
int C::total = 1;
int cpp_test_entry() { return C::DoIt<long>(); }
'''),
    ('several-static-members', 9148, r'''
struct C {
  static int total;
  template <class K>
  static int DoIt() {
    total += int(sizeof(K));
    return total;
  }
  template <class K>
  int inst(K k) {
    total = 3;
    n += k;
    return n + total;
  }
  int n = 1;
};
int C::total = 0;
static int g;
template <class T>
int two(T t) {
  g += 2;
  C::total += t;
  return g + C::total;
}
int cpp_test_entry() {
  C c;
  return C::DoIt<long>() + 10 * two(4) + 1000 * c.inst(5);
}
'''),
    ('alias-as-a-qualifier', 18033097, r'''
struct NAT {};
struct Checker {
  static int total;
  static void Sink(...) {}
  template <class... A>
  static void Take(A... a) {
    int v[] = {0, a...};
    for (int i : v) total += i;
  }
  template <class K>
  static int DoIt() {
    total += int(sizeof(K));
    return int(sizeof(K));
  }
  template <class... Ts>
  friend void check();

 private:
  static int hidden;
};
int Checker::total = 0;
int Checker::hidden = 9;
template <class... Ts>
inline void check() {
  using Helper = Checker;
  Helper::Sink(Helper::DoIt<Ts>()...);
  Helper::Take(Helper::DoIt<Ts>()...);
  Helper::total += Helper::hidden * 1000;
}
template <class T>
int one(T t) {
  typedef Checker H;
  H::total = 5;
  return H::DoIt<T>() + H::total * 10 + t;
}
int cpp_test_entry() {
  check<char, long, short>();
  check<>();
  int r = Checker::total;
  return r * 1000 + one(3);
}
'''),
    ('conditional-noexcept', 321209, r'''
struct St {
  int v;
};
template <class T>
struct Fwd {
  using type = T &&;
};
template <class T>
struct Fwd<T &> {
  using type = T &;
};
template <class T>
using FT = typename Fwd<T>::type;
template <bool N, class R, class Q, class... P>
R inv(St *const s, FT<P>... a) noexcept(N) {
  return s->v + (static_cast<FT<P>>(a) + ... + 0);
}
template <bool N, class R, class... P>
struct C {
  R (*p)(St *, FT<P>...) noexcept(N);
  C() { p = (inv<N, R, int, P...>); }
  R go(St *s, P... a) { return p(s, static_cast<FT<P>>(a)...); }
};
int (*pick(bool b))(int) noexcept;
static int x1(int v) noexcept { return v + 1; }
static int x2(int v) noexcept { return v + 2; }
int (*pick(bool b))(int) noexcept { return b ? x1 : x2; }
int cpp_test_entry() {
  St s{5};
  C<true, int, int, int &> a;
  C<false, long, int> b;
  int q = 3;
  auto f = pick(true);
  static_assert(noexcept(inv<true, int, int, int>(&s, 1)) && !noexcept(inv<false, int, int, int>(&s, 1)) &&
                    noexcept(a.p(&s, 1, q)) && !noexcept(b.p(&s, 1)) && noexcept(f(1)),
                "");
  return a.go(&s, 1, q) + b.go(&s, 7) * 100 + pick(true)(1) * 10000 + pick(false)(1) * 100000;
}
'''),
    ('result-that-expands-a-pack', 72322211, r'''
template <bool B, class T>
struct E {};
template <class T>
struct E<true, T> {
  typedef T type;
};
template <int&... X, typename C>
constexpr auto f(C& c) noexcept -> typename E<sizeof(C) == 4, int>::type {
  return c + 1;
}
template <int&... X, typename C>
constexpr auto f(C& c) noexcept -> typename E<sizeof(C) != 4, long>::type {
  return c + 2;
}
template <class... A>
struct Q {
  int v;
  template <class... B>
  Q(B... b) : v(sizeof...(b)) {}
  template <class... B>
  auto g(B... b) const -> typename E<true, int>::type {
    return v * 10 + sizeof...(b);
  }
};
struct L {
  int a;
  ::E<true, int>::type b;
  template <class... B>
  L(B... x) : a{int(sizeof...(x))}, b{7} {}
};
int cpp_test_entry() {
  int a = 10;
  long b = 20;
  Q<int, char> q(1, 2, 3);
  L l(1, 2);
  return f(a) + f(b) * 100 + q.g(1, 2) * 10000 + l.a * 1000000 + l.b * 10000000;
}
'''),
)
VALID = (
    'struct A { virtual void f() {} protected: A() = default; A(const A &) = default; A &operator=(const A '
    '&) = default; int k = 3; }; struct B : A { int v = 4; int s() { return k + v; } }; int f() { B b, c = '
    'b; b = c; return c.s(); }',
    'class A { A(const A &) = default; public: A() {} int v = 1; A copy() { return *this; } }; int f() { A '
    'a; return a.copy().v; }',
    'template <class... Ts> struct T; template <class T, unsigned long I, class Tag> struct St { T v; }; '
    'template <class... Ts> struct Tag; template <unsigned long... I> struct Seq; template <class D, class '
    'I> struct Im; template <class... Ts, unsigned long... I> struct Im<T<Ts...>, Seq<I...>> : St<Ts, I, '
    'Tag<Ts...>>... { int n; }; Im<T<int, long, char>, Seq<0, 1, 2>> v;',
    'template <class T, class... Ts> struct A1 { T v; constexpr A1(T x) : v(x) {} }; template <class... '
    "Ts> struct M : A1<Ts, Ts...>... { constexpr M(Ts... a) : A1<Ts, Ts...>(a)... {} }; M<int, char> m(1, 'a');",
    'struct M { explicit M(const volatile M *) {} int v; }; void g(volatile M *p); void f(const volatile M '
    '*q) { M m(q); }',
    'struct B { B &operator=(const B &) = default; int v; B &operator=(int x) { v = x; return *this; } }; '
    'struct D : private B { using B::operator=; int g() { return v; } }; int f() { D d; d = 4; D e; e = d; '
    'return e.g(); }',
    'template <class T> T &&dv(); template <class T> constexpr auto rep(int) -> decltype(long{dv<T>()} == '
    '0) { return true; } template <class T> constexpr auto rep(char) -> bool { return false; } int f() { '
    'return rep<int>(0) + rep<double>(0); }',
    'template <class T> T &&dv(); template <class T> constexpr auto rep(int) -> decltype(long{dv<T>()}) { '
    'return 3; } int f() { return rep<int>(0); }',
    'template <class T> T &&dv(); template <class T> constexpr auto rep(int) -> decltype(T(dv<T>()) + T{} '
    '+ (T)1 + static_cast<T>(2)) { return 3; } int f() { return rep<int>(0); }',
)
GAPS = (
    ('struct M { int v; volatile int w; void f() volatile {} int g() const volatile { return v; } }; int '
     'f(volatile M *p) { p->f(); return p->g() + p->w + p->v; }',
     'cpp.unsupported.member-qualifiers'),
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
