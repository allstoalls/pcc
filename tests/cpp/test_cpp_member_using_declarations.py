"""`using Base::member;` that changes access or joins the functions of a class, compared with a reference compiler.

N4659 [namespace.udecl], [class.access.base], [over.match.funcs]/4.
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
    ('members-of-every-kind', 238918098, r'''
''' + RECORDER + r'''
struct A { int a = 1; };
class Core {
protected:
  int count = 3; static int total; using Word = unsigned short; enum Kind { None, Some = 5 };
  int size() const { return count; }
  int size(int k) const { return count * k; }
  static int twice(int x) { return 2 * x; }
  template <class T> T as() const { return T(count); }
  template <class T> int put(T x) { count += int(x); return count; }
  virtual int kind() const { return 10; }
  int hidden() { return -1; }
};
int Core::total = 9;
class Wide : A, private Core {
public:
  using Core::size; using Core::count; using Core::total; using Core::Word; using Core::Some; using Core::twice;
  using Core::as, Core::put; using Core::kind;
  int size(int a, int b) const { return a + b; }
  int hidden() { return Core::hidden() + a; }
};
struct Loud : Wide { using Wide::size; int size(const char *) { return 77; } int kind() const override { return 11; }
  int all() { return size() + size(2) + size(1, 1) + size("x") + count + total + twice(4); } };
struct IntCall { int operator()(int x) const { return x + 1; } };
struct TextCall { const char *operator()(const char *) const { return "text"; } };
template <class F, class G> struct Overloaded : F, G { using F::operator(); using G::operator(); };
struct Base { void f(int) { printf("Base f int\n"); } void f(double) { printf("Base f double\n"); } virtual void g(int) { printf("Base g int\n"); } virtual ~Base() {} };
struct Derived : A, Base { using Base::f; using Base::g; void f(int) { printf("Derived f int\n"); } void g(double) { printf("Derived g double\n"); } };
struct Last : Derived { void g(int) override { printf("Last g int\n"); } };
template <class T> struct Holder { T held{}; void set(T x) { held = x; } protected: int secret() { return 42; } };
template <class T> struct Open : private Holder<T> { using Super = Holder<T>; using Super::held; using Holder<T>::set; using Super::secret; void set(T a, T b) { set(a * b); } };
template <class... T> struct All : T... { using T::operator()...; };
int cpp_test_entry() {
  All<IntCall, TextCall> all; printf("%d %s\n", all(1), all("t"));
  Wide w; printf("%d %d %d %d %d %d\n", w.size(), w.size(4), w.size(5, 6), w.count, w.total, w.twice(7));
  w.count = 8; Wide::Word word = 65535; ++word; printf("%d %d %d %d %d\n", w.size(), word, Wide::Some, Wide::twice(3), Wide::total);
  printf("%g %d %d %d\n", w.as<double>(), w.put(2.5), w.hidden(), w.kind());
  Loud l; printf("%d %d %s\n", l.all(), static_cast<Wide &>(l).kind(), l.size("q") == 77 ? "yes" : "no");
  Overloaded<IntCall, TextCall> both; printf("%d %s\n", both(4), both("s"));
  Derived d; d.f(1); d.f(1.5); d.g(1); d.g(1.5); Last last; Derived &r = last; r.g(1); r.g(2.5);
  Open<int> o; o.set(6); printf("%d ", o.held); o.set(3, 5); printf("%d %d\n", o.held, o.secret());
  const Wide &cw = w; int (*p)(int) = &Wide::twice; printf("%d %d\n", cw.count, p(21));
  return recorded();
}
'''),
)
INVALID = (
    'class A{int x;};struct B:A{using A::x;};',
    'struct A{int x;};struct B:A{using A::y;};',
    'struct A{int x;};struct B{using A::x;};',
    'struct A{int x;};struct B:A{private:using A::x;};int f(B&b){return b.x;}',
    'struct A{int x;};struct B:A{int x;using A::x;};',
    'struct A{void f(int){}};struct B:A{private:using A::f;public:void f(char*){}};void g(B&b){b.f(1);}',
    'struct A{void f(int){}};struct B:A{using A::f;};void B::f(int){}',
    'struct L{void f(int){}};struct R{void f(int){}};struct D:L,R{using L::f;using R::f;};void g(D&d){d.f(1);}',
    'struct A{int x;};struct B:A{using A::x;B():x(1){}};',
    'struct A{~A(){}};struct B:A{using A::~A;};',
    'struct A{};struct B:A{};struct C:B{using A::A;};',
)
GAPS = (
    ('struct A{int v;};struct B:A{using A::operator=;};', 'cpp.unsupported.base-classes'),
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
