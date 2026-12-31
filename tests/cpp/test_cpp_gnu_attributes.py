"""GNU attributes that change no C++ semantics, at the places where they can stand.

GCC manual, "Attribute Syntax". The C frontend owns the list of attributes that
can be ignored. GAPS are accepted by the reference compiler and not implemented
here. INVALID must be rejected by both compilers.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('parameters', 1234, '''
#define UNUSED(x) unused_##x __attribute__((unused))
static int first(int a, int UNUSED(b)) { return a; }
int third(int UNUSED(x), char *const *UNUSED(y), int z = 4);
int third(int UNUSED(x), char *const *UNUSED(y), int z) { return z; }
template <class T> static T second(T UNUSED(a), T b) { return b; }
typedef int (*Pair)(int, int);
struct S { int v; S(int UNUSED(q), int w) : v(w) {} int get(int UNUSED(k)) const { return v; } };
int cpp_test_entry() {
    S s(9, 200); Pair pair = first;
    return first(1, 2) * 1000 + s.get(1) + second(3, 30) + third(1, nullptr);
}
'''),
    ('functions', 42, '''
#include <stdarg.h>
#define A(x) __attribute__((x))
static inline int add(int a, const char *format, ...) A(format(printf, 2, 3));
static inline int add(int a, const char *format, ...) {
    va_list values; va_start(values, format); int result = va_arg(values, int); va_end(values);
    return a + result;
}
extern int next(int) A(pure) A(__const__);
int next(int a) { return a + 1; }
extern "C" int plain(void) A(noinline);
extern "C" int plain(void) { return 3; }
int A(noinline) inside() { return 6; }
template <class T> T same(T a) A(noinline);
template <class T> T same(T a) { return a; }
int cpp_test_entry() { return add(1, "%d", 2) + next(29) + plain() + inside() * same(0) + same(6L); }
'''),
    ('variables', 28, '''
#define A(x) __attribute__((x))
int first A(unused) = 4, second A(unused) = 5;
static int third A(used);
A(unused) static int fourth = 6;
int cpp_test_entry() {
    int a A(unused) = 1, b A(unused) = 2;
    A(unused) int c = 3;
    const int d A(unused) = 4;
    for (int i A(unused) = 0; i < 1; ++i) a += i + 3;
    return first + second + third + fourth + a + b + c + d;
}
'''),
    ('members', 42, '''
#define A(x) __attribute__((x))
struct S {
    int v A(unused);
    int m() const A(noinline);
    int n() A(pure) { return v; }
    static int s(int) A(const);
    S(int a) A(noinline);
    ~S() A(noinline);
    int w A(unused);
};
int S::m() const { return v + 1; }
int S::s(int a) { return a; }
S::S(int a) : v(a), w(a) {}
S::~S() {}
struct K {
    int v;
    template <class T> A(noinline) explicit K(T a, int b) : v((int)a + b) {}
    A(noinline) virtual int get() { return v; }
    A(noinline) ~K() { v = 0; }
    A(noinline) static int twice(int a) { return a * 2; }
    A(unused) int pad;
};
struct Number {
    int v;
    inline A(always_inline) explicit Number(int a) : v(a) {}
    explicit A(always_inline) operator int() const { return v; }
};
int cpp_test_entry() {
    S s(3); K k(3.5, 1); Number n(5);
    return s.m() + s.n() + S::s(4) + s.w + k.get() + K::twice(9) + int(n) + 1;
}
'''),
    ('class-templates', 42, '''
#define A(x) __attribute__((x))
template <class T> class Box {
    T t A(unused);
public:
    A(noinline) Box(T x) A(noinline) : t(x) {}
    T get() const A(pure) { return t; }
    A(noinline) static T same(T a) A(const) { return a; }
};
template <class T> struct Open {
    T t;
    template <class U> A(noinline) T get(U u A(unused)) const A(pure) { return t; }
};
int cpp_test_entry() { Box<int> b(3); Open<long> o{34}; return b.get() + Box<int>::same(5) + o.get(1.5); }
'''),
    ('alternate-keywords', 246, '''
static __inline int one(__const int a) { return a + 1; }
static __inline__ int two(__const__ int a) { return a + 2; }
__inline int three(__volatile__ __signed__ char &a) { __volatile int b = 3; return a + b; }
int cpp_test_entry() { __signed char v = 3; return one(1) * 100 + two(2) * 10 + three(v); }
'''),
    ('fallthrough', 42, '''
int cpp_test_entry() {
    int x = 1;
    switch (x) {
    case 1: x = 20; __attribute__((fallthrough));
    case 2: x += 22; break;
    default: x = 0;
    }
    return x;
}
'''),
    ('aligned-object-and-weak-function', 42, r'''
char before; int object __attribute__((aligned(16))); char after;
int weak(int x) __attribute__((weak));
int weak(int x) { return x + 2; }
int cpp_test_entry() { return weak(40) + reinterpret_cast<unsigned long>(&object) % 16; }
'''),
    ('class-heads', 42, r'''
#define API __attribute__((__visibility__("default")))
struct API A { int a = 1; }; class API B; class API B { public: int b = 2; }; template<class T> struct API C { T c;
  }; template<> struct API C<char> { int c = 3; };
struct __attribute__((unused)) __attribute__((deprecated("x, (y)"), visibility("hidden"))) D { struct API In {
  int i = 4; }; enum class API E { X = 5 }; }; enum API F { Y = 6 }; union API U { int u; };
namespace n __attribute__((visibility("default"))) { int v = 7; } inline namespace w API { int z = 14; }
struct API S final : public A { friend class API T; }; class API T { };
int cpp_test_entry() { struct API L { int l = 0; }; struct API A a; U u{0};
  return a.a + B().b + C<char>().c + D::In().i + (int)D::E::X + Y + n::v + z + L().l + u.u + S().a - 1; }
'''),
)
INVALID = (
    ('int f(){__attribute__((unused));return 1;}', 'cpp.invalid-attribute'),
    ('struct S{int a;__attribute__((unused))};', 'cpp.expected-declaration'),
)
GAPS = (
    ('int f(int a __attribute__((aligned(16)))){return a;}', 'cpp.unsupported.attributes'),
    ('struct __attribute__((packed)) S{int a;};', 'cpp.unsupported.syntax'),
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
