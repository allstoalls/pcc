"""A class-key before a name with template arguments, and entities with the name `final`.

N4659 [dcl.type.elab], [class]/2.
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
    ('parameters-members-and-objects', 6221, r'''
template <class T>
struct Box {
  T value;
  struct Inner {
    T part;
  };
  T twice() { return value * 2; }
};
template <class T>
union Either {
  T first;
  int second;
};
template <class T>
class Node {
 public:
  T item;
  class Node<T> *next;
};
struct Point {
  int x, y;
};

struct Box<int> global = {5};
extern struct Box<char> late;
struct Box<char> late = {7};
struct Point final = {3, 4}, *where = &final;

template <class T>
int open(struct Box<T> *box) {
  struct Box<T> copy = *box;
  return copy.twice();
}
template <class T>
struct Box<T> wrap(T value) {
  return {value};
}
template <class T>
int part(struct Box<T>::Inner inner, T more) {
  return inner.part + more;
}
struct Point *moved(struct Point final) {
  static struct Point kept;
  kept = {final.y, final.x};
  return &kept;
}

struct Holder {
  struct Box<int> own;
  struct Box<short> *other;
  struct Point final;
};

int cpp_test_entry() {
  struct Box<short> small{6};
  Holder holder{{8}, &small, {9, 10}};
  union Either<char> either;
  either.first = 11;
  class Node<int> last{12, nullptr}, first{13, &last};
  struct Box<int>::Inner inner{14};
  int sum = open(&global) + open(holder.other) + wrap(late.value).value + part(inner, 15);
  sum = sum * 10 + holder.own.value + holder.final.y + either.first + first.next->item;
  return sum * 10 + where->x + moved(final)->x + static_cast<int>(sizeof(struct Box<struct Box<int>>));
}
'''),
)
VALID = (
    'struct B { int a; }; struct B final; int f() { return final.a; }',
    'struct B { int a; }; struct B final = {3}, *next = &final; int f() { return final.a + next->a; }',
    'struct B { int a; struct C { int z; }; struct C final; }; int f() { B b{1, {2}}; return b.final.z; }',
    'struct B; int f(struct B final);',
    'struct B { int a; }; int f(struct B final) { return final.a; }',
    'struct final { int a; }; struct final final; int f() { return ::final.a; }',
    'struct final final { int a; }; int f() { final x{3}; return x.a; }',
    'struct A { int k; }; struct B final : A { int a; }; int f() { B b{{1}, 2}; return b.k; }',
    'template <class T> struct B { T a; }; struct B<int> final; int f() { return final.a; }',
    'template <class T> struct B { T a; }; template <> struct B<int> final { int z; }; int f() { B<int> '
    'b{3}; return b.z; }',
    'union U { int a; }; union U final; int f() { return final.a; }',
    'enum E { x }; enum E final; int f() { return final; }',
    'template <class T> struct B { T a; }; struct B<int> x; int f() { return x.a; }',
    'template <class T> struct B { T a; }; struct B<int> *x, y; int f() { x = &y; return x->a; }',
    'template <class T> struct B { T a; }; int f() { struct B<int> x{3}; return x.a; }',
    'template <class T> struct B { T a; }; struct B<int> f() { return {3}; }',
    'struct B { int a; }; struct B final() { return {3}; } int f() { return final().a; }',
    'struct B { int a; }; struct B final[2] = {{3}, {4}}; int f() { return final[1].a; }',
    'struct B { int a; }; struct C { struct B final() { return {3}; } int g() { return final().a; } struct '
    'B final_; struct B *final2; };',
    'struct C { struct D final { int a; }; struct D final2; }; int f() { C c{{3}}; return c.final2.a; }',
    'struct A { }; struct C { struct D final : A { int a; } d; }; int f() { C c{{{}, 3}}; return c.d.a; }',
    'struct A { }; int f() { struct D final : ::A { int a; } d{{}, 3}; return d.a; }',
    'template <class T> struct B { T a; }; int f(struct B<int> x) { return x.a; }',
    'template <class T> struct B { T a; }; int f() { return sizeof(struct B<int>); }',
    'template <class T> struct B { T a; }; struct C { struct B<int> x; struct B<char> *p; struct B<int> '
    'g() { return x; } }; int f() { C c{{3}, 0}; return c.g().a; }',
    'template <class T> struct B { T a; }; template <class T> struct B<T> g(T x) { return {x}; } int f() { '
    'return g(3).a; }',
    'template <class T> struct B { T a; }; template <class T> struct B<T *> g(T *x) { return {x}; } int '
    'f(int *p) { return *g(p).a; }',
    'namespace n { template <class T> struct B { T a; }; } struct n::B<int> x; int f() { return x.a; }',
    'template <class T> struct B { T a; }; static struct B<int> x; extern struct B<int> y; const struct '
    'B<int> z = {3}; typedef struct B<int> t; using u = struct B<int>; int f() { return x.a + z.a + '
    'sizeof(t) + sizeof(u); }',
    'template <class T> struct B { T a; }; template <class T> struct B<T *> { int z; }; template <> struct '
    'B<char> { int q; }; template struct B<int>; int f() { return B<char>{3}.q; }',
    'template <class T> struct B { T a; }; template <class T> struct B<T *>; template <> struct B<char>; '
    'extern template struct B<int>; int f() { return B<int>{3}.a; }',
    'template <class T> class B { public: T a; }; struct B<int> x; int f() { return x.a; }',
    'template <class T> struct B { T a; }; struct C { template <class T> friend struct B; friend struct '
    'B<int>; }; int f() { return B<int>{3}.a; }',
    'template <class T> struct B { struct In { int z; }; }; struct B<int>::In x; int f() { return x.z; }',
    'template <class T> struct B { struct In { int z; }; }; template <class T> struct B<T>::In g(T) { '
    'return {3}; } int f() { return g(1).z; }',
    'template <class T, int N> struct B { T a[N]; }; struct B<int, (3 > 2)> x; struct B<struct B<int, 2>, '
    '2> y; int f() { return sizeof(x) + sizeof(y); }',
    'template <class T> struct B { T a; }; int f() { for (struct B<int> x{3}; x.a; x.a = 0) return x.a; '
    'return 0; }',
    'template <class T> struct B { T a; }; int f(void *p) { return static_cast<struct B<int> *>(p)->a + '
    '((struct B<int> *)p)->a; }',
    'template <class T> struct B { T a; B() : a(2) { } }; int f() { struct B<int> *p = new struct B<int>; '
    'return p->a; }',
    'template <class T> union U { T a; int b; }; union U<char> x; int f() { return x.b; }',
    'template <class T> struct B { T a; }; struct B<int> const x = {3}, *p = &x; const struct B<int> &r = '
    'x; int f() { return p->a + r.a; }',
    'template <class T> struct B { T a; }; template <class T> int g(struct B<T> x) { return x.a; } '
    'template <class T> int h(struct B<T> *x) { struct B<T> y = *x; return y.a; } int f() { struct B<int> '
    'b{3}; return g(b) + h(&b); }',
    'template <class T> struct B { template <class U> struct In { U a; }; }; struct B<int>::In<char> x; '
    'template <class T> int g(T t) { struct B<T>::template In<char> y{1}; return y.a; } int f() { return '
    'x.a + g(2); }',
    'template <class T> struct B { T a; }; struct C : B<int> { struct B<int> own; }; int f() { C c{{1}, '
    '{2}}; return c.own.a; }',
    'template <class T> struct B { T a; }; struct B<int> *g(); struct B<int> *g() { return 0; } int f() { '
    'return g() == 0; }',
    'template <class T> struct B { T a; }; template <class T> struct D { struct B<T> x; }; int f() { '
    'D<int> d{{3}}; return d.x.a; }',
    'template <class T> struct B { T a; }; int f() { if (struct B<int> *p = new B<int>{3}) return p->a; '
    'return 0; }',
    'template <class T> struct B { T a; }; template <class T> struct P { static const int v = 0; }; '
    'template <class T> struct P<struct B<T>> { static const int v = 1; }; static_assert(P<B<int>>::v == 1 '
    '&& P<struct B<char>>::v == 1);',
    'template <class T> struct B { T a; }; int x = 1, y = 2; bool f() { struct S { int a; } s{3}; return '
    's.a < x || y > 1; }',
    'template <class T> struct B { struct In; In *p; }; template <class T> struct B<T>::In { T z; }; int '
    'f() { B<int>::In x{3}; B<int> b{&x}; return b.p->z; }',
    'template <class T> struct B { struct In { T z; }; }; template <class T> int g(struct B<T>::In *x, T '
    'y) { return x->z + y; } int f() { struct B<int>::In a{3}; return g(&a, 4); }',
    'template <class T> struct B { T a; }; template <class T> struct Q { T a; }; int f() { Q<struct '
    'B<int>> x{{3}}; Q<Q<struct B<int>>> y{{{4}}}; return x.a.a + y.a.a.a; }',
    'struct A { }; struct D final : ::A { int a; }; int f() { D d{{}, 3}; return d.a; }',
)
INVALID = (
    ('struct B final;',
     'cpp.incomplete-class'),
    ('struct B final final { };',
     'cpp.invalid-class-final'),
    ('struct B final { int a; }; struct D : B { };',
     'cpp.derive-final-class'),
    ('class B final final{};',
     'cpp.invalid-class-final'),
    ('template <class T> struct B { T a; }; union B<int> x;',
     'cpp.class-key-mismatch'),
    ('template <class T> struct B { T a; }; struct B<int>;',
     'cpp.redeclaration'),
    ('template <class T> struct B { T a; }; struct B<int> { };',
     'cpp.redeclaration'),
    ('template <class T> struct B { T a; }; template <class T> using A = B<T>; struct A<int> x;',
     'cpp.redeclaration'),
    ('template <class T> struct B { typedef B type; }; struct B<int>::type x;',
     'cpp.redeclaration'),
    ('template <class T> union U { T a; int b; }; struct U<char> x;',
     'cpp.class-key-mismatch'),
)
GAPS = (
    ('struct B { int a; }; int f() { struct B final{4}; return final.a; }',
     'cpp.unsupported.syntax'),
    ('struct B final() { return {}; }',
     'cpp.unsupported.class-value-abi'),
    ('struct B { int a; }; struct C { struct B final : 3; };',
     'cpp.unsupported.syntax'),
    ('struct A { int k; }; struct D : struct A { };',
     'cpp.unsupported.classes'),
    ('template <int N> struct B { int a; }; struct B<sizeof(int) >> 1> x;',
     'cpp.unsupported.syntax'),
    ('template <class T> struct B { struct In { T z; }; int g(); In h(); }; template <class T> struct '
     'B<T>::In B<T>::h() { return {4}; } int f() { return B<int>().h().z; }',
     'cpp.unsupported.class-templates'),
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
