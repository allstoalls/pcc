"""Pointers to functions and C-style casts, executed and compared with a reference compiler.

N4659 [conv.func], [over.over], [expr.call], [expr.cast]. NumPy passes sort
comparisons, allocator hooks and ufunc loops this way. ADMITTED holds the exact
sources that other modules used to pin as gaps. GAPS are valid C++17 that stays
diagnosed; INVALID must be rejected by both compilers.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('empty-return-in-partial-specialization', 42, '''
struct Empty {};
template<class F, class P> struct Kind { static constexpr int n = 1; };
template<class F> struct Kind<F, Empty (*)()> { static constexpr int n = 42; };
int cpp_test_entry() {
    return Kind<int, Empty (*)()>::n + Kind<int, int (*)()>::n - 1;
}
'''),
    ('comparison-callbacks', 550605, '''
typedef int (Compare)(const void *, const void *, void *);
static int ascending(const void *a, const void *b, void *count) {
    ++*static_cast<int *>(count);
    return *static_cast<const int *>(a) - *static_cast<const int *>(b);
}
static int descending(const void *a, const void *b, void *count) { return -ascending(a, b, count); }
static void sort(int *values, int n, Compare *cmp, void *extra) {
    for (int i = 1; i < n; ++i)
        for (int j = i; j > 0 && cmp(values + j - 1, values + j, extra) > 0; --j) {
            int held = values[j]; values[j] = values[j - 1]; values[j - 1] = held;
        }
}
int cpp_test_entry() {
    int values[5] = {4, 1, 5, 2, 3}, count = 0, result = 0;
    sort(values, 5, ascending, &count);
    for (int i = 0; i < 5; ++i) result = result * 10 + values[i];
    Compare *cmp = &descending;
    sort(values, 5, cmp, &count);
    for (int i = 0; i < 5; ++i) result = result * 10 + values[i];
    return (result ^ count) % 1000003;
}
'''),
    ('member-tables', 109128, '''
typedef int (Unary)(int);
static int twice(int x) { return 2 * x; }
static int next(int x) { return x + 1; }
static void *grab(void *context, unsigned long size) { *(unsigned long *)context += size; return context; }
static void drop(void *context, void *pointer, unsigned long size) { if (pointer) *(unsigned long *)context -= size; }
typedef struct {
    Unary *table[3];
    Unary *single;
    void *context;
    void *(*take)(void *context, unsigned long size);
    void (*give)(void *context, void *pointer, unsigned long size);
    int tail;
} Operations;
static int use(Operations *ops, int index, int value) {
    int result = ops->single(value);
    if (ops->table[index] != nullptr) result += (*ops->table[index])(value);
    if (!ops->table[2]) result += 1000;
    void *held = ops->take(ops->context, 24);
    ops->give(ops->context, held, 5);
    return result;
}
int cpp_test_entry() {
    unsigned long used = 3;
    Operations ops;
    ops.table[0] = twice; ops.table[1] = &next; ops.table[2] = nullptr;
    ops.single = ops.table[0]; ops.context = &used; ops.take = grab; ops.give = drop; ops.tail = 7;
    Operations copy = ops;
    return use(&copy, 0, 20) * 100 + use(&ops, 1, 5) + (int)used + copy.tail + (int)sizeof(Operations);
}
'''),
    ('callee-and-argument-order', 111746, '''
typedef int (*Op)(int, int);
static int add(int a, int b) { return a + b; }
static int mul(int a, int b) { return a * b; }

static int trace = 0;
static int change(Op *slot, int value) { trace = trace * 10 + 2; *slot = mul; return value; }
static Op fetch(Op *slot) { trace = trace * 10 + 1; return *slot; }
struct Holder { Op op; int scale; int run(int a) { return op(a, scale) + (*op)(a, 1); } };
int cpp_test_entry() {
    Op slot = add;
    int a = slot(change(&slot, 5), 6);
    slot = add;
    int b = fetch(&slot)(change(&slot, 7), 8);
    Holder h; h.op = mul; h.scale = 9;
    return a * 10000 + b * 100 + trace + h.run(3) + (slot == mul) + (true ? add : mul)(1, 2);
}
'''),
    ('overload-selection', 51190, '''
int pick(int x) { return x + 1; }
long pick(long x) { return x + 2; }
double pick(double x) { return x + 4; }
typedef long (*Long)(long);
typedef double (*Double)(double);
Long choose(bool first, Long other) { if (first) return pick; return other; }
static long third(long x) { return x * 3; }
int cpp_test_entry() {
    int (*one)(int) = pick;
    Double two = &pick;
    Long three(pick);
    three = third;
    Long four = choose(true, three);
    Long five = choose(false, three);
    bool same = four == third || five != three;
    return one(10) + (int)two(20) + (int)three(30) * 100 + (int)four(40) * 1000 + (int)(*five)(50) + same + (one ? 5 : 6);
}
'''),
    ('array-and-enum-parameters', 428, '''
struct Meta { int id; }; enum Kind { none, some = 5 };
extern "C" { __attribute__((visibility("hidden"))) int by_kind(enum Kind k, Kind); __attribute__((visibility("hidden"))) Kind next(Kind); extern __attribute__((visibility("hidden"))) int hidden_object; static inline __attribute__((unused)) int helper(int x) { return x * 2; } }
int hidden_object = 9; int by_kind(Kind a, Kind b) { return a * 10 + b; } Kind next(Kind k) { return k == none ? some : none; }
typedef int (Translate)(int n, Meta *const wrapped[], Meta *const given[], Meta *out[]);
static int run(int n, Meta *const wrapped[], Meta *const given[], Meta *out[]) { int t = 0; for (int i = 0; i < n; ++i) { t = t * 10 + wrapped[i]->id + given[i]->id; out[i] = wrapped[i]; } return t; }
static int names(const char *list[], const int rows[][3]) { return list[1][0] + rows[1][2]; }
static int twice(int x) { return x * 2; } static int pick(int x) { return x; } static int pick(double) { return 7; }
int (*single)(int) = twice; int (*by_address)(int) = &twice; int (*chosen)(double) = pick; typedef int (*Fp)(int); static const Fp list[] = {pick, twice}; Fp none_fp = nullptr;
struct Slots { Fp f; int n; };
int cpp_test_entry() {
    Meta a = {1}, b = {2}; Meta *in[2] = {&a, &b}; Meta *out[2] = {nullptr, nullptr}; Translate *t = run;
    const char *n[] = {"q", "z"}; int rows[2][3] = {{1, 2, 3}, {4, 5, 6}}; Slots s = {twice, 4};
    return t(2, in, in, out) + out[1]->id + by_kind(next(none), some) + hidden_object + helper(5) + names(n, rows) + single(3) + by_address(4) + chosen(1.5) + list[0](50) + list[1](60) + (none_fp == nullptr) + s.f(s.n);
}
'''),
    ('reference-and-enum-signatures', 105059, '''
typedef int &(*Select)(int *, int);
typedef void (*Update)(int &, const int &);
static int &at(int *p, int i) { return p[i]; }
static void bump(int &target, const int &by) { target += by; }
enum Mode { off, on = 4 };
typedef Mode (*Flip)(Mode, unsigned char, float);
static Mode flip(Mode m, unsigned char c, float f) { return m == off && c == 200 && f > 0.5f ? on : off; }
struct Pair { int a, b; };
typedef int (*Sum)(const Pair *, const Pair &);
static int sum(const Pair *p, const Pair &q) { return p->a * q.b + p->b * q.a; }
extern "C" { typedef int (*CInt)(int); static int cint(int x) { return x - 1; } }
static int cppint(int x) { return x - 2; }
int cpp_test_entry() {
    int data[3] = {1, 2, 3};
    Select s = at; Update u = bump; Flip f = flip; Sum m = sum;
    s(data, 1) = 50; u(s(data, 2), 7); u(data[0], s(data, 2));
    Pair p, q; p.a = 2; p.b = 3; q.a = 5; q.b = 7;
    CInt c = cint, d = cppint;
    return data[0] + data[1] * 100 + data[2] * 10000 + f(off, 200, 0.75) * 3 + m(&p, q) + c(5) + d(5);
}
'''),
    ('null-initializers', 31, '''
typedef int (*Fp)(int); Fp none_fp = nullptr; int *none = nullptr; struct R { Fp f; int *p; }; static const R table[1] = {{nullptr, nullptr}}; Fp fps[2] = {nullptr}; int cpp_test_entry() { return (none_fp == nullptr) + 2 * (none == nullptr) + 4 * (table[0].f == nullptr) + 8 * (fps[1] == nullptr) + 16 * (fps[0] == nullptr); }
'''),
    ('c-style-casts', 7577, '''
struct Array { int nd; char *data; };
struct Fields { int nd; char *data; void *extra; };
struct Base { int a; };
struct Derived : private Base { int b; Derived() : b(6) {} int base() { return ((Base *)this)->a; } void set() { ((Base *)this)->a = 11; } };
typedef int (*Unary)(int);
static int negate(int x) { return -x; }
static int overloaded(int x) { return x + 40; }
static long overloaded(long x) { return x; }
static int first(const Array *array) { return ((Fields *)array)->data[1] + ((const Fields *)array)->nd; }
int cpp_test_entry() {
    char bytes[4] = {1, 20, 3, 4};
    Fields fields; fields.nd = 5; fields.data = bytes; fields.extra = (void *)&bytes[2];
    void *opaque = &fields;
    Fields *items[2]; items[0] = (Fields *)opaque; items[1] = 0;
    void **generic = (void **)items;
    unsigned long address = (unsigned long)bytes;
    char *back = (char *)(address + 3);
    const int locked = 9; int *writable = (int *)&locked;
    int (*rows)[2] = (int (*)[2])(void *)bytes;
    Derived derived; derived.set();
    Unary one = (Unary)opaque; one = (Unary)(void *)negate; void *code = (void *)one;
    Unary two = (int (*)(int))overloaded;
    long (*three)(long) = (long (*)(long))(int (*)(int))two;
    return first((Array *)opaque) * 100 + *(char *)fields.extra + (((Fields *)generic[0])->nd) * 1000
        + (generic[1] == (void *)0) + *back + *writable + derived.base() + ((Derived *)(Base *)&derived)->b
        + ((Unary)code)(2) + two(2) + (three == (long (*)(long))two) + ((char *)rows == bytes)
        + (bool)opaque + (int)(long)(char *)0 + (long)nullptr;
}
'''),
    ('reference-results', 5, r'''
int &same(int &v) { return v; } int cpp_test_entry() { int &(*r)(int &) = same; int q = 1; r(q) = 5; return q; }
'''),
    ('reference-result-object', 5, r'''
int &same(int &v) { return v; } int &(*r)(int &) = same; int cpp_test_entry() { int q = 1; r(q) = 5; return q; }
'''),
    ('unary-plus', 129, r'''
int cpp_test_entry() { int a[3] = {1, 2, 3}; const int *p = a; auto q = +p; auto r = +a; auto f = +cpp_test_entry;
  return sizeof(+a) + *q + r[1] * 10 + (f == cpp_test_entry) * 100; }
'''),
)
ADMITTED = (
    'using F=void(); F* value;',
    'using F=void(); int f(F* p){return 42;}',
    'using F=void(); struct S{S(F*);};',
    'using F=void(); int f(F*); int main(){return f(nullptr);}',
    'void f(void (*p)(void*)){p(nullptr);}',
    'int (*fp)();',
    'int (*function)();',
    'using F=int();void f(bool c,F*p,F*q){c?p:q;}',
    'extern "C" int f(int (*callback)(int)){return callback(42);}',
    'int f(int*a[]);',
    'void*f(const int*p){return (void*)p;}',
    'int*f(void*p){return (int*)p;}',
    'void*f(){return (void*)0;}',
    'void*f(void*p){return (void*)p;}',
    'int f(){void*p=nullptr;int*q=(int*)p;return 0;}',
    'int main(){int x=1;return (long long)&x;}',
    'int main(){const int x=1;char*p=(char*)&x;return 0;}',
    'int f(){int x=1;int (*p)(&x);return *p;}',
    'int(*same(int(*p)[2]))[2]{return p;}',
    'struct R{int v;};R make();R (*p)()=make;',
)
INVALID = (
    ('static int one(int x){return x;}static int two(int x){return x;}static int two(double){return 7;}int f(){return one;}', 'cpp.invalid-conversion'),
    ('static int one(int x){return x;}static int two(int x){return x;}static int two(double){return 7;}int (*p)(char)=two;', 'cpp.no-matching-function'),
    ('static int one(int x){return x;}static int two(int x){return x;}static int two(double){return 7;}int (*p)(char)=one;', 'cpp.invalid-conversion'),
    ('int f(int (*p)(int)){return p(1,2);}', 'cpp.no-viable-overload'),
    ('using F=int();long f(F*p,F*q){return p-q;}', 'cpp.invalid-operands'),
    ('using F=int();F*f(F*p){return p+1;}', 'cpp.invalid-operands'),
    ('double f(int*p){return (double)p;}', 'cpp.invalid-conversion'),
    ('int*f(double x){return (int*)x;}', 'cpp.invalid-conversion'),
    ('int f(int x){(int*)&x=nullptr;return 0;}', 'cpp.not-lvalue'),
    ('int f(int*const a[]);int g(const int**p){return f(p);}', 'cpp.no-viable-overload'),
)
GAPS = (
    ('int f(int (*p)(int,...));', 'cpp.unsupported.variadic-functions'),
)


def units(source):
    return (('pointers.cpp', source),)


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
