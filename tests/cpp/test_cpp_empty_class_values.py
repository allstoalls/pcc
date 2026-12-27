"""Values of empty classes, executed, compared and linked with a reference compiler.

N4659 [expr.type.conv], [expr.call]/4, [over.best.ics]/6, [over.ics.rank]/4.4;
the empty-class rules of the arm64 Darwin, x86-64 System V and AArch64 Linux calling
conventions. NumPy dispatches on tags such as `npy::int_tag{}`. GAPS are valid
C++17 that stays diagnosed; INVALID must be rejected by both compilers.
"""
import itertools
import re
import subprocess

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.sema import Scope
from tests.cpp.darwin_execution import (
    REFERENCE, REFERENCE_MAIN, REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, reference_rejects, run_owned_cpp,
    run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp, unit_ir
from tests.cpp.test_cpp_owned_execution import owned_only

SHARED = '''
struct Low {};
struct High {};
struct Named : Low { using type = int; int twice(int x) const { return 2 * x; } };
typedef struct { double re, im; } Pair;
int pick(int value, Low);
int pick(int value, High);
long many(Low, long a, Low, long b, long c, long d, long e, long f, long g, High, long h, long i, long j, High);
double mixed(Low, double a, int b, High, float c, Named, double d);
int through(Low const &, Low, int value);
extern "C" int c_linkage(Named tag, int value);
int addresses(Low a, Low b);
extern int results;
Low made(int value);
template <class T> T limit(T value, T low, Low);
template <class T> T limit(T value, T low, High);
template <class T> struct Wrap { T item; };
'''
DEFINE = SHARED + '''int pick(int value, Low) { return value + 1; }
int pick(int value, High) { return value + 2; }
long many(Low, long a, Low, long b, long c, long d, long e, long f, long g, High, long h, long i, long j, High) {
    return a + 2 * b + 3 * c + 4 * d + 5 * e + 6 * f + 7 * g + 8 * h + 9 * i + 10 * j;
}
double mixed(Low, double a, int b, High, float c, Named, double d) { return a * 1000 + b * 100 + c * 10 + d; }
int through(Low const &, Low, int value) { return value * 3; }
extern "C" int c_linkage(Named tag, int value) { return tag.twice(value); }
int addresses(Low a, Low b) { const void *x = &a, *y = &b; return x != y && x && y; }
int results;
Low made(int value) { results += value; return Low{}; }
template <class T> T limit(T value, T low, Low) { return value < low ? low : value; }
template <class T> T limit(T value, T low, High) { return value < low ? value : low; }
template int limit<int>(int, int, Low);
template int limit<int>(int, int, High);
'''
USE = SHARED + '''static int evaluated;
static Low &next(Low &tag) { evaluated++; return tag; }
static int forward(Named tag, int value) { return pick(value, tag) * 10 + through(tag, tag, value); }
int cpp_test_entry() {
    Low low;
    Named named, list[2];
    int at = 0, total = pick(3, low) * 10 + pick(3, High{});                     // 45
    total = total * 10 + (many(low, 1, Low{}, 2, 3, 4, 5, 6, 7, High(), 8, 9, 10, High{}) == 385);
    total = total * 10 + (mixed(named, 1.5, 2, High{}, 3.5f, named, 4.25) == 1739.25);
    total = total * 10 + addresses(low, low);
    total = total * 10 + pick(1, next(low)) + evaluated;                         // 2 + 1
    total = total * 10 + pick(1, list[at++]) + at;                               // 2 + 1
    total += limit(7, 4, low) * 100 + limit(7, 4, High{});                       // 704
    Low held = made(3);
    total += pick(1, made(4)) * 10 + pick(1, held) + results;                    // 20 + 2 + 7
    return total + forward(named, 4) + c_linkage(Named(), 5);                    // 50 + 12 + 10
}
'''
PROGRAMS = (
    ('values', 238368457, '''
struct Low {};
struct High {};
struct Named : Low { int twice(int x) const { return 2 * x; } };
struct Counter { Low tag; int calls; Low &get() { calls++; return tag; } };
static int evaluated;
static Low &next(Low &tag) { evaluated++; return tag; }
static int pick(int value, Low) { return value + 1; }
static int pick(int value, High) { return value + 2; }
static int nearest(Low) { return 1; }
static int nearest(const Named &) { return 2; }
static int depth(Low tag, int n) { return n ? depth(tag, n - 1) + 1 : 0; }
static int same(Low a, Low b) { Low *p = &a, *q = &b; return p != q && p == &a; }
static int defaults(Named tag, int value = 4) { return tag.twice(value); }
static int bound(const Low &tag, int value) { return value + (&tag != nullptr); }
int cpp_test_entry() {
    Low low, list[3];
    const Named named{};
    Counter counter;
    counter.calls = 0;
    int at = 0;
    Low *walk = list;
    int total = pick(3, low) * 10 + pick(3, High());                  // 45
    total = total * 10 + pick(1, next(low)) + evaluated;              // 3
    total = total * 10 + pick(1, list[at++]) + at;                    // 3
    total = total * 10 + pick(1, *walk++) + int(walk - list);         // 3
    total = total * 10 + pick(1, counter.get()) + counter.calls;      // 3
    total = total * 10 + nearest(low) * 3 + nearest(named);           // 5
    total = total * 10 + depth(Low{}, 6) + same(low, low);            // 7
    total = total * 10 + defaults(named) - bound(Named{}, 2);         // 5
    return total * 10 + pick(1, at ? list[0] : low) + (named.twice(2) == 4);
}
'''),
    ('assignment', 225742, '''
struct E { int operator()(int x) const { return x + 1; } };
struct F : E {};
struct C { E e; int k; };
static E make(int &n) { n++; return E(); }
static E &receiver(E &e, int &n) { n = n * 10 + 2; return e; }
template <class T> struct H {
    T t; int k;
    H(int x) : t(), k(x) {}
    H(const H &other) : t(other.t), k(other.k) {}
    ~H() { k = 0; }
    void set(const H &other) { t = other.t; k = other.k; }
};
int cpp_test_entry() {
    E a, b;
    F f;
    int n = 0;
    a = b;
    (a = f) = b;
    a = E();
    a = make(n);
    receiver(a, n) = make(n);
    E *p = &a;
    *p = b;
    C c = {{}, 5}, d = {{}, 7};
    c.e = d.e;
    H<E> x(3), y(4);
    x.set(y);
    return n * 10000 + c.k * 1000 + d.k * 100 + x.k * 10 + x.t(1);
}
'''),
)
ADMITTED = (
    'struct E{};int f(E,int a){return a;}int run(){E e;int k=0;int r=f((k++,e),3);return r*10+k;}',
    'struct S{};S f(){S s;return s;}',
    'struct S{};S f();',
    'struct S{};int f(){S a=S();return 0;}',
    'struct E{};E f(){return E{};}int run(){f();return 3;}',
    'struct E{};int run(){E a=E{};return 3;}',
    'struct E{};int f(E a){E b=a;return 3;}int run(){return f(E{});}',
    'struct E{};struct H{int v;H(E,int a):v(a){}};int run(){H h(E{},3);return h.v;}',
    'struct E{};int n;E mk(){n++;return E{};}int f(E,int a){return a;}int run(){int r=f(mk(),3);return r*10+n;}',
    'struct B{};struct D:B{};int f(B){return 1;}int f(D){return 2;}int run(){D d;return f(d)*10+f(B{});}',
    'struct B{};struct D:B{};int f(const B&){return 1;}int f(D){return 2;}int run(){D d;return f(d)*10+f(B{});}',
    'struct B{};struct D:B{};int f(B){return 1;}int f(const D&){return 2;}int run(){D d;return f(d)*10+f(B{});}',
    'struct B{int x;};struct D:B{};int f(const B&b){return b.x;}int run(){D d;d.x=4;return f(d);}',
    'struct E{int g(){return 7;}};int f(E e){return e.g();}int run(){E e;return f(e);}',
    'struct E{int g()const{return 7;}};int f(const E e){return e.g();}int run(){return f(E{});}',
    'struct E{};int f(E,int a=4){return a;}int run(){return f(E{});}',
    'struct E{};extern "C" int f(int a,E){return a;}int run(){return f(3,E{});}',
    'struct E{};static int f(E,int a){return a;}int run(){return f(E(),3);}',
    'struct E{};int f(E a,int n){return n?f(a,n-1)+1:0;}int run(){return f(E{},5);}',
    'struct B{};struct D:B{int v;};int f(B,int a){return a;}int run(){D d;d.v=3;return f(d,d.v);}',
    'struct B{};struct D:B{int v;};int f(const B&,int a){return a;}int run(){D d;d.v=3;return f(d,d.v);}',
    'struct B{};struct D:B{};const B&g(const B&b){return b;}int run(){D d;return &g(d)==(const B*)&d;}',
    'struct B{};struct D:B{};struct F:D{};int f(const B&){return 1;}int f(const D&){return 2;}int run(){F x;return f(x)*10+f(F{});}',
    'struct B{};struct D:B{};struct F:D{};int f(B){return 1;}int f(const D&){return 2;}int run(){F x;return f(x)*10+f(F{});}',
    'struct B{};struct D:B{};struct F:D{};int f(B){return 1;}int f(D){return 2;}int run(){F x;return f(x)*10+f(F{});}',
    'struct B{};struct D:B{};int f(B*){return 1;}int f(const B&){return 2;}int run(){D d;return f(&d)*10+f(d);}',
    'struct E{};int f(int,E){return 1;}int f(long,E){return 2;}int run(){return f(1,E{})*10+f(1L,E{});}',
    'struct E{};struct G2{};int f(E){return 1;}int f(G2){return 2;}int f(int){return 3;}int run(){return f(E{})*100+f(G2{})*10+f(1);}',
    'struct E{};int f(E);int f(const E);int f(E){return 3;}int run(){return f(E{});}',
    'struct E{};int f(E,int);int run(){return f(E{},3);}int f(E,int a){return a;}',
    'struct E{};int f(E,int a){return a;}int run(){E e;return f(true?e:e,3);}',
    'struct E{};int f(E,int a){return a;}struct K{E e;int n;E&get(){n++;return e;}};int run(){K k;k.n=0;int r=f(k.get(),3);return r*10+k.n;}',
    'struct E;int f(E);struct E{};int f(E){return 5;}int run(){return f(E{});}',
    'struct E;int f(E);int run(){return 1;}',
    'struct B{};struct D:B{int v;};D mk(){D d;d.v=1;return d;}int f(const B&,int a){return a;}int run(){return f(mk(),3);}',
)
INVALID = (
    ('struct B{};struct D:B{};int f(const D&){return 1;}int f(D){return 2;}int run(){D d;return f(d);}', 'cpp.ambiguous-overload'),
    ('struct B{};struct D:B{};int f(D){return 1;}int run(){B b;return f(b);}', 'cpp.no-viable-overload'),
    ('struct B{};struct D:B{};int f(D&){return 1;}int run(){return f(D{});}', 'cpp.no-viable-overload'),
    ('struct B{};struct D:B{};int f(B&){return 1;}int run(){return f(D{});}', 'cpp.no-viable-overload'),
    ('struct B{};class D:B{};int f(B){return 1;}int run(){return f(D{});}', 'cpp.inaccessible-base'),
    ('struct B{};class D:B{};int f(const B&){return 1;}int run(){return f(D{});}', 'cpp.inaccessible-base'),
    ('struct B{};struct D:B{};int f(B){return 1;}int f(const B&){return 2;}int run(){D d;return f(d);}', 'cpp.ambiguous-overload'),
    ('struct B{};struct D:B{};int f(B,int){return 1;}int f(D,long){return 2;}int run(){D d;return f(d,1);}', 'cpp.ambiguous-overload'),
)
GAPS = (
    ('union E{};int f(E){return 1;}int run(){E e;return f(e);}', 'cpp.unsupported.class-value-abi'),
    ('struct E{};int f(E,...){return 3;}int run(){return f(E{},1);}', 'cpp.unsupported.class-value-abi'),
    ('struct E{};int f(E e,int a){return a;}int run(){E e;return f(e,3)+f(static_cast<E>(e),4);}', 'cpp.unsupported.class-initialization'),
)


def units(source):
    return (('empty.cpp', source),)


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


def test_windows_passes_a_byte_which_stays_diagnosed():
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='x86_64-pc-windows-msvc').parse('struct E{};int f(int a,E){return a;}')
    assert error.value.code == 'cpp.unsupported.class-value-abi'


# The parameter types that Clang gives these functions and calls for AArch64 Linux.
BYTES = '''struct Tag {}; struct Derived : Tag {}; struct C { C(Tag, int); int m(Tag, long) const; virtual int v(Tag); int n; };
int many(int a, Tag, int b, Derived, int c) { return a + b + c; }
Tag give(Tag t, int) { return t; }
double floats(Tag, double x, Derived, float y) { return x + y; }
C::C(Tag, int k) : n(k) {}
int calls(C &c, int (*f)(Tag, int)) { C d(Tag(), 1), e{Tag{}, 2}; return f({}, 3) + many(1, {}, 2, {}, 3) + c.m({}, 9) + c.v({}); }
'''
SIGNATURES = {'_Z4manyi3Tagi7Derivedi': 'i32 i8 i32 i8 i32', '_Z4give3Tagi': 'i8 i32', '_Z6floats3Tagd7Derivedf': 'i8 double i8 float',
              '_ZN1CC1E3Tagi': 'ptr i8 i32', '_ZNK1C1mE3Tagl': 'ptr i8 i64', '_Z5callsR1CPFi3TagiE': 'ptr ptr'}


def test_a_c_function_takes_a_byte_for_an_empty_class_on_aarch64_linux():
    ir = unit_ir(BYTES, 'aarch64-unknown-linux-gnu')
    found = {name: ' '.join(part.split()[0] for part in parameters.split(','))
             for name, parameters in re.findall(r'^(?:define|declare) .*?@"?(_Z\w+)"?\((.*?)\)', ir, re.M)}
    assert {name: found.get(name) for name in SIGNATURES} == SIGNATURES
    calls = re.findall(r'call \S+ \((.*?)\) (@"?_Z\w+|%)', ir.partition('@"_Z5callsR1CPFi3TagiE"')[2] or ir)
    assert {(types, name.strip('@"')) for types, name in calls} >= {
        ('i8, i32', '%'), ('ptr, i8', '%'), ('i32, i8, i32, i8, i32', '_Z4manyi3Tagi7Derivedi'), ('ptr, i8, i64', '_ZNK1C1mE3Tagl')}


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_programs_run_natively_when_each_empty_class_takes_a_byte(tmp_path, monkeypatch):
    """The rule of AArch64 Linux, on this host."""
    monkeypatch.setattr(Scope, 'empty_byte', property(lambda scope: True, lambda scope, value: None))
    for name, expected, source in PROGRAMS:
        (tmp_path / name).mkdir()
        assert run_owned_cpp(units(source), tmp_path / name, monkeypatch) == expected, name


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE or REFERENCE_UNAVAILABLE)
def test_objects_link_with_the_reference_compiler_in_both_directions(tmp_path):
    """The convention of each call is the same in both compilers' objects."""
    from pcc.frontends.c.codegen.c_codegen import CCodeGenerator, postprocess_ir_text
    from pcc.frontends.c.passes.context import PassContext

    def reference(*arguments):
        subprocess.run([REFERENCE, '-std=c++17', '-w', *arguments], check=True, capture_output=True, timeout=120)

    for name, source in (('use', USE), ('define', DEFINE), ('main', REFERENCE_MAIN)):
        path = tmp_path / (name + '.cpp')
        path.write_text(source)
        reference('-c', str(path), '-o', str(tmp_path / (name + '.reference.o')))
        if name != 'main':
            generator = CCodeGenerator(translation_unit_name=path.name,
                                       pass_ctx=PassContext(opt_level=0, target_triple=TARGET))
            generator.generate_code(CppParser(target_triple=TARGET).parse(source, path.name))
            (tmp_path / (name + '.owned.o')).write_bytes(
                emit_owned_object(postprocess_ir_text(str(generator.module)), TARGET))
    for caller, callee in itertools.product(('reference', 'owned'), repeat=2):
        binary = tmp_path / (caller + '-' + callee)
        reference(*[str(tmp_path / name) for name in (
            'use.' + caller + '.o', 'define.' + callee + '.o', 'main.reference.o')], '-o', str(binary))
        run = subprocess.run([str(binary)], capture_output=True, timeout=10)
        assert int.from_bytes(run.stdout, 'little', signed=True) == 4511938, (caller, callee)
