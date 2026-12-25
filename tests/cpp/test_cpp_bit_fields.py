"""Bit-fields of integral and enumeration types.

N4659 [class.bit], [conv.prom]/5, [expr.ass], [dcl.init.ref]/5 and the layout of
the Itanium C++ ABI 2.4. The layouts are those of clang for each target.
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
    ('variadic-arguments', 1268520731, r'''
''' + RECORDER + r'''
struct Flags { unsigned kind : 3; bool on : 1; int level : 12; };
int cpp_test_entry() {
    Flags f = {5, true, -900};
    f.kind++; f.level *= 2; f.on = f.kind == 6;
    printf("%d %d %d %zu\n", f.kind, f.on, f.level, sizeof(Flags));
  return recorded();
}
'''),
    ('layout', 875216, r'''
struct A { unsigned a : 3, b : 7; int c : 5; char d; unsigned long e : 40; bool f : 1; short g : 9; }; struct B { char x; int y : 20; int z : 13; }; struct C { int a : 5; int : 0; int b : 5; int : 3; char c; }; enum class K : unsigned char { p = 5, q = 6 }; enum P { r = 3 }; struct D { K k : 3; P p : 2; signed char s : 4; unsigned long long w : 64; }; struct E : B { unsigned t : 4; }; struct F { virtual ~F() {} unsigned v : 6; }; union U { unsigned u : 5; int i; };
int cpp_test_entry() { A a = {5, 100, -7, 'x', 0xABCDEF1234ul, true, -200}; unsigned char *p = reinterpret_cast<unsigned char *>(&a); int sum = 0; for (unsigned i = 0; i < 4; i++) sum = sum * 3 + p[i]; B b{1, -5, 7}; C c = {-3, 4, 'c'}; D d = {K::q, r, -3, ~0ull}; E e; e.t = 9; e.x = 2; F f; f.v = 33; U u; u.i = 0; u.u = 37; return sum + int(sizeof(A) + sizeof(B) * 100 + sizeof(C) * 1000 + sizeof(D) * 10000 + sizeof(E) * 7 + sizeof(F) * 11 + sizeof(U) * 13) + a.a + a.b + a.c + a.d + int(a.e >> 20) + a.f + a.g + b.y * b.z + c.a * c.b + int(d.k) + d.p + d.s + int(d.w >> 60) + e.t + f.v + u.i; }
'''),
    ('promotion', 12514222, r'''
struct S { unsigned a : 3; unsigned b : 32; int c : 32; unsigned long d : 20; unsigned long e : 40; unsigned char f : 8; long long g : 33; }; int which(int) { return 1; } int which(unsigned) { return 2; } int which(long) { return 3; } int which(unsigned long) { return 4; } int which(long long) { return 5; }
int cpp_test_entry() { S s = {2, 3, -4, 5, 6, 7, -8}; int r = which(s.a - 3) + which(s.b - 4) * 10 + which(+s.d) * 100 + which(s.e + 1) * 1000 + which(~s.f) * 10000 + which(-s.g) * 100000 + which(s.a) * 1000000; r += (s.a - 3 < 0) + (s.b - 4 < 0) * 2 + (s.d - 6 < 0) * 4 + (s.a < -1) * 8 + (s.a << 31 < 0) * 16 + (-s.a / 2 == -1) * 32; r += which(true ? s.a : 1) * 10000000; switch (s.a) { case 2: r += 64; } return r; }
'''),
    ('updates', 605755545, r'''
struct S { unsigned a : 3; int b : 4; bool c : 1; unsigned long d : 33; }; int calls; S held = {6, 7, true, 1}; S *at() { calls++; return &held; }
int cpp_test_entry() { int r = 0; r = r * 10 + at()->a++; r = r * 10 + ++at()->a; r = r * 10 + (at()->a += 13); r = r * 10 + (held.a -= 6); r = r * 10 + (held.a *= 3); at()->b += 1; r = r * 10 + (held.b == -8); held.b >>= 1; held.b--; r = r * 10 - held.b; held.a |= 2; held.a ^= 1; held.a &= ~4u; r = r * 10 + held.a; held.a = 6; held.a /= -1; r = r * 10 + held.a; held.a = 5; held.a += 1.6; held.d <<= 32; held.d += 5; held.c |= false; held.c &= true; held.c ^= true; return r + calls * 1000 + int(held.d >> 30) + held.c + held.a * 3 + (held.a = 9); }
'''),
    ('references', -65791, r'''
struct S { bool x : 1; unsigned n : 5; int m : 6; }; template <class T> int byref(const T &v) { return int(v) + int(sizeof(T)); } int plain(const unsigned &v) { return int(v); } int other(const long &v) { return int(v); } int right(long &&v) { return int(v); } template <class T> int forward(T &&v) { return int(v) * int(sizeof(v)); } struct Box { int k; Box(const int &v) : k(v) {} }; int boxed(const Box &b) { return b.k; }
int cpp_test_entry() { S s = {true, 21, -9}; const S &c = s; const unsigned &kept = s.n; s.n = 4; const int &conv = s.n; s.n = 20; auto copy = s.n; int r = byref(s.n) + byref(s.x) * 10 + plain(s.n) * 100 + other(s.m) * 1000 + right(s.n) * 7 + forward(c.n) * 3 + forward(c.x) + boxed(s.m); return r * 10 + int(kept) + conv + int(copy) + int(sizeof(copy)); }
'''),
    ('constant-evaluation', 2094, r'''
struct S { unsigned a : 3; int b : 3; char c; bool d : 1; unsigned e : 20; constexpr S(int x) : a(x), b(x), c('q'), d(true), e(x) {} constexpr int sum() const { return a * 100 + b * 10 + d + int(e) + c; } }; constexpr int work(int x) { S s(x); s.a += 3; ++s.b; s.e -= 1; s.a++; s.c = 1; return s.sum(); } constexpr S made(13); static_assert(made.a == 5 && made.b == -3 && made.e == 13, ""); static_assert(work(6) == 200 - 10 + 1 + 5 + 1, ""); struct Agg { unsigned a : 2, b : 6; int : 4; int c; }; constexpr Agg agg = {7 & 3, 50, 9}; static_assert(agg.b + agg.c == 59, ""); S fixed = made; const Agg table[2] = {{1, 2, 3}, {3, 60, 5}};
int cpp_test_entry() { int v = 6; return made.sum() + work(v) * 3 + fixed.sum() + agg.a + table[1].b * 5 + table[1].c + table[0].a; }
'''),
    ('union-of-flags', 14108, r'''
#define EACH(_) _(0, Byte) _(1, Char) _(2, Short) _(3, Int)
#define FIELD(_1, n) unsigned int has_##n : 1;
struct Cap { union { struct { EACH(FIELD) } types; unsigned long long bits; } data; Cap() { data.bits = ((1ULL << 4) - 1); } template <typename F> void each(F &&visit) const { if (data.types.has_Byte) { visit(1); } if (data.types.has_Short) { visit(4); } } };
int cpp_test_entry() { Cap c; int r = 0; c.each([&](int k) { r = r * 10 + k; }); c.data.types.has_Byte = 0; c.data.types.has_Short = false; return r * 1000 + int(c.data.bits) * 10 + int(sizeof(Cap)); }
'''),
    ('classes-and-templates', 18921, r'''
struct S { unsigned a : 3; int b : 5; }; struct D : S { int c : 7; unsigned sum() const { return a + unsigned(b) + unsigned(c); } void bump() { a++; this->b -= 2; c = b; S::a = S::a + 1; } }; struct Priv { Priv() : n(3) {} int get() const { return n; } void set(int v) { n = v; } private: int n : 6; int : 0; static const int count = 4; int m : count + 1; public: int all() { m = n / 2; return m; } }; template <class T, int N> struct Bits { T v : N; T w : sizeof(T) * 8 - N; Bits(T a) : v(a), w(a) {} }; int by_value(D d) { d.a = 0; return int(d.sum()); } D make() { D d; d.a = 1; d.b = 2; d.c = 3; return d; }
int cpp_test_entry() { D d; d.a = 6; d.b = -3; d.c = 40; d.bump(); int r = d.a * 100 + int(d.sum()); D e = d; e = make(); r += by_value(e) * 3 + make().b; Priv p; p.set(27); r = r * 10 + p.get() + p.all(); Bits<unsigned short, 5> b(777); Bits<long, 33> l(-5); r = r * 10 + b.v + b.w + int(l.v) + int(sizeof l); d.a = d.b = 7; bool eq = d.a == d.b && !(d.a != d.b) && d.a; int *q = new int(d.a); r = r * 10 + *q + eq; int arr[8] = {1, 2, 3, 4, 5, 6, 7, 8}; r += arr[d.a] + (d.a ? 1 : 0) + (int)d.a + static_cast<int>(d.b); return r; }
'''),
    ('library-calls', 2206, r'''
#include <optional>
#include <utility>
#include <algorithm>
struct S { bool a : 1; bool has : 1; unsigned n : 9; std::optional<bool> get() const noexcept { return has ? std::make_optional(a) : std::nullopt; } };
int cpp_test_entry() { S s{true, true, 300}; std::optional<bool> o = s.get(); s.has = false; auto p = std::make_pair(int(s.n), 2); int hi = std::max<int>(s.n, 5); auto fn = [s] { return s.n + 1; }; auto fr = [&s](unsigned d) { s.n += d; return s.n; }; int r = o.value() * 1000 + s.get().has_value() + p.first + hi + fn() + int(fr(5)); return r; }
'''),
    ('arrays', 533426, r'''
struct S { unsigned a : 4, b : 12, c : 16; }; static S table[3] = {{1, 2, 3}, {4, 5}, {15, 4095, 65535}}; struct Outer { char c; S s[2]; union { S one; unsigned raw; }; };
int cpp_test_entry() { unsigned total = 0; for (const S &s : table) total = total * 7 + s.a + s.b * 2 + s.c * 3; Outer o = {}; o.s[1].b = 99; o.one.c = 5; o.raw |= 3; S *p = &table[1]; p->c = p->a + p->b; (*p).b = p->c; p++->a = 7; total += o.s[1].b + o.one.a + o.raw + table[1].a + table[1].b + p->a + sizeof(Outer); return int(total % 1000003); }
'''),
    ('initialized', 3970, r'''
enum class Mode : unsigned char { off, on, both }; struct S { int a : 1 + 3 = -5; unsigned b : true ? 8 : 0; bool c : 1 {true}; Mode m : 2 = Mode::both; unsigned d : sizeof(int) = 9; S() : b(200) {} S(int v) : a(v), d(v) { b = d; } bool two() const { return m == Mode::both; } }; struct Agg { int x : 6 = 11; int y : 6; };
int cpp_test_entry() { S s, t(3); Agg g{1, 2}, h{}; Mode m = t.m; return s.a + int(s.b) * 10 + s.c + int(s.d) * 100 + t.a * 7 + int(t.b) * 5 + t.two() * 1000 + int(m) + g.x + g.y + h.x * 3 + h.y; }
'''),
)
INVALID = (
    'struct S{int a:0;};',
    'struct S{int a:-1;};',
    'struct S{float a:3;};',
    'struct S{int*a:3;};',
    'int n;struct S{int a:n;};',
    'struct S{int a:3;};int*f(S&s){return &s.a;}',
    'struct S{int a:3;};int&f(S&s){return s.a;}',
    'struct S{int a:3;};void f(S&s){int&&r=s.a;}',
    'struct S{int a:3;};auto p=&S::a;',
    'struct S{int a:3;};int f(S s){return sizeof(s.a);}',
    'struct S{const int a:3;};void f(S&s){s.a+=1;}',
    'struct S{int a:3;};void f(const S&s){++s.a;}',
    'struct S{alignas(8) int a:3;};',
    'template<class T>int f(T&&v){return v;}struct S{int a:3;};int g(S s){return f(s.a);}',
)
GAPS = (
    ('struct S{int a:33;};', 'cpp.unsupported.classes'),
    ('struct S{bool a:2;};', 'cpp.unsupported.classes'),
    ('union S{int:3;int b;};', 'cpp.unsupported.classes'),
    ('struct S{int a:3;};int f(S&s){return ++ ++s.a;}', 'cpp.unsupported.syntax'),
    ('struct S{int a:3,b:3;};int f(S&s,bool c){return (c?s.a:s.b)+1;}', 'cpp.unsupported.classes'),
)

# 100 * sizeof(T) + alignof(T) for arm64 macOS, x86-64 Linux and arm64 Linux.
LAYOUT_TARGETS = ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu', 'aarch64-unknown-linux-gnu')
LAYOUTS = (
    ('struct T{char a;int:3;};', (201, 201, 404)),
    ('struct T{char a;int:0;char b;};', (501, 501, 804)),
    ('struct T{int a:20;int:0;int b:3;};', (804, 804, 804)),
    ('struct T{long:40;char c;};', (601, 601, 808)),
    ('struct T{unsigned a:1;char b;};', (404, 404, 404)),
    ('struct T{char a;long b:40;int c;};', (1608, 1608, 1608)),
    ('struct T{short a:9,b:9;char c;};', (602, 602, 602)),
    ('struct B{int a;char b;B(){}};struct T:B{unsigned c:3;};', (804, 804, 804)),
    ('struct B{int a;unsigned b:3;B(){}};struct T:B{char c;unsigned d:4;};', (804, 804, 804)),
    ('struct T{bool a:1;char:4;bool b:1;};', (101, 101, 101)),
    ('union T{unsigned a:3;char c;};', (404, 404, 404)),
    ('struct T{int:5;int a;};', (804, 804, 804)),
    ('struct T{char a;alignas(8) char b;int c:5;};', (1608, 1608, 1608)),
    ('struct E{};struct T:E{unsigned a:3;};', (404, 404, 404)),
    ('struct T{unsigned long long a:64;int b:1;};', (1608, 1608, 1608)),
    ('struct T{char a;unsigned b:24;char c;};', (804, 804, 804)),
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


@pytest.mark.parametrize('source,values', LAYOUTS)
def test_the_layout_follows_the_abi_of_each_target(source, values):
    for target, value in zip(LAYOUT_TARGETS, values):
        CppParser(target_triple=target).parse(
            source + 'static_assert(sizeof(T) * 100 + alignof(T) == ' + str(value) + ', "");')


def test_windows_keeps_other_bit_fields_diagnosed():
    parse = CppParser(target_triple='x86_64-pc-windows-msvc').parse
    parse('struct S { bool a : 1, b : 1; };')
    with pytest.raises(CppDiagnostic) as error:
        parse('struct S { unsigned a : 1; };')
    assert error.value.code == 'cpp.unsupported.classes'
