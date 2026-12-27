"""Static tables, unnamed members, math builtins and explicit instantiation definitions.

N4659 [basic.start.static], [class.union.anon], [temp.explicit], [temp.variadic].
NumPy's private headers hold magic-number tables and IEEE field unions at
namespace scope, declare a variadic type list and instantiate sort templates
explicitly. A class template with a parameter pack is declared only; every use
of one stays diagnosed. GAPS are valid C++17; INVALID must be rejected by both
compilers.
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
    ('namespace-tables', 752849, '''
typedef unsigned char u8; typedef unsigned short u16; typedef unsigned int u32; typedef unsigned long long u64;
static const u8 MAGIC8[] = {0x55u, 0x33u, 0x0Fu, 0x01u};
static const u16 MAGIC16[] = {0x5555u, 0x3333u, 0x0F0Fu, 0x0101u};
static const u64 MAGIC64[] = {0x5555555555555555ull, 0x3333333333333333ull, 0x0F0F0F0F0F0F0F0Full, 0x0101010101010101ull};
extern int shared[]; int *first() { return shared; }
int shared[] = {4, 5, 6}; int zeros[7]; static int partial[5] = {1, 2}; const int hidden[3] = {7, 8, 9};
int grid[2][3] = {{1, 2, 3}, {4}}; enum Color { red, green = 4 }; Color colors[] = {green, red, green};
static int value = 40; int *pointers[] = {&value, nullptr, &value}; const char *names[] = {"ab", "cde"};
static int twice(int x) { return x * 2; } static int plus(int x) { return x + 1; }
int (*table[])(int) = {twice, plus, &twice};
namespace ns { static const short inner[] = {-1, -2, 30000}; int get(int i) { return inner[i]; } }
extern "C" { static const int in_c[] = {11, 12}; int c_array[2] = {13, 14}; }
static inline int popcount(u64 a) { a = a - ((a >> 1) & (u64)MAGIC64[0]); a = (a & (u64)MAGIC64[1]) + ((a >> 2) & (u64)MAGIC64[1]); a = (a + (a >> 4)) & (u64)MAGIC64[2]; return (u8)((a * (u64)MAGIC64[3]) >> 56); }
int cpp_test_entry() {
    int total = 0;
    for (int i = 0; i < 4; ++i) total = total * 3 + MAGIC8[i] + MAGIC16[i];
    for (int i = 0; i < 7; ++i) zeros[i] += i;
    total += first()[2] + zeros[6] + partial[1] + partial[4] + hidden[2] + grid[0][2] * 10 + grid[1][0] + grid[1][2];
    total += colors[0] + colors[1] + *pointers[0] + (pointers[1] == nullptr) + names[1][2] + table[0](50) + table[1](1) + (*table[2])(3);
    total += ns::get(2) + ns::inner[0] + in_c[1] + c_array[0] + popcount(0xF0F0123456789ABCull) + (int)sizeof(shared) + (int)sizeof(MAGIC64) + (int)sizeof(names) + (int)sizeof(table);
    return total;
}
'''),
    ('unnamed-member-classes', 50903, '''
typedef unsigned int u32;
typedef union { double value; struct { u32 lsw; u32 msw; } parts; } shape;
struct Outer { int tag; struct { int a; short b[2]; } one, *link; union { float f; u32 bits; } pun; const struct { char c; } fixed; struct { struct { int deep; } in; } nest; enum { X = 3 }; struct { char tail; } last; };
static int top(const shape &s) { return (int)(s.parts.msw >> 16) + (int)s.parts.lsw; }
int cpp_test_entry() {
    shape s; s.value = -2.5; shape t = s; t.parts.msw = t.parts.msw & 0x7fffffffu;
    Outer o = {1, {2, {3, 4}}, nullptr, {1.0f}, {'x'}, {{9}}, {'y'}};
    o.link = &o.one; o.link->b[1] = 40; Outer copy = o; copy.one.a += 100; copy.nest.in.deep *= 5;
    return top(s) + (int)(t.value * 100) + o.one.b[1] + copy.one.a + copy.link->a + (int)(o.pun.bits >> 20) + o.fixed.c + copy.nest.in.deep + o.last.tail + (int)sizeof(Outer) + (int)sizeof(shape) + Outer::X;
}
'''),
    ('enumeration-constants', 187, '''
enum TYPES { T_BOOL = 0, T_BYTE, T_LONG = 7, T_MINUS = -3 }; enum class Mode : unsigned char { off, on = 200 };
struct base_tag {}; struct bool_tag : base_tag { using type = unsigned char; static constexpr TYPES type_value = T_BOOL; static int less(type const &a, type const &b) { return a < b; } };
struct long_tag : base_tag { using type = long; static constexpr TYPES type_value = T_LONG; static constexpr TYPES other = T_MINUS; static constexpr Mode mode = Mode::on; static int less(type const &a, type const &b) { return a < b; } static int less_equal(type const &a, type const &b) { return !less(b, a); } };
constexpr TYPES chosen = T_MINUS; int table[long_tag::type_value] = {1, 2, 3}; extern int known[4]; int known[] = {5, 6, 7};
template <typename Tag> static int value_of(int k) { return k + Tag::type_value; }
template <typename Tag, typename type> inline __attribute__((visibility("hidden"))) int smallest(type *v, long n) { type best = v[0]; for (long i = 1; i < n; ++i) { if (Tag::less(v[i], best)) best = v[i]; } return (int)best * 10 + Tag::type_value; }
int cpp_test_entry() {
    long v[4] = {5, -9, 3, 12}; unsigned char b[3] = {1, 0, 1}; switch (T_LONG) { case long_tag::type_value: v[3] += 1; break; default: break; }
    return value_of<long_tag>(1) + value_of<bool_tag>(2) + smallest<long_tag, long>(v, 4) + smallest<bool_tag>(b, 3) + (int)long_tag::mode + chosen + (int)sizeof(table) + long_tag::other + (bool_tag::type_value == T_BOOL) + long_tag::less_equal(v[0], v[0]) + (int)v[3] + known[2] + known[3] + (int)sizeof(known);
}
'''),
    ('explicit-instantiation', -741, '''
template <typename... tags> struct taglist { static constexpr unsigned size = sizeof...(tags); }; template <class First, class... Rest> class other;
struct Item { int v; char c; }; extern __attribute__((visibility("hidden"))) Item items[2]; extern "C" { extern Item c_items[]; }
static int distance() { return (int)sizeof(items) + (int)sizeof(*c_items); }
struct up { static int less(int a, int b) { return a < b; } }; struct down { static int less(int a, int b) { return a > b; } };
template <typename Tag, typename type> inline __attribute__((visibility("hidden"))) int smallest(type *v, long n) { type best = v[0]; for (long i = 1; i < n; ++i) if (Tag::less(v[i], best)) best = v[i]; return (int)best; }
template __attribute__((visibility("hidden"))) int smallest<up, int>(int *, long); template int smallest<down, short>(short *, long); template int smallest<down>(int *v, long n);
namespace ns { template <class T> inline const T *pick(const T *a, const T &, T b) { return a + b; } template const char *pick<char>(const char *, const char &, char); }
template const int *ns::pick(const int *, const int &, int);
template <class T> T plain(T a) { return a + 1; } template int plain<int>(int); template short plain(short);
int cpp_test_entry() { int v[4] = {5, -9, 3, 12}; short s[3] = {1, 7, 2}; return smallest<up, int>(v, 4) * 100 + smallest<down, int>(v, 4) * 10 + smallest<down, short>(s, 3) + *ns::pick<int>(v, v[0], 2) + plain(4) + distance(); }
'''),
)
ADMITTED = (
    'template<class...T>void f(T...);int g(){f(1);return 0;}',
    'int a[2]={1,2};',
    'int a[]={1,2};',
    'extern "C" int value[2]={1,2};',
    'struct R{int x;};extern R items[];',
    'extern int a[4]; int a[]={1,2,3};',
    'template<class...T>struct L;',
    'template<class...T>struct L{static constexpr int n=sizeof...(T);};',
    'extern __attribute__((visibility("hidden"))) int y;',
    'struct S{struct{int a;} one,*link;union{float f;int i;} pun;};',
    'template<class T>T f(T x){return x;}template int f<int>(int);',
    'int f(double x){return __builtin_isnan(x)+__builtin_isinf(x)+__builtin_isfinite(x);}',
    'int f(int x){return __builtin_expect(!!(x),1);}',
    'template<class T>bool f(T x){return __builtin_isnan(x);}bool g(){return f(1.0);}',
    'template<class...T>struct L{};template<class T>struct U{L<T> x;};',
)
INVALID = (
    ('int a[2]={1,2,3};', 'cpp.too-many-initializers'),
    ('int a[];', 'cpp.incomplete-array'),
    ('const int a[3];', 'cpp.const-initializer'),
    ('int a[]={1.5};', 'cpp.narrowing-conversion'),
    ('struct S{private:struct{int a;} p;};int f(S&s){return s.p.a;}', 'cpp.member-access'),
    ('template<class T>T f(T x){return x;}template int f<int>(long);', 'cpp.no-matching-function'),
    ('template<class T>T f(T x){return x;}template int f<int>(int);template int f<int>(int);', 'cpp.redefinition'),
    ('template<class T>T f(T);template int f<int>(int);', 'cpp.template-definition'),
    ('int f(int x){return __builtin_isnan(x);}', 'cpp.invalid-conversion'),
    ('int f(){return __builtin_expect(1);}', 'cpp.no-matching-function'),
)
GAPS = (
    ('struct S{int a;};S s[]={1,2};', 'cpp.unsupported.array-brace-elision'),
    ('struct S{struct{int f(){return 1;}} a;};', 'cpp.unsupported.classes'),
    ('struct S{struct{int a=1;} a;};', 'cpp.unsupported.classes'),
    ('inline __attribute__((weak)) int f(){return 1;}', 'cpp.unsupported.attributes'),
)


def units(source):
    return (('tables.cpp', source),)


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    assert compile_host_cpp(units(source)) == compile_host_cpp(units(source))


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
    assert run_reference_cpp(units(source), tmp_path) == expected


@pytest.mark.parametrize('source', ADMITTED)
def test_former_gaps_are_admitted(source):
    for target in ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu'):
        CppParser(target_triple=target).parse(source)


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(source)
    assert error.value.code == code


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(source)
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source in ADMITTED]
                         + [(source, True) for source, _ in GAPS] + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, output = reference_rejects(units(source), tmp_path)
    assert rejected is not valid, output


# These calls reach the platform's math library, so they run on this host only.
MATH = r'''
#include <math.h>
#include <cmath>
using std::isgreater;
using std::isless;
static int classify(double x) { return (__builtin_isnan(x) ? 1 : 0) + (__builtin_isfinite(x) ? 2 : 0) + (__builtin_isinf(x) ? 4 : 0); }
static int narrow(float x) { return (__builtin_isnan(x) != 0) + 2 * (__builtin_isfinite(x) != 0) + 4 * (__builtin_isinf(x) != 0); }
static int scale(double x) { return (int)(x * 1000); }
int cpp_test_entry() {
    double zero = 0.0, nan = zero / zero, inf = 1.0 / zero, whole = 0; float part = 0, small = 2.5f;
    int calls = 0, result = classify(1.5) + classify(nan) * 10 + classify(inf) * 100 + narrow((float)nan) * 1000 + narrow(-(float)inf) * 10000;
    if (__builtin_expect(!!(++calls > 0), 1)) result += 7;
    result += scale(std::atan2(1.0, 2.0)) + scale(hypot(3.0, 4.0)) + scale(pow(2.0, 0.5)) + scale(::fmod(7.5, 2.0));
    result += scale(std::modf(3.25, &whole)) + (int)whole + scale(modff(small, &part)) + (int)part + scale(powf(small, 2.0f));
    result += scale(std::log1p(0.5)) + scale(expm1(0.5)) + scale(log1pf(0.5f)) + scale(fmodl(9.0L, 4.0L));
    result += isgreater(2.0, 1.0) + 2 * isless(nan, 1.0) + 4 * std::isgreater(1.0f, small) + 8 * isless(1.0f, small) + (int)__builtin_expect(300L, 0) + calls;
    return result;
}
'''


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_math_functions_and_builtins_run_with_owned_headers(tmp_path, monkeypatch):
    source = preprocess_cpp(MATH, target_triple='arm64-apple-darwin')
    assert run_owned_cpp(units(source), tmp_path, monkeypatch) == 59569


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE or REFERENCE_UNAVAILABLE)
def test_reference_compiler_returns_the_same_math_value(tmp_path):
    assert run_reference_cpp(units(MATH), tmp_path) == 59569


BOX = '''
struct Shape { virtual int sides() { return 0; } virtual ~Shape() {} };
template <class T> struct Box : Shape {
  Box(T a); Box(const Box &); ~Box() override;
  T get() const; static T twice(T a); int sides() override; explicit operator bool() const;
  struct Lid { T turned(T a); struct Hinge { static T pins(); }; };
  static T count; T value;
};
'''
MEMBERS = '''
template <class T> Box<T>::Box(T a) : value(a) { ++count; }
template <class T> Box<T>::Box(const Box &other) : value(other.value + 1) { ++count; }
template <class T> Box<T>::~Box() { --count; }
template <class T> T Box<T>::get() const { return value; }
template <class T> T Box<T>::twice(T a) { return a * 2; }
template <class T> int Box<T>::sides() { return 4; }
template <class T> Box<T>::operator bool() const { return value > 3; }
template <class T> T Box<T>::count = 0;
template struct Box<int>;
template class Box<long>;
'''
BOX_UNITS = (('members.cpp', BOX + MEMBERS), ('user.cpp', BOX + '''
template <class T> int use(T a) {
  Box<T> box(a), copy(box); Shape *shape = &copy;
  return (int)(copy.get() * 100 + Box<T>::twice(a) * 10 + shape->sides() + (box ? 1 : 0) + Box<T>::count);
}
int cpp_test_entry() { int n = use(3); n = n * 10 + use(5L); return n * 10 + (int)Box<int>::count; }
'''))


def test_explicit_class_instantiation_defines_the_members_without_a_use():
    from tests.cpp.owned_execution import generate_owned_cpp_unit
    for triple in ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu'):
        source = BOX.replace('T turned(T a);', 'T turned(T a) { return a; }').replace(
            'static T pins();', 'static T pins() { return 2; }') + MEMBERS
        unit = CppParser(target_triple=triple).parse(source, 'members.cpp')
        text = str(generate_owned_cpp_unit(unit, source, 'members.cpp', triple).module)
        defined = {line.split('@')[1].split('(')[0].strip('"') for line in text.splitlines()
                   if line.startswith('define ')}
        assert {'_ZN3BoxIiEC1Ei', '_ZN3BoxIiEC1ERKS0_', '_ZN3BoxIiED1Ev', '_ZNK3BoxIiE3getEv', '_ZN3BoxIiE5twiceEi',
                '_ZN3BoxIiE5sidesEv', '_ZNK3BoxIiEcvbEv', '_ZN3BoxIiE3Lid6turnedEi', '_ZN3BoxIiE3Lid5Hinge4pinsEv',
                '_ZN3BoxIlEC1El', '_ZNK3BoxIlE3getEv'} <= defined


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_other_units_link_with_an_explicit_class_instantiation(tmp_path, monkeypatch):
    assert run_owned_cpp(BOX_UNITS, tmp_path, monkeypatch) == 53670


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_links_the_same_instantiation(tmp_path):
    assert run_reference_cpp(BOX_UNITS, tmp_path) == 53670
