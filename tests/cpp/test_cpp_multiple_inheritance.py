"""Several and virtual base classes: layout, conversions, tables, construction; compared with a reference compiler.

N4659 [class.mi], [class.member.lookup], [class.virtual], [class.base.init]/13, [class.cdtor], [conv.ptr]/3,
[expr.static.cast]/11. Each program prints addresses, sizes and the order of its calls.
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
    ('second-base-has-its-own-table', 1960255906, r'''
''' + RECORDER + r'''
struct A { int a = 1; virtual ~A() {} virtual int f() { return a; } };
struct B { int b = 2; virtual ~B() { printf("~B %d\n", b); } virtual int g(int x) { return b + x; } virtual int f() { return 77; } };
struct P { long p; char c; };
struct D : A, P, B {
    int d = 3;
    ~D() { printf("~D\n"); }
    int f() override { return d * 100 + a; }
    int g(int x) override { return d * 1000 + b + x; }
};
struct E : D { int g(int x) override { return D::g(x) + 1; } };
int cpp_test_entry() {
    D d; d.p = 9; d.c = 'x';
    A &a = d; B &b = d; P *p = &d;
    printf("%d %d %d %ld\n", a.f(), b.f(), b.g(5), p->p);
    printf("%d %d %d\n", (int)sizeof(D), (int)((char *)&b - (char *)&d), (int)((char *)p - (char *)&d));
    printf("%d\n", static_cast<D &>(b).d);
    printf("%d\n", static_cast<D *>(&b) == &d);
    D *null = nullptr; B *nb = null; printf("%d\n", nb == nullptr);
    B *e = new E; printf("%d %d\n", e->g(1), e->f()); delete e;
    D copy = d; copy.b = 50; B &cb = copy; printf("%d %d\n", cb.g(0), cb.f());
    d = copy; printf("%d\n", d.b);
  return recorded();
}
'''),
    ('interfaces-mixins-and-repeated-bases', 1571437702, r'''
#include <cstddef>
#include <memory>
#include <string>
''' + RECORDER + r'''
struct Shape { virtual ~Shape() = default; virtual double area() const = 0; virtual const char *name() const { return "shape"; } };
struct Named { std::string label; explicit Named(const char *text) : label(text) {} virtual ~Named() { printf("~Named %s\n", label.c_str()); } virtual std::string describe() const { return "named " + label; } };
struct Counter { int count = 0; int next() { return ++count; } static int limit() { return 7; } };
class Square final : public Shape, public Named, protected Counter {
  double side;
 public:
  Square(double s, const char *text) : Named(text), side(s) {}
  double area() const override { return side * side; }
  std::string describe() const override { return "square " + label + " " + std::to_string(int(area())); }
  int tick() { return next() + count; }
};
template <class Derived> struct Crtp { int twice() const { return 2 * static_cast<const Derived *>(this)->value(); } };
template <class T> struct Holder { T held; explicit Holder(T v) : held(v) {} T get() const { return held; } };
struct Both : Holder<int>, Holder<const char *>, Crtp<Both> {
  Both() : Holder<int>(21), Holder<const char *>("text") {}
  int value() const { return Holder<int>::get(); }
};
struct L { int x = 1; void show() { printf("L %d\n", x); } int over(int) { return 1; } };
struct R { int x = 2; void show() { printf("R %d\n", x); } int over(double) { return 2; } };
struct LR : L, R { void show() { L::show(); R::show(); } int sum() { return L::x + R::x; } };
struct Left : L { long left = 3; };
struct Right : L { long right = 4; };
struct Twice : Left, Right { };
int use(const Named &n) { return (int)n.label.size(); }
int cpp_test_entry() {
  std::unique_ptr<Shape> shape(new Square(3, "three"));
  printf("%s %d\n", shape->name(), int(shape->area()));
  Square s(4, "four");
  Named *named = &s;
  printf("%s %d %d %d %d\n", named->describe().c_str(), use(s), s.tick(), s.tick(), 7);
  printf("%d\n", static_cast<Square *>(named) == &s);
  delete new Square(1, "heap");
  Named *heap = new Square(2, "second"); delete heap;
  Both both;
  printf("%d %s %d\n", both.twice(), both.Holder<const char *>::get(), both.Holder<int>::get());
  LR lr; lr.show(); printf("%d %d %d\n", lr.L::over(1), lr.R::over(1.5), lr.sum());
  Twice twice; Right &right = twice; Left *left = &twice;
  static_cast<L &>(right).x = 11; static_cast<L *>(left)->x = 5;
  printf("%d %d %d %d\n", right.x, left->x, (int)sizeof(Twice), (int)((char *)&right - (char *)&twice));
  R *none = static_cast<LR *>(nullptr); LR *back = static_cast<LR *>(none);
  printf("%d %d %d\n", none == nullptr, back == nullptr, (R *)&lr == &lr);
  Twice other = twice; other.left = 100; twice = other;
  printf("%ld %d\n", twice.left, static_cast<Right &>(twice).x);
  return recorded();
}
'''),
    ('layout-of-the-reference-compiler', 1804805609, r'''
#include <cstdint>
''' + RECORDER + r'''
struct A { virtual void a() {} int x; };
struct B { virtual void b() {} char c; };
struct NonPod { NonPod() {} int i; char c; };
struct Empty {};
struct Empty2 {};
struct Big { alignas(16) char data[8]; };
struct P { long l; char c; };
struct D1 : A, B { char d; };
struct D2 : NonPod, B { char d; };
struct D3 : Empty, Empty2, P { char d; };
struct D4 : B, NonPod, Big { char d; };
struct D5 : D1, NonPod { char e; };
struct D6 : P, A { char e; };
struct D7 : Empty, NonPod { char e; short s; };
struct D8 : D7, D3 { char f; };
struct V1 : virtual A { char v; };
struct V2 : V1, virtual NonPod { char w; };
struct V3 : virtual V1, V2 { char u; };
struct V4 : NonPod, virtual Empty { char u; };
struct V5 : virtual P, B { int k; };
template <class D, class B> int at() { D object; return int((char *)static_cast<B *>(&object) - (char *)&object); }
#define SIZE(T) printf(#T " %d %d\n", (int)sizeof(T), (int)alignof(T))
int cpp_test_entry() {
  SIZE(D1); SIZE(D2); SIZE(D3); SIZE(D4); SIZE(D5); SIZE(D6); SIZE(D7); SIZE(D8); SIZE(V1); SIZE(V2); SIZE(V4); SIZE(V5);
  printf("%d %d\n", at<D1, A>(), at<D1, B>());
  printf("%d %d\n", at<D2, NonPod>(), at<D2, B>());
  printf("%d %d %d\n", at<D3, Empty>(), at<D3, Empty2>(), at<D3, P>());
  printf("%d %d %d\n", at<D4, B>(), at<D4, NonPod>(), at<D4, Big>());
  printf("%d %d %d\n", at<D5, D1>(), at<D5, NonPod>(), at<D5, B>());
  printf("%d %d\n", at<D6, P>(), at<D6, A>());
  printf("%d %d %d %d\n", at<D8, D7>(), at<D8, D3>(), at<D8, P>(), at<D8, NonPod>());
  printf("%d %d %d\n", at<V1, A>(), at<V2, A>(), at<V2, NonPod>());
  printf("%d %d\n", at<V4, NonPod>(), at<V5, P>());
  return recorded();
}
'''),
    ('virtual-base-is-shared', 1971199036, r'''
''' + RECORDER + r'''
struct V { int v; V(int x = 5) : v(x) { printf("V %d\n", x); } virtual ~V() { printf("~V\n"); } virtual int f() { return v; } virtual int only() { return -v; } };
struct A : virtual V { int a = 1; A() : V(10) { printf("A sees %d\n", v); } ~A() { printf("~A\n"); } int f() override { return a + v; } };
struct B : virtual public V { int b = 2; B() : V(20) { printf("B f=%d\n", f()); } virtual int g() { return b * v; } ~B() { printf("~B %d\n", v); } };
struct C : A, B { int c = 3; C() : V(30) { printf("C\n"); } ~C() { printf("~C\n"); } int only() override { return c * 1000 + v; } };
struct E : C { int e = 4; E() : V(99) {} int f() override { return e * 10000 + v; } };
int cpp_test_entry() {
    { A a; printf("%d\n", a.f()); }
    {
        C c;
        V &v = c; A &a = c; B &b = c;
        printf("%d %d %d %d %d\n", v.f(), a.f(), b.f(), b.g(), v.only());
        printf("%d %d\n", &static_cast<V &>(a) == &static_cast<V &>(b), c.v);
        printf("%d\n", (int)sizeof(C));
    }
    V *p = new E;
    printf("%d %d\n", p->f(), p->only());
    delete p;
    E e; E copy = e; copy.v = 1; e = copy; printf("%d\n", e.v);
    B *nb = nullptr; V *nv = nb; printf("%d\n", nv == nullptr);
  return recorded();
}
'''),
    ('construction-tables-delegation-and-copies', 792764843, r'''
#include <string>
#include <memory>
''' + RECORDER + r'''
struct Log { std::string text; ~Log() { printf("[%s]\n", text.c_str()); } void add(const char *s) { text += s; } };
struct Base { Log log; int state = 0; Base() { log.add("b"); } explicit Base(int s) : state(s) { log.add("B"); } virtual ~Base() { log.add("~b"); } virtual int kind() const { return 0; } int probe() const { return kind(); } };
struct In : virtual Base { int seen; In() : seen(probe()) { log.add("i"); } int kind() const override { return 1; } int read() const { return state; } ~In() { log.add(kind() == 1 ? "~i" : "?"); } };
struct Out : virtual Base { int seen; Out() : seen(probe()) { log.add("o"); } int kind() const override { return 2; } void write(int v) { state = v; } ~Out() { log.add(kind() == 2 ? "~o" : "?"); } };
struct InOut : In, Out { int seen; InOut() : seen(probe()) { log.add("x"); } explicit InOut(int s) : Base(s), seen(probe()) { log.add("X"); } int kind() const override { return 3; } ~InOut() { log.add("~x"); } };
struct File : InOut { std::string name; File(const char *n) : InOut(5), name(n) { log.add("f"); } File() : File("default") { log.add("F"); } int kind() const override { return 4; } ~File() { log.add("~f"); } };
struct Thrower : InOut { explicit Thrower(bool t) : InOut(1) { log.add("t"); if (t) throw 42; } int kind() const override { return 5; } };
template <class C> struct Ios : virtual Base { C fill = C('.'); int kind() const override { return int(sizeof(C)); } };
template <class C> struct IStream : virtual Ios<C> { long count = 0; IStream &get(C &c) { c = this->fill; ++count; return *this; } };
template <class C> struct OStream : virtual Ios<C> { long put = 0; OStream &operator<<(C c) { this->fill = c; ++put; return *this; } virtual std::string str() const { return "none"; } };
template <class C> struct Stream : IStream<C>, OStream<C> { std::string all; std::string str() const override { return std::string("all ") + char(this->fill); } };
int total(const Base &b) { return b.kind() * 10 + b.state; }
int cpp_test_entry() {
  { In in; printf("%d %d %d\n", in.seen, in.kind(), total(in)); }
  { InOut io(7); printf("%d %d %d %d\n", io.In::seen, io.Out::seen, io.seen, total(io)); io.write(9); printf("%d\n", io.read()); }
  { File f; printf("%d %d %s\n", total(f), f.In::seen, f.name.c_str()); }
  { Base *p = new File("heap"); printf("%d\n", total(*p)); delete p; }
  try { Thrower t(true); } catch (int e) { printf("caught %d\n", e); }
  { Thrower t(false); Out &out = t; out.write(33); printf("%d %d\n", t.read(), total(out)); }
  {
    Stream<char> s; char c;
    s << 'a' << 'b'; s.get(c).get(c);
    OStream<char> &o = s; Ios<char> *ios = &o;
    printf("%c %ld %ld %s %d\n", c, s.count, s.put, o.str().c_str(), ios->probe());
  }
  { std::shared_ptr<Base> one = std::make_shared<In>(), two = std::make_shared<InOut>(4); printf("%d %d\n", total(*one), total(*two)); }
  { InOut a(1), b(2); a.log.add("A"); b = a; InOut c(b); printf("%d %s\n", total(b), c.log.text.c_str()); }
  { InOut *many = new InOut[2]; printf("%d\n", total(many[1])); delete[] many; In array[2]; printf("%d\n", array[1].kind()); }
  return recorded();
}
'''),
    ('thunks-pass-arguments-and-results', 1928625120, r'''
#include <string>
''' + RECORDER + r'''
struct Value { std::string s; int n; };
struct I1 { virtual ~I1() {} virtual Value make(int n, const std::string &t) = 0; virtual I1 *self() { return this; } virtual int three(int a, long b, double c) const = 0; };
struct I2 { int pad = 6; virtual ~I2() { printf("~I2\n"); } virtual Value make(int n, const std::string &t) = 0; virtual int three(int a, long b, double c) const { return a; } virtual void nothing() noexcept {} virtual int &ref() { return pad; } virtual unsigned char small() { return 200; } virtual float real() { return 1.5f; } };
struct Impl : I1, I2 {
  int own = 40; std::string tag = "t";
  Value make(int n, const std::string &t) override { return Value{tag + t, n + own}; }
  Impl *self() override { return this; }
  int three(int a, long b, double c) const override { return a + int(b) + int(c) + own; }
  void nothing() noexcept override { own++; }
  int &ref() override { return own; }
  unsigned char small() override { return static_cast<unsigned char>(own); }
  float real() override { return own / 2.0f; }
  ~Impl() override { printf("~Impl %s\n", tag.c_str()); }
};
struct Deep : Impl, virtual I2 { int three(int a, long b, double c) const override { return -Impl::three(a, b, c); } Value make(int n, const std::string &t) override { return Impl::make(n * 2, t); } void nothing() noexcept override { own += 100; } int &ref() override { return own; } unsigned char small() override { return 1; } float real() override { return 0; } };
int cpp_test_entry() {
  Impl impl; I2 &second = impl; I1 &first = impl;
  Value v = second.make(2, "x"); printf("%s %d\n", v.s.c_str(), v.n);
  Value w = first.make(3, "y"); printf("%s %d\n", w.s.c_str(), w.n);
  printf("%d %d\n", second.three(1, 2, 3.5), first.three(4, 5, 6));
  second.nothing(); second.ref() += 2; printf("%d %d %f\n", impl.own, second.small(), second.real());
  printf("%d\n", first.self() == &first);
  I2 *heap = new Impl; heap->nothing(); delete heap;
  return recorded();
}
'''),
)
INVALID = (
    'struct A{int x;};struct L:A{};struct R:A{};struct D:L,R{};int f(D&d){return d.x;}',
    'struct A{int x;};struct L:A{};struct R:A{};struct D:L,R{};A*f(D*d){return d;}',
    'struct L{int x;};struct R{int x;};struct D:L,R{};int f(D&d){return d.x;}',
    'struct L{void f(int){}};struct R{void f(double){}};struct D:L,R{};void g(D&d){d.f(1);}',
    'struct A{};struct D:A,A{};',
    'struct A{};struct D:virtual virtual A{};',
    'struct V{virtual~V(){}};struct D:virtual V{};D*f(V*v){return static_cast<D*>(v);}',
    'struct V{virtual~V(){}};struct D:virtual V{};D*f(V*v){return (D*)v;}',
    'struct V{virtual void f(){}};struct L:virtual V{void f()override{}};struct R:virtual V{void f()override{}};struct D:L,R{};D d;',
    'struct A{virtual void f()=0;};struct B{virtual void g()=0;};struct D:A,B{void f()override{}};int main(){D d;}',
    'struct A{};struct B{};struct D:A,private B{};B*f(D*d){return d;}',
    'struct V{V(int){}};struct L:virtual V{L():V(1){}};struct D:L{D(){}};D d;',
    'struct A{A(int){}};struct B:A{B():A(1){}};struct D:B{D():A(2){}};D d;',
    'struct A{A(int){}};struct M:virtual A{M():A(1){}};struct D:A,M{D():A(2){}};D d;',
)
GAPS = (
    ('struct A{};struct B:A{};struct C:A{};struct D:B,C{int x;};', 'cpp.unsupported.base-classes'),
    ('struct A{int a;virtual~A(){}};struct B{int b;virtual~B(){}};struct D:A,B{};struct X{virtual B*f(){return 0;}};struct Y:X{D*f()override{return 0;}};', 'cpp.unsupported.virtual-functions'),
    ('struct A{A(int){}};struct B{B(long){}};struct D:A,B{using A::A;using B::B;};', 'cpp.unsupported.base-classes'),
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
