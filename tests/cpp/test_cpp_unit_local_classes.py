"""Classes that no other unit can name, and objects that every unit shares.

In-class functions and constants of a class in an unnamed namespace, template
specializations for such a class, constant block statics of inline functions,
braced default member initializers, and the lvalue that an assignment gives.
N4659 [basic.link], [class.mfct], [class.static.data], [dcl.inline]/6,
[class.mem], [expr.ass]. GAPS are valid C++17 that is not implemented; INVALID
must be rejected by both compilers.
"""
import pytest

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('functions-of-an-unnamed-namespace-class', 42, '''
namespace {
enum Kind { one = 1, two = 2 };
struct Counter {
    int n; Kind kind;
    Counter() : n(3), kind(two) {}
    explicit Counter(int x, Kind k = one) : n(x), kind(k) {}
    int get() const { return n * kind; }
    static int next() { static int calls = 0; return ++calls; }
    Counter &operator+=(const Counter &o) { n += o.n; return *this; }
};
struct Guard { int *p; Guard(int *q) : p(q) {} ~Guard() { ++*p; } };
struct Plain { int x; Plain() = default; Plain(const Plain &) = delete; ~Plain() = default; inline int twice() { return 2 * x; } };
struct Shape { virtual int sides() const { return 1; } virtual ~Shape() {} };
struct Square : Shape { int sides() const override { return 4; } };
template <class T> struct Holder { typedef T Item; T v; Holder(T x) : v(x) {} T get() const { return v; } static T up(T x) { return x + 1; } };
int total(Counter a, Kind k) { return a.get() + k; }
}
static int sides(const Shape &s) { return s.sides(); }
int cpp_test_entry() {
    Counter a, b(5); int ended = 0; { Guard g(&ended); } Square q; Shape s; Holder<int> h(3);
    a += b;
    if (a.get() != 16 || Counter::next() + Counter::next() != 3 || total(b, two) != 7) return 1;
    Plain r; r.x = 4; if (r.twice() != 8) return 3;
    if (ended != 1 || sides(q) != 4 || sides(s) != 1 || h.get() + Holder<int>::up(1) != 5) return 2;
    return 42;
}
'''),
    ('a-replaced-default-initializer-is-not-evaluated', 42, '''
int trace = 0; int effect();
struct M { int n = effect(); M() : n(42) {} ~M() { trace += n; } };
struct O { M member; O() {} ~O() {} };
int cpp_test_entry() { { O o; } return trace; }
'''),
    ('two-unnamed-namespace-classes-of-one-name', 12, '''
namespace X { namespace { struct A { int g() { return 1; } }; } int h() { A a; return a.g(); } }
namespace { struct A { int g() { return 2; } }; }
int cpp_test_entry() { A a; return X::h() * 10 + a.g(); }
'''),
    ('constants-of-an-unnamed-namespace-class', 42, '''
struct Or { bool operator()(bool a, bool b) const { return a || b; } };
struct Point { int a, b; };
static int twice(int x) { return 2 * x; }
namespace {
struct Limits { static constexpr bool on = true; static constexpr int n = 7; };
template <class T> struct Traits;
template <> struct Traits<int> {
    static constexpr auto op = Or{}; static constexpr Point p = {3, 4}; static constexpr auto fn = twice;
    static int sum() { return Limits::n + p.a; }
};
}
struct Public { static constexpr auto op = Or{}; };
template <class T> static int go() { return Traits<T>::op(false, true) * 100 + Traits<T>::p.a * 10 + Traits<T>::p.b + Traits<T>::fn(5); }
int cpp_test_entry() {
    const Point *q = &Traits<int>::p;
    if (go<int>() != 144 || q->b != 4 || Traits<int>::sum() != 10 || !Limits::on || Public::op(false, false)) return 1;
    return 42;
}
'''),
    ('constant-block-statics-of-shared-functions', 42, '''
template <class T> const unsigned char *table(T) { static const unsigned char zero[4096] = {0}; return zero; }
inline int seventh() { static const int k = 7; const int *p = &k; return *p; }
struct Table { int at(int i) { static const short t[3] = {1, 2, 3}; return t[i]; } };
int cpp_test_entry() {
    Table t;
    if (table(1)[5] != 0 || table(1) != table(2) || seventh() != 7 || t.at(2) != 3) return 1;
    return 42;
}
'''),
    ('braced-default-member-initializers', 42, '''
struct Cell { long v; Cell() = default; Cell(long x) : v(x) {} Cell(const Cell &) = delete; Cell &operator=(const Cell &) = delete; };
struct Bits {
    int a{3}; int b = {4}; unsigned char raw[8] = {}; short more[2]{}; Cell c{5};
    Bits() {}
    explicit Bits(int x) : a(x) {}
    long sum() { long s = a + b + c.v; for (int i = 0; i < 8; ++i) s += raw[i]; return s + more[0] + more[1]; }
};
struct Mixed { Cell c; int n = 42; Mixed() : c(1) {} };
int cpp_test_entry() { Bits x; Bits y(10); Cell z{2}; Mixed m; return x.sum() * 2 + y.sum() - 1 + z.v - 2 + (m.n - 42) + (m.c.v - 1); }
'''),
    ('objects-of-class-constants', 777, '''
namespace { struct A { static constexpr int n = 7; static constexpr long m = 5; }; }
static int read(const int &x) { return x; }
int cpp_test_entry() {
    const int *p = &A::n; const long &r = A::m;
    return *p * 100 + read(A::n) * 10 + int(r) + (p == &A::n) + (&r == &A::m);
}
'''),
    ('the-lvalue-of-an-assignment', 42, '''
int calls; int data[4];
int *at(int i) { ++calls; return &data[i]; }
struct Sum { int n; Sum plus(Sum o) const { return Sum{n + o.n}; } Sum &operator+=(Sum o) { return *this = this->plus(o); } };
static void reset(int &x) { x = 0; }
int pick(int &x) { return x; }
int pick(long) { return -1; }
struct By { int v; By(int &x) : v(x) {} By(long) : v(-1) {} int pick(int &x) { return x; } int pick(long) { return -1; } static int one(int &x) { return x; } static int one(long) { return -1; } };
int cpp_test_entry() {
    int a = 1, b = 2;
    int &r = (*at(1) = 5); r += 1;
    if (data[1] != 6 || calls != 1) return 1;
    (a = b) = 9; if (a != 9 || b != 2) return 2;
    int *p = &(a = 4); if (p != &a) return 3;
    (a = 3) += 2; ++(b = 7); if (a != 5 || b != 8) return 4;
    reset(a = 6); if (a) return 5;
    By by(a = 3); if (pick(a = 4) != 4 || by.v != 3 || by.pick(a = 5) != 5 || By::one(a = 6) != 6) return 6;
    Sum s{1}; s += Sum{2}; s += Sum{39}; return s.n;
}
'''),
)
INVALID = (
    ('namespace{struct A{static constexpr int n=7;};}int main(){int*p=&A::n;return *p;}', 'cpp.invalid-conversion'),
    ('struct T{T(int){}};struct S{T t{1.5};S(){}};', 'cpp.narrowing-conversion'),
    ('struct At{long v;explicit At(long d):v(d){}At(const At&o):v(o.v+1){}};int main(){At b={5};return b.v;}', 'cpp.explicit-copy-list'),
    ('struct At{long v;At(const At&o):v(o.v+1){}At(int,int):v(1){}};int main(){At b{5};return b.v;}', 'cpp.no-viable-overload'),
    ('int main(){const int a=1;int b;(b=2)=a;(a=b);return 0;}', 'cpp.const-assignment'),
)
GAPS = (
    ('namespace{struct A{static int n;};int A::n=4;}int main(){return A::n;}', 'cpp.unsupported.static-data-members'),
    ('int f(){struct L{int a;int get(){return a;}};L x{1};return x.get();}', 'cpp.unsupported.class-linkage'),
    ('inline int f(){static int n=0;return ++n;}int main(){return f();}', 'cpp.unsupported.static-initialization-analysis'),
    ('inline int f(int a){if(a){static const int n=1;return n;}static const int n=2;return n;}int main(){return f(1);}', 'cpp.unsupported.static-initialization-analysis'),
    ('template<class T>int f(T x){static const double d=1.5;return x*d;}int main(){return f(1);}', 'cpp.unsupported.static-initialization-analysis'),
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


def test_shared_block_constants_have_their_itanium_names():
    """[dcl.inline]/6: every unit that defines the function names one object."""
    source = dict((name, text) for name, _, text in PROGRAMS)['constant-block-statics-of-shared-functions']
    tree = CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1], 'unit.cpp')
    shared = [item.name for item in tree.ext if getattr(item, 'definition_linkage', None) == 'external_odr_data']
    assert sorted(shared) == ['_ZZ5tableIiEPKhT_E4zero', '_ZZ7seventhvE1k', '_ZZN5Table2atEiE1t']


def test_class_constants_of_an_unnamed_namespace_are_internal():
    """[basic.link]/4: another unit can define its own object of the same name."""
    source = dict((name, text) for name, _, text in PROGRAMS)['objects-of-class-constants']
    tree = CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1], 'unit.cpp')
    objects = [item for item in tree.ext if isinstance(item, c_ast.Decl) and item.name
               and item.name.endswith(('1A1nE', '1A1mE'))]
    assert objects and all(item.storage == ['static'] for item in objects)
