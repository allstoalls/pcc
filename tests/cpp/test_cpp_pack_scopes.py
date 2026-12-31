"""Where a pack is expanded and which names hide it.

N4659 [temp.variadic], [expr.prim.fold], [class.base.init]/17.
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
    ('initializer-lists', 302019400, r'''
template <class T>
T &&fwd(T &v) {
  return static_cast<T &&>(v);
}
static int copies, moves;
struct Item {
  int v;
  Item(int a) : v(a) {}
  Item(const Item &o) : v(o.v) { ++copies; }
  Item(Item &&o) : v(o.v) {
    o.v = -1;
    ++moves;
  }
};
struct InPlace {};
template <class... T>
struct Tag {};
template <int... I>
struct Seq {};
template <class T, int I, class G, bool Holds = false>
struct Storage {
  T value;
  constexpr Storage() : value() {}
  template <class V>
  explicit constexpr Storage(InPlace, V &&v) : value(static_cast<V &&>(v)) {}
  constexpr T &get() { return value; }
};
template <class D, class S, bool B>
struct Impl;
template <class... Ts, int... I, bool B>
struct Impl<Tag<Ts...>, Seq<I...>, B> : Storage<Ts, I, Tag<Ts...>>... {
  constexpr Impl() = default;
  template <class... Vs>
  explicit constexpr Impl(InPlace, Vs &&...args)
      : Storage<Ts, I, Tag<Ts...>>(InPlace(), static_cast<Vs &&>(args))... {}
};
template <class T>
struct Holder {
  T held;
  int extra;
  Holder(T a, int e = 0) : held(a), extra(e) {}
  Holder() : held(), extra(77) {}
};
template <class... Ts>
struct All : Holder<Ts>... {
  int count;
  long sum;
  All(Ts... a) : Holder<Ts>(a, sizeof...(Ts))..., count(sizeof...(a)), sum(0) {
    sum = (0L + ... + this->Holder<Ts>::held);
  }
  All(int before, bool, Ts... a) : count{before}, Holder<Ts>{a}..., sum{5} {}
  explicit All(char)
      : Holder<Ts>()..., count(static_cast<int>(sizeof...(Ts)) * 10), sum((0 + ... + Holder<Ts>::extra)) {}
};
template <class... Fs>
struct Overload : Fs... {
  using Fs::operator()...;
  Overload(Fs... fs) : Fs(fs)... {}
};
template <class... Fs>
Overload<Fs...> overload(Fs... fs) {
  return Overload<Fs...>(fs...);
}
struct F1 {
  int k;
  int operator()(int v) const { return v + k; }
};
struct F2 {
  int k;
  int operator()(const char *s) const { return s[0] * k; }
};
template <class... Ts>
struct Outside : Holder<Ts>... {
  int n;
  Outside(int m, Ts... a) : Holder<Ts>(a)..., n(m) {}
};
template <class T, class... Rest>
struct Chain {
  T first;
  int left;
  Chain(T a, Rest... rest) : first(a), left(sizeof...(rest)) {}
  template <class... Us>
  Chain(InPlace, Us... us) : Chain(static_cast<T>((us + ...)), Rest()...) {}
};
constexpr Impl<Tag<int, char>, Seq<0, 1>, true> fixed(InPlace(), 5, 'c');
static_assert(static_cast<const Storage<int, 0, Tag<int, char>> &>(fixed).value == 5, "");
int cpp_test_entry() {
  long total = 0;
  Item item(4);
  Impl<Tag<Item, long, Item>, Seq<0, 1, 2>, false> impl(InPlace(), item, 7, Item(9));
  total = total * 7 + static_cast<Storage<Item, 0, Tag<Item, long, Item>> &>(impl).get().v * 100 +
          static_cast<Storage<long, 1, Tag<Item, long, Item>> &>(impl).get() * 10 +
          static_cast<Storage<Item, 2, Tag<Item, long, Item>> &>(impl).get().v;
  total = total * 7 + copies * 10 + moves;
  Impl<Tag<>, Seq<>, false> none(InPlace{});
  (void)none;
  All<int, long, char> all(3, 40L, 'a');
  total = total * 7 + all.sum + all.count + all.Holder<long>::extra;
  All<int, short> braces(9, true, 6, (short)8);
  total = total * 7 + braces.count * 100 + braces.sum * 10 + braces.Holder<int>::held + braces.Holder<short>::held +
          braces.Holder<int>::extra;
  All<int, short> plain('c');
  total = total * 7 + plain.count + plain.sum;
  All<> empty;
  total = total * 7 + empty.count + empty.sum;
  All<> empty2('x');
  total = total * 7 + empty2.count + empty2.sum;
  auto both = overload(F1{3}, F2{2});
  total = total * 7 + both(4) + both("0");
  Outside<char, long> out(6, 'b', 70L);
  total = total * 7 + out.n + out.Holder<char>::held + out.Holder<long>::held;
  Chain<int, long, char> chain(InPlace(), 1, 2, 3);
  total = total * 7 + chain.first * 10 + chain.left;
  return (int)(total % 2147483647);
}
'''),
    ('partial-specializations', 101213, r'''
template <class V, class T, class... A>
struct I {
  static const int v = 0;
};
template <class...>
using Vd = void;
template <class T>
T &&dv();
template <class T, class... A>
struct I<Vd<decltype(T{dv<A>()...})>, T, A...> {
  static const int v = 1;
};
struct P {
  int a, b;
};
struct Any {
  template <class T>
  operator T() const;
};
template <class T>
int fields() {
  if (I<void, T, Any, Any, Any>::v) return 3;
  if (I<void, T, Any, Any>::v) return 2;
  return I<void, T, Any>::v;
}
struct Q {
  long x;
};
struct R {
  char a;
  int *b;
  double c;
};
int cpp_test_entry() {
  return I<void, P, int, int>::v * 100000 + I<void, P, int, int, int>::v * 10000 + I<void, P>::v * 1000 +
         fields<P>() * 100 + fields<Q>() * 10 + fields<R>();
}
'''),
    ('hidden-pack-names', 278041, r'''
#include <tuple>
#include <utility>
template <class... V>
int captured(V... v) {
  return [v = (0 + ... + v)] { return v * 2; }() + sizeof...(v);
}
template <class... V>
auto staple(V &&...values) {
  return [values = std::tuple<std::decay_t<V>...>(std::forward<V>(values)...)](auto first) mutable {
    return std::tuple_cat(std::tuple<decltype(first)>(first), std::move(values));
  };
}
template <class... V>
int parameter(V... v) {
  auto twice = [](int v) { return v * 2; };
  return (twice(v) + ... + 0);
}
template <class... V>
int block(V... v) {
  int s = 0;
  {
    int v = 3;
    s += v;
    {
      long v = 4;
      s += v;
    }
    s += v;
  }
  for (int v = 0; v < 3; ++v) s += v;
  if (int v = s) s += v;
  while (int v = s % 4) { s += v; }
  s = s * 10 + [&] {
    int v = 7;
    return v + s;
  }();
  return (s + ... + v);
}
template <class... V>
struct Outer {
  template <class... W>
  int f(V... v, W... w) {
    return [v = (0 + ... + v), &c = *this, w = (1 * ... * w)](int x) { return v * 100 + w * 10 + x + sizeof(c); }(3) +
           [w...] { return (0 + ... + w); }() + [](int w, int v) { return w * v; }(5, 6);
  }
};
struct Two {
  int a, b;
};
template <class T>
constexpr const char *name = "other";
template <class T>
constexpr const char *name<T *> = "pointer";
template <>
constexpr const char *name<int> = "int";
static int cells[3] = {4, 5, 6};
template <class T>
inline constexpr int *cell = &cells[0] + sizeof(T) / 4;
static Two two = {8, 9};
template <class T>
constexpr Two *pair_of = &two;
template <class T>
constexpr const T *none = nullptr;
int cpp_test_entry() {
  int r = captured(1, 'a', 3L);
  auto t = staple(4, 'b')(short(2));
  r = r * 3 + std::get<0>(t) + std::get<1>(t) + std::get<2>(t) + sizeof(t);
  r = r * 3 + parameter(1, 2, 3);
  r = r * 3 + block(1, 2);
  r = r * 3 + Outer<int, char>().f(1, 'a', 3, 4);
  r = r * 3 + name<char>[0] + name<char *>[1] + name<int>[2] + *cell<int> + *cell<long> + pair_of<int>->b +
      (none<int> == nullptr);
  const char *const *address = &name<long>;
  return r * 3 + (*address)[1] + sizeof(name<int>);
}
'''),
)
VALID = (
    'template <class T> struct A { T v; A(T a) : v(a) {} }; template <class... Ts> struct M : A<Ts>... { '
    'M(Ts... a) : A<Ts>(a)... {} }; void f() { M<int, long> m(1, 2L); }',
    'template <class T> struct A { T v; A(T a) : v(a) {} }; template <class... Ts> struct M : A<Ts>... { '
    'int n; M(int n, Ts... a) : A<Ts>(a)..., n(n) {} }; void f() { M<int, long> m(1, 1, 2L); }',
    'template <class T> struct A { T v; A(T a) : v(a) {} }; template <class... Ts> struct M : A<Ts>... { '
    'template <class... Us> M(Us... a) : A<Ts>(a)... {} }; void f() { M<int, long> m(1, 2L); }',
    'template <class T, class... U> struct A { T v; A(T a) : v(a) {} }; template <class... Ts> struct M : '
    'A<Ts, Ts...>... { template <class... Us> M(Us... a) : A<Ts, Ts...>(a)... {} }; void f() { M<int, '
    'long> m(1, 2L); }',
    'template <class T> struct A { T v; A(T a) : v(a) {} }; template <class... Ts> struct M : A<Ts>... { '
    'template <class... Us> explicit M(bool, Us &&... a) : A<Ts>(static_cast<Us &&>(a))... {} }; void f() '
    '{ M<int, long> m(true, 1, 2L); }',
    'template <class T> struct A { T v; A() {} }; template <class... Ts> struct M : A<Ts>... { M() : '
    'A<Ts>()... {} }; void f() { M<int, long> m; }',
    'template <class T> struct A { T v; A() {} }; template <class... Ts> struct M : A<Ts>... { M() : '
    'A<Ts>{}... {} }; void f() { M<> m; }',
    'template <class T, int I> struct A { T v; A(T a) : v(a) {} }; template <class D, class S> struct M; '
    'template <int... I> struct Seq {}; template <class... Ts, int... I> struct M<Seq<I...>, void (Ts...)> '
    ': A<Ts, I>... { template <class... Us> explicit M(bool, Us &&... a) : A<Ts, I>(static_cast<Us '
    '&&>(a))... {} }; void f() { M<Seq<0, 1>, void (int, long)> m(true, 1, 2L); }',
    'template <class... T> struct Tag {}; template <class T, int I, class G> struct A { T v; A(T a) : v(a) '
    '{} }; template <class D, class S> struct M; template <int... I> struct Seq {}; template <class... Ts, '
    'int... I> struct M<Seq<I...>, void (Ts...)> : A<Ts, I, Tag<Ts...>>... { template <class... Us> '
    'explicit M(bool, Us &&... a) : A<Ts, I, Tag<Ts...>>(static_cast<Us &&>(a))... {} }; void f() { '
    'M<Seq<0, 1>, void (int, long)> m(true, 1, 2L); }',
    'template <class... T> int f(T... a) { return static_cast<int>((a + ...)) + sizeof (a + ...); } int '
    'g() { return f(1, 2L); }',
    'template <class... T> int f(T... a) { if ((a || ...)) return 1; return -(... - a) + (int)(a * ...); } '
    'int g() { return f(1, 2L); }',
    'template <class... T> int f(T... a) { return (int)(... + a) + !(a && ...); } int g() { return f(1, 2L); }',
    'template <class... T> bool f(T... a) { return noexcept((a + ...)); } int g() { return f(1, 2L); }',
    'template <class... T> int f(T &&... a) { return 1; } template <class... T> int k(T *...) { return 2; '
    '} int g() { return f(1, 2L) + k<int, long>(0, 0); }',
    'template <class A, class B> struct Sm { static const int v = 0; }; template <class A> struct Sm<A, A> '
    '{ static const int v = 1; }; template <class T> using D = T; struct N; template <class... Ts> int '
    'f(Ts &&... a) { return Sm<void(D<Ts> &...), void(N &)>::v; } int g() { return f() + f(1) + f(1, 2); }',
    'template <class A, class B> struct Sm { static const int v = 0; }; template <class A> struct Sm<A, A> '
    '{ static const int v = 1; }; template <class T> struct R { typedef T type; }; template <class... Ts> '
    'int f(Ts... a) { return Sm<void(typename R<Ts>::type &...), void(int &, long &)>::v; } int g() { '
    'return f() + f(1) + f(1, 2L); }',
    'template <class... Ts> int f(Ts... a) { typedef int (*F)(const Ts *...); F p = 0; return p == 0; } '
    'int g() { return f() + f(1) + f(1, 2L); }',
    'int h(int v) { return v; } template <class... Ts> int f(Ts... a) { return h((a & ...)); } int g() { '
    'return f(1, 3); }',
    'template <class... Ts> int f(Ts... a) { return (int)(a * ...); } int g() { return f(2, 3); }',
    'template <class V, class T, class... A> struct I { static const int v = 0; }; template <class...> '
    'using Vd = void; template <class T> T &&dv(); template <class T, class... A> struct '
    'I<Vd<decltype(T{dv<A>()...})>, T, A...> { static const int v = 1; }; struct P { int a, b; }; int g() '
    '{ return I<void, P, int, int>::v * 100 + I<void, P, int, int, int>::v * 10 + I<void, P>::v; }',
    'template <class V, class T, class... A> struct I { static const int v = 0; }; template <class...> '
    'using Vd = void; template <class T> T &&dv(); template <class T, class... A> struct '
    'I<Vd<decltype(T(dv<A>()...))>, T, A...> { static const int v = 1; }; struct P { P(int, int); }; int '
    'g() { return I<void, P, int, int>::v * 100 + I<void, P, int, int, int>::v * 10 + I<void, P>::v; }',
    'template <class V, class F, class... A> struct I { static const int v = 0; }; template <class...> '
    'using Vd = void; template <class T> T &&dv(); template <class F, class... A> struct '
    'I<Vd<decltype(dv<F>()(dv<A>()...))>, F, A...> { static const int v = 1; }; int g() { return I<void, '
    'int (*)(int), int>::v * 10 + I<void, int (*)(int)>::v; }',
    'template <class V, class T, class... A> struct I { static const int v = 0; }; template <class T, '
    'class... A> struct I<typename T::type, T, A...> { static const int v = 1; }; struct P { typedef void '
    'type; }; int g() { return I<void, P, int, int>::v * 100 + I<void, int, int>::v; }',
    '#include <tuple>\n'
    '#include <utility>\n'
    'template <class P, class... V> auto st(P &&p, V &&...values) { return [values = '
    'std::tuple<V...>(std::forward<V>(values)...)](auto first) mutable { return '
    'std::tuple_cat(std::tuple<decltype(first)>(first), std::move(values)); }; } int g() { return '
    "std::get<1>(st(1, 2, 'a')(3)); }",
    'template <class... V> int f(V... v) { return [v = (0 + ... + v)] { return v; }(); } int g() { return '
    "f(1, 'a'); }",
    'template <class... V> int f(V... v) { return [v = (0 + ... + v)](int v2) { return v + v2; }(3); } int '
    "g() { return f(1, 'a'); }",
    'template <class... V> int f(V... v) { auto l = [](int v) { return v; }; return (l(v) + ... + 0); } '
    "int g() { return f(1, 'a'); }",
    'template <class... V> int f(V... v) { return [&](int w) { return (w + ... + v); }(2); } int g() { '
    "return f(1, 'a'); }",
    'template <class... V> int f(V... v) { int s = 0; { int v = 3; s += v; } return (s + ... + v); } int '
    "g() { return f(1, 'a'); }",
    'template <class... V> int f(V... v) { int s = 0; for (int v = 0; v < 3; ++v) s += v; return (s + ... '
    "+ v); } int g() { return f(1, 'a'); }",
    'template <class... V> int f(V... v) { return [&v...] { return (0 + ... + v); }(); } int g() { return '
    "f(1, 'a'); }",
    'template <class... V> int f(V... v) { return [v = sizeof...(v)] { return v; }() + sizeof...(v); } int '
    "g() { return f(1, 'a'); }",
    'template <class... V> struct S { template <class... W> int f(V... v, W... w) { return [v = (0 + ... + '
    "v), w = (1 * ... * w)] { return v + w; }(); } }; int g() { return S<int, char>().f(1, 'a', 3, 4); }",
)
INVALID = (
    ('template <class... T> int f(T... a) { return static_cast<int>(a + ...); } int g() { return f(1, 2L); }',
     'cpp.invalid-fold'),
    ('int h(int); template <class... T> int f(T... a) { return h(a + ...); } int g() { return f(1, 2L); }',
     'cpp.invalid-fold'),
    ('template <class... T> int f(T... a) { if (a || ...) return 1; return 0; } int g() { return f(1, 2L); }',
     'cpp.invalid-fold'),
    ('template <class... T> int f(T... a) { return int(... + a); } int g() { return f(1, 2L); }',
     'cpp.invalid-fold'),
    ('template <class... T> bool f(T... a) { return noexcept(a + ...); } int g() { return f(1, 2L); }',
     'cpp.invalid-fold'),
    ('int h(int v) { return v; } template <class... Ts> int f(Ts... a) { return h(a + ...); } int g() { '
     'return f(1, 3); }',
     'cpp.invalid-fold'),
    ("template <class... V> int f(V... v) { return [w = 1] { return v; }(); } int g() { return f(1, 'a'); }",
     'cpp.invalid-pack'),
)
GAPS = (
    ('int h(int v) { return v; } template <class... Ts> int f(Ts... a) { return h(a & ...); } int g() { '
     'return f(1, 3); }',
     'cpp.unsupported.syntax'),
    ("template <class... V> int f(V... v) { return [&v = 3] { return 1; }(); } int g() { return f(1, 'a'); }",
     'cpp.unsupported.lambda'),
    ('template <class... V> int f(V... v) { return [v = 1] { return (0 + ... + v); }(); } int g() { return '
     "f(1, 'a'); }",
     'cpp.unsupported.syntax'),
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
