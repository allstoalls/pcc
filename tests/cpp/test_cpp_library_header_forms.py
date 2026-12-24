"""Forms that portable C++17 library headers rely on, outside of templates.

Bit builtins, anonymous unions and defaulted copies, constexpr objects of a
block, block statics without a dynamic initializer, and noexcept definitions.
N4659 [class.union.anon], [class.copy], [dcl.constexpr], [stmt.dcl], [except.spec].
GAPS are valid C++17 that is not implemented; INVALID must be rejected by both
compilers.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp, unit_ir
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('ends-of-control', 42, '''
static int kind(int x) { switch (x) { case 1: return 10; case 2: return 20; } __builtin_unreachable(); }
static int positive(int x) { if (x < 0) __builtin_trap(); return x + 1; }
constexpr int chosen(int x) { return x > 0 ? x : (__builtin_unreachable(), 0); }
int cpp_test_entry() { static_assert(chosen(3) == 3, ""); return kind(1) + kind(2) + positive(7) + chosen(4); }
'''),
    ('bit-builtins', 42, '''
typedef unsigned int u32; typedef unsigned long long u64;
int calls; const int *at(const int *p) { ++calls; return p; }
template <class T> static inline int first(T x) { return sizeof(T) == 8 ? __builtin_ctzll(x) : __builtin_ctz(static_cast<u32>(x)); }
constexpr int set(u64 x) { return __builtin_popcountll(x); }
static_assert(set(~0ull) == 64 && __builtin_popcount(0) == 0 && __builtin_popcount(-1) == 32 && __builtin_popcountl(5) == 2, "");
constexpr int top(u32 x) { return 31 - __builtin_clz(x); }
static_assert(top(4096) == 12 && __builtin_bswap32(0x01020304u) == 0x04030201u && __builtin_ctzll(1ull << 40) == 40, "");
static_assert(__builtin_bswap16(0x0102) == 0x0201 && __builtin_bswap64(1) == 0x0100000000000000ull && __builtin_clzll(1) == 63, "");
int cpp_test_entry() {
    int data[2] = {1, 2}; u32 a = 0x80000001u; u64 b = 0xF000ull; signed char c = -1; unsigned short s = 0x80FF;
    __builtin_prefetch(at(data)); __builtin_prefetch(at(data + 1), 0, 3); __builtin_prefetch(data, 1);
    if (calls != 2) return 1;
    if (__builtin_clz(a) != 0 || __builtin_ctz(a) != 0 || __builtin_clzll(b) != 48 || __builtin_ctzll(b) != 12) return 2;
    if (__builtin_bswap32(a) != 0x01000080u || __builtin_bswap64(b) != 0x00F0000000000000ull) return 3;
    if (__builtin_popcount(a) != 2 || __builtin_popcountll(b) != 4 || __builtin_popcount(c) != 32 || set(b) != 4) return 5;
    if (__builtin_clzl(1) != 63 || __builtin_ctzl(b) != 12) return 6;
    if (__builtin_bswap16(s) != 0xFF80 || __builtin_clz(c) != 0 || first(b) != 12 || first(a) != 0 || top(a) != 31) return 4;
    return 42;
}
'''),
    ('anonymous-unions-and-defaulted-copies', 42, '''
typedef unsigned short u16;
struct alignas(2) half {
    union { u16 bits; };
    half() noexcept = default;
    constexpr half(const half &) noexcept = default;
    constexpr half(half &&) noexcept = default;
    half &operator=(const half &) noexcept = default;
    half &operator=(half &&) noexcept = default;
    static half make(u16 v) { half h; h.bits = v; return h; }
};
struct Mix {
    int tag;
    union { float f; unsigned int u; unsigned char bytes[4]; union { short low; }; };
    char tail;
    int byte(int i) const { return bytes[i] + 0 * this->tag; }
    Mix(int t, unsigned int v) : tag(t), u(v), tail(3) {}
    Mix(float v) : tag(9), f(v) { tail = 4; }
};
struct Agg { union { unsigned int whole; unsigned char part[4]; }; int next; };
static_assert(sizeof(half) == 2 && sizeof(Mix) == 12 && sizeof(Agg) == 8, "");
u16 twice(half h) { h.bits = h.bits * 2; return h.bits; }
int cpp_test_entry() {
    half a = half::make(21), b = a, c(b); half d; d = c;
    if (twice(a) != 42 || a.bits != 21 || d.bits != 21) return 1;
    Mix m(7, 0x01020304u), n(1.0f);
    if (m.tag != 7 || m.byte(0) != 4 || m.bytes[3] != 1 || m.low != 0x0304 || m.tail != 3) return 2;
    if (n.u != 0x3f800000u || n.tail != 4 || n.tag != 9) return 3;
    Agg g = {{0x0a0b0c0du}, 5}, z = {}, e = {0x11u, 6};
    if (g.part[1] != 0x0c || g.next != 5 || z.whole || z.next || e.part[0] != 0x11 || e.next != 6) return 4;
    Agg *q = &g; q->part[0] = 1; const Agg &r = g;
    return r.whole == 0x0a0b0c01u && (&r)->part[0] == 1 ? 42 : 5;
}
'''),
    ('block-constants-and-statics', 146, '''
struct Slot { Slot() = default; int value; private: Slot(const Slot &); };
Slot &slot() { static Slot only; return only; }
int leaf(int x) { return x + 1; }
constexpr int scale(int n) { constexpr int k = 2; return n * k; }
static_assert(scale(3) == 6, "");
double running(double x) { static double total; total += x; return total; }
int cpp_test_entry() {
    constexpr int a = 1, b = a + 1;
    constexpr const char *s = "xy";
    const constexpr double d = 0.5;
    constexpr auto wide = 7ul;
    static constexpr long table = 9L << 3;
    static const constexpr int one = 1;
    static int (*callee)(int) = leaf;
    static const double *none;
    const char *t = s; t = "q";
    int bound[b];
    static_assert(d < 1 && table == 72, "");
    slot().value += 40; slot().value += callee(1);
    running(1.5);
    return slot().value + (int)running(2.5) + (int)(sizeof bound / sizeof(int)) + (none == nullptr) + one
        + (s[0] == 'x') + (t[0] == 'q') + (int)wide + (int)table + scale(10) - 5;
}
'''),
    ('noexcept-definitions', 1133, '''
int odd(int n); int calls;
int even(int n) { return n == 0 ? 1 : odd(n - 1); }
int guarded(int x) noexcept { ++calls; return even(4) + x; }
int odd(int n) { return n == 0 ? 0 : even(n - 1); }
static inline constexpr bool same(int a, int b) noexcept { return a == b; }
struct Pair { int a, b; };
static inline bool operator<(Pair x, Pair y) noexcept { return same(x.a, y.a) ? x.b < y.b : x.a < y.a; }
static unsigned swapped(unsigned v) noexcept { return __builtin_bswap32(v); }
int unknown() noexcept;
int unknown() noexcept { return guarded(6); }
int free_to_throw() noexcept(false) { return unknown(); }
template <int (*F)(int)> int apply(int x) { return F(x); }
template <class T> T shifted(T x) noexcept { return even(4) + x; }
int cpp_test_entry() {
    return (Pair{1, 2} < Pair{1, 3}) * 1000 + (swapped(1) == 0x01000000u) * 100 + free_to_throw()
        + apply<guarded>(10) + calls * 4 + (Pair{2, 0} < Pair{1, 3}) + int(shifted(6.5));
}
'''),
)
INVALID = (
    ('int f(){__builtin_trap(1);return 0;}', 'cpp.no-matching-function'),
    ('constexpr int f(int x){return x>0?x:(__builtin_unreachable(),0);}static_assert(f(-3)==0,"");',
     'cpp.nonconstant-static-assert'),
    ('int f(){constexpr int a;return a;}', 'cpp.invalid-constexpr-object'),
    ('int f(){constexpr int a=3;a=4;return a;}', 'cpp.const-assignment'),
    ('int f(){goto l;{constexpr int j=1;l:return j;}}', 'cpp.jump-bypasses-initialization'),
    ('int f(){constexpr constexpr int a=1;return a;}', 'cpp.duplicate-specifier'),
    ('struct T{T(int){}};int f(){static T t;return 3;}', 'cpp.unsupported.static-initialization-analysis'),
    ('struct S{union{int a;static int b;};};', 'cpp.unsupported.classes'),
    ('struct S{int a;union{int a;float b;};};', 'cpp.redeclaration'),
    ('struct S{S(S&&)=default;S();int v;};int f(){S a;S b=a;return b.v;}', 'cpp.use-of-deleted-function'),
    ('int f() noexcept;int f(){return 1;}', 'cpp.conflicting-exception-specification'),
)
GAPS = (
    ('int f(){constexpr int a[2]={1,2};return a[0];}', 'cpp.unsupported.constexpr-objects'),
    ('int f(){constexpr int a(1);return a;}', 'cpp.unsupported.constexpr-objects'),
    ('struct T{int a;T():a(3){}};int f(){static T t;return t.a;}', 'cpp.unsupported.static-initialization-analysis'),
    ('int g;int f(){static int&r=g;return r;}', 'cpp.unsupported.references'),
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
    assert run_reference_cpp((('unit.cpp', source),), tmp_path) == expected


@pytest.mark.parametrize('source,code', INVALID + GAPS)
def test_rejected_programs_name_their_diagnostic(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1], 'unit.cpp')
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source, _ in GAPS] + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, message


@pytest.mark.parametrize('source,terminates', (
    ('extern "C" void ext();void f()noexcept{ext();}', True),
    ('extern "C" void ext();void g(){ext();}void f()noexcept{g();}', True),
    ('void(*p)(int);void f()noexcept{p(1);}', True),
    ('int f(int);int g()noexcept{int(*f)(int)=0;return f(1);}int f(int x){return x;}', True),
    ('struct S{int f()noexcept{return 1;}};int g(){S s;return s.f();}', False),
    ('int f(int);template<class T>void g(T)noexcept{f(1);}void h(){g(1);}', True),
    ('template<class T>int g(T x)noexcept{return x;}int h(){return g(1);}', False),
))
def test_noexcept_definition_terminates_when_a_callee_throws(source, terminates):
    assert ('@llvm.pcc.unwind.site(i32 -1)' in unit_ir(source)) == terminates
