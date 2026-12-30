"""Inline variables and constexpr objects at namespace scope, executed and compared with a reference compiler.

N4659 [dcl.inline]/6, [basic.def.odr]/6, [dcl.constexpr]/9, [dcl.spec.auto]. PROGRAMS with
two units prove that the linker keeps one object. GAPS are valid C++17 that is not
implemented; INVALID must be rejected by both compilers.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = {
    'shared-objects': (r'''
int start();
struct Registry {
    Registry() : size(0) { ++made(); }
    int size;
    static int &made() { static int n; return n; }
    static inline Registry *last = nullptr;
    static inline int added = start();
};
inline Registry registry;
inline int counter = 5;
inline int *link = &counter;
int runs = 0;
int start() { return ++runs * 100; }
void add(int n);
Registry *registry_there(); int *counter_there();
int before = registry.size;
int cpp_test_entry() {
    add(2); add(3); counter += 10;
    int same = (registry_there() == &registry) + 2 * (counter_there() == &counter) + 4 * (Registry::last == &registry) + 8 * (*link == counter);
    return same * 100000 + Registry::made() * 10000 + runs * 1000 + Registry::added + registry.size + counter;
}
''', r'''
int start();
struct Registry {
    Registry() : size(0) { ++made(); }
    int size;
    static int &made() { static int n; return n; }
    static inline Registry *last = nullptr;
    static inline int added = start();
};
inline Registry registry;
inline int counter = 5;
inline int *link = &counter;
void add(int n) { registry.size += n; counter += n; Registry::added += n; Registry::last = &registry; }
Registry *registry_there() { return &registry; }
int *counter_there() { return &counter; }
'''),
    'units': (r'''
extern "C" int printf(const char *, ...);
struct Point { int x, y; constexpr Point(int a, int b) : x(a), y(b) {} int sum() const { return x + y; } };
struct Pair { int a; double b; };
struct Order { static const Order less; static const Order greater; signed char value; constexpr explicit Order(signed char v) : value(v) {} };
inline constexpr Order Order::less{-1};
inline constexpr Order Order::greater{1};
inline constexpr int count = 3;
inline const long wide = 4;
inline constexpr Point corner{6, 7};
inline constexpr Pair both = {4, 5.5};
inline constexpr int squares[4] = {0, 1, 4, 9};
namespace n { inline constexpr Point corner{1, 2}; }
template <class T> inline constexpr Point origin{sizeof(T), 1};

const Point *corner_here(); const int *squares_here(); const Order *less_here(); const int *count_here();
template <class T> const Point *origin_here();
const long *wide_here();
int cpp_test_entry() {
    int same = (corner_here() == &corner) + 2 * (squares_here() == squares) + 4 * (less_here() == &Order::less)
             + 8 * (count_here() == &count) + 16 * (wide_here() == &wide);
    return same * 1000 + corner.sum() * 10 + squares[3] + Order::less.value + n::corner.sum() + origin<char>.sum();
}
''', r'''
struct Point { int x, y; constexpr Point(int a, int b) : x(a), y(b) {} int sum() const { return x + y; } };
struct Pair { int a; double b; };
struct Order { static const Order less; static const Order greater; signed char value; constexpr explicit Order(signed char v) : value(v) {} };
inline constexpr Order Order::less{-1};
inline constexpr Order Order::greater{1};
inline constexpr int count = 3;
inline const long wide = 4;
inline constexpr Point corner{6, 7};
inline constexpr Pair both = {4, 5.5};
inline constexpr int squares[4] = {0, 1, 4, 9};
namespace n { inline constexpr Point corner{1, 2}; }
template <class T> inline constexpr Point origin{sizeof(T), 1};

const Point *corner_here() { return &corner; } const int *squares_here() { return squares; }
const Order *less_here() { return &Order::less; } const int *count_here() { return &count; }
const long *wide_here() { return &wide; }
'''),
    'forms': r'''
struct Pair { int a; double b; };
struct Point { int x, y; constexpr Point(int a, int b) : x(a), y(b) {} int sum() const { return x + y; } };
constexpr Point point(8, 9);
constexpr Pair pairs[2] = {{1, 2.5}, {3, 4.5}};
constexpr Pair pair{5, 6.5};
constexpr const char *name = "nm";
constexpr int first = 11;
constexpr const int *address = &first;
enum class E : short { a = 5 };
inline constexpr E letter = E::a;
const auto c1 = 3; auto c2 = 5; static auto c3 = 6; constexpr auto c4 = 7; static inline int c5 = 8;
constexpr auto text = "abc";
int cpp_test_entry() {
    c2++; c3++; c5++;
    const E *e = &letter;
    return point.sum() * 100000 + pairs[1].a * 10000 + int(pairs[0].b * 2) * 1000 + pair.a * 100 + int(*e) * 10
         + name[1] + *address + c1 + c2 + c3 + c4 + c5 + (text[1] == 'b');
}
''',
    'linkage': (r'''
extern "C++" {
struct Point { int x, y; constexpr Point(int a, int b) : x(a), y(b) {} };
namespace n { inline constexpr Point corner{1, 2}; constexpr Point local{3, 4}; inline int grows = 5; }
constexpr int sizes[2] = {6, 7};
}
extern "C" { inline int plain_c = 8; namespace n { inline constexpr Point in_c{9, 1}; } }
extern "C" inline int single_c = 2;
extern "C++" inline int single_cpp = 4;
extern inline int spelled = 3;
const Point *corner_there(); const Point *in_c_there(); int *grows_there(); int *plain_there(); int *single_there(); int *spelled_there();
int cpp_test_entry() {
    *plain_there() += 1; *single_there() += 1; *grows_there() += 1; *spelled_there() += 1;
    int same = (corner_there() == &n::corner) + 2 * (in_c_there() == &n::in_c) + 4 * (grows_there() == &n::grows)
             + 8 * (plain_there() == &plain_c) + 16 * (single_there() == &single_c) + 32 * (spelled_there() == &spelled);
    return same * 10000 + (n::corner.y + n::local.y + sizes[1] + single_cpp) * 100
         + n::grows + plain_c + single_c + spelled + n::in_c.x;
}
''', r'''
struct Point { int x, y; constexpr Point(int a, int b) : x(a), y(b) {} };
namespace n { inline constexpr Point corner{1, 2}; inline int grows = 5; }
extern "C" int plain_c, single_c;
namespace n { extern "C" inline constexpr Point in_c{9, 1}; }
inline int spelled = 3;
const Point *corner_there() { return &n::corner; } const Point *in_c_there() { return &n::in_c; }
int *grows_there() { return &n::grows; } int *plain_there() { return &plain_c; }
int *single_there() { return &single_c; } int *spelled_there() { return &spelled; }
'''),
    'empty-classes': r'''
struct Tag { explicit Tag() = default; };
struct Plain {};
template <class T> struct Typed { explicit Typed() = default; };
inline constexpr Tag tag{};
inline constexpr Plain plain{};
template <class T> inline constexpr Typed<T> typed{};
struct Sink { template <class T> const Sink &operator=(const T &) const { return *this; } };
inline constexpr Sink sink{};
int take(Tag, int v) { return v; }
int take(Plain, int v) { return v * 2; }
template <class T> int size(Typed<T>) { return sizeof(T); }
int cpp_test_entry() {
    Tag local;
    sink = 3;
    return take(tag, 1) + take(plain, 10) + take(local, 100) + size(typed<char>) * 1000 + size(Typed<int>()) * 10000;
}
''',
}
EXPECTED = {'units': 31143, 'forms': 1735703, 'empty-classes': 41121, 'shared-objects': 1511130, 'linkage': 631731}
ADMITTED = (
    'struct P { int a, b; }; constexpr P p = {1, 2}; static_assert(p.a == 1);',
    'inline constexpr int k = 3; const int *p = &k;',
    'constexpr inline long a = 1, b = 2; long f() { return a + b; }',
    'namespace { inline constexpr int k = 3; } int f() { return k; }',
    'static inline constexpr int k = 3; int f() { return k; }',
    'struct S { int v; constexpr S(int n) : v(n) {} }; constexpr S s(42); const S *f() { return &s; }',
    'inline constexpr long double x = 1.5L; double f() { return x; }',
    'struct N { const char *s; int v; }; inline constexpr N x = {"q", 3}; const N *f() { return &x; }',
)
INVALID = (
    ('constexpr int k;', 'cpp.invalid-constexpr-object'),
    ('int g(); constexpr int k = g();', 'cpp.unsupported.dynamic-initialization'),
    ('constexpr int k = 1; void f() { k = 2; }', 'cpp.const-assignment'),
    ('struct S { explicit S() = default; }; void f(S); void g() { f({}); }', 'cpp.explicit-copy-list'),
)
GAPS = (
    ('inline thread_local int k = 3; int f() { return k; }', 'cpp.unsupported.thread-local-objects'),
    ('struct S { static inline thread_local int k = 3; }; int f() { return S::k; }', 'cpp.unsupported.static-data-members'),
    ('extern const int k; inline const int k = 3; int f() { return k; }', 'cpp.unsupported.inline-variables'),
    ('extern "C" constexpr int k[2] = {1, 2}; int f() { return k[1]; }', 'cpp.unsupported.inline-variables'),
    # These declare the variable; the definition comes later.
    ('extern inline int k; inline int k = 3; int f() { return k; }', 'cpp.unsupported.inline-variables'),
    ('extern "C" inline int k; inline int k = 3; int f() { return k; }', 'cpp.unsupported.inline-variables'),
)


def units(name, target):
    source = PROGRAMS[name]
    sources = (source,) if isinstance(source, str) else source
    return [(name + str(index) + '.cpp', preprocess_cpp(text, target_triple=target, source_name=name + '.cpp'))
            for index, text in enumerate(sources)]


@pytest.mark.parametrize('name', PROGRAMS)
def test_programs_compile_to_stable_linux_artifacts(owned_only, name):
    sources = units(name, 'x86_64-unknown-linux-gnu')
    assert compile_host_cpp(sources).objects == compile_host_cpp(sources).objects


@pytest.mark.parametrize('name', PROGRAMS)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_programs_run_natively_with_owned_compile_assemble_and_link(name, tmp_path, monkeypatch):
    assert run_owned_cpp(units(name, TARGET), tmp_path, monkeypatch) == EXPECTED[name]


@pytest.mark.parametrize('name', PROGRAMS)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_returns_the_same_value(name, tmp_path):
    source = PROGRAMS[name]
    sources = (source,) if isinstance(source, str) else source
    assert run_reference_cpp([(name + str(index) + '.cpp', text) for index, text in enumerate(sources)],
                             tmp_path) == EXPECTED[name]


def parse(source):
    return CppParser(target_triple=TARGET).parse(preprocess_cpp(source, target_triple=TARGET, source_name='unit.cpp'))


@pytest.mark.parametrize('source', ADMITTED)
def test_valid_programs_are_admitted(source):
    parse(source)


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as error:
        parse(source)
    assert error.value.code == code


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as error:
        parse(source)
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source in ADMITTED]
                         + [(source, False) for source, _ in INVALID] + [(source, True) for source, _ in GAPS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, message = reference_rejects([('unit.cpp', source)], tmp_path)
    assert rejected is not valid, message
