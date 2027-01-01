"""typeid, dynamic_cast and handlers for any base class, compared with a reference compiler.

N4659 [expr.typeid], [expr.dynamic.cast], [type.info], [except.handle]/3.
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
    ('type-index', 42, r'''
#include <typeindex>
#include <array>
#include <unordered_map>
#include <cstring>
struct Base { virtual ~Base() {} };
struct Derived : Base {};
template<class... T> struct Sig {
  static constexpr std::array<const std::type_info *, sizeof...(T) + 1> types() {
    return {{&typeid(T)..., nullptr}};
  }
  static constexpr auto rows = types();
};
int cpp_test_entry() {
  Derived d;
  Base &b = d;
  auto &rows = Sig<Base, Derived, const Derived>::rows;
  if (rows[0] != &typeid(Base) || *rows[1] != typeid(b) || rows[1] != rows[2] || rows[3]) return 8;
  std::type_index first = typeid(b);
  std::type_index second(typeid(Base));
  std::type_index copy = second;
  copy = first;
  if (copy != first || !(first == typeid(const Derived)) || first == second) return 1;
  if ((first < second) != typeid(Derived).before(typeid(Base))) return 2;
  if ((first > second) != (second < first) || (first <= second) == (first > second)) return 3;
  if (!(first >= copy) || !(first <= copy)) return 4;
#if __cplusplus >= 202002L
  if ((first <=> copy) != 0 || ((first <=> second) < 0) != (first < second)) return 5;
#endif
  if (std::strcmp(first.name(), typeid(Derived).name())) return 6;
  if (std::hash<std::type_index>{}(copy) != typeid(Derived).hash_code()) return 7;
  std::unordered_map<std::type_index, int> by_type;
  by_type[first] = 40;
  by_type[second] = 2;
  return by_type[typeid(Derived)] + by_type[typeid(Base)];
}
'''),
    ('casts-and-type-names', 2076077494, r'''
#include <typeinfo>
#include <string>
''' + RECORDER + r'''
struct A { int a = 1; virtual ~A() {} };
struct B { int b = 2; virtual ~B() {} };
struct V { int v = 3; virtual ~V() {} };
struct C : A, B { int c = 4; };
struct L : virtual V { int l = 5; };
struct R : virtual V { int r = 6; };
struct D : L, R, C { int d = 7; };
struct Hidden : A, private B { B *inner() { return this; } };
struct Two : C { };
struct Other : C { };
struct Many : Two, Other { };
struct Plain { int x; };
template <class T> const char *named() { return typeid(T).name(); }
template <class To, class From> int is(From *p) { return dynamic_cast<To *>(p) != nullptr; }
int cpp_test_entry() {
  C c; B *b = &c;
  printf("%d %d %d\n", dynamic_cast<C *>(b) == &c, dynamic_cast<A *>(b) == &c, dynamic_cast<void *>(b) == &c);
  B plain; printf("%d %d\n", is<C>(&plain), is<A>(&plain));
  D d; V *v = &d; L *l = dynamic_cast<L *>(v); R *r = dynamic_cast<R *>(l); C *cc = dynamic_cast<C *>(r);
  printf("%d %d %d %d\n", l->l, r->r, cc->c, dynamic_cast<D *>(v)->d);
  printf("%d\n", dynamic_cast<const D *>(static_cast<const V *>(v)) == &d);
  Hidden h; A *ha = &h; printf("%d %d %d\n", is<B>(ha), is<Hidden>(ha), is<Hidden>(h.inner()));
  Many m; Two *two = &m; B *mb = two; printf("%d %d %d\n", dynamic_cast<Two *>(mb) == two, dynamic_cast<Other *>(mb) == &m, is<C>(mb));
  A *none = nullptr; printf("%d\n", is<C>(none));
  try { dynamic_cast<C &>(static_cast<A &>(h)); printf("no\n"); } catch (const std::bad_cast &e) { printf("bad_cast\n"); }
  C &again = dynamic_cast<C &>(*b); printf("%d\n", again.c);
  printf("%s %s %s %s\n", typeid(int).name(), named<const std::string &>()[0] ? "s" : "", named<Plain>(), typeid(*b).name());
  printf("%d %d %d\n", typeid(*b) == typeid(C), typeid(b) == typeid(B *), typeid(*v) != typeid(V));
  int calls = 0; Plain p; printf("%s %d\n", typeid((calls++, p)).name(), calls);
  try { printf("%s\n", typeid(*none).name()); } catch (std::bad_typeid &) { printf("bad_typeid\n"); }
  printf("%d %d\n", typeid(int).hash_code() == typeid(const int).hash_code(), typeid(int).before(typeid(int)));
  return recorded();
}
'''),
    ('handlers-find-bases-at-any-address', 1586525979, r'''
#include <stdexcept>
#include <string>
''' + RECORDER + r'''
struct Tag { int t = 8; virtual int tag() const { return t; } virtual ~Tag() {} };
struct Coded { int code; Coded(int c) : code(c) {} virtual ~Coded() { printf("~Coded %d\n", code); } };
struct Failure : std::runtime_error, Coded, virtual Tag { Failure(const char *w, int c) : std::runtime_error(w), Coded(c) {} };
struct Hidden : private Tag, Coded { Hidden() : Coded(3) {} };
struct LTag : Tag {}; struct RTag : Tag {}; struct Twice : LTag, RTag {};
struct S1 : virtual Tag {}; struct S2 : virtual Tag {}; struct Shared : S1, S2 { };
void raise(int k) {
  static Failure still("still", 1);
  switch (k) {
    case 0: throw Failure("zero", 10);
    case 1: throw Hidden();
    case 2: throw Twice();
    case 3: throw Shared();
    case 4: throw &still;
    case 5: throw static_cast<Failure *>(nullptr);
  }
}
int cpp_test_entry() {
  for (int k = 0; k < 6; ++k) {
    try { raise(k); }
    catch (Coded &c) { printf("%d coded %d\n", k, c.code); }
    catch (const Tag &t) { printf("%d tag %d\n", k, t.tag()); }
    catch (Coded *p) { printf("%d pointer %d\n", k, p ? p->code : -1); }
    catch (...) { printf("%d other\n", k); }
  }
  try { try { raise(0); } catch (std::exception &e) { printf("%s\n", e.what()); throw; } }
  catch (Tag &t) { printf("%d\n", t.t); }
  try { raise(4); } catch (const Tag *const &t) { printf("%d\n", t->tag()); }
  try { raise(0); } catch (Coded c) { printf("by value %d\n", c.code); }
  return recorded();
}
'''),
)
INVALID = (
    '#include <typeindex>\nvoid f(){std::type_index empty;}',
    'struct A{};struct B:A{};B*f(A*a){return dynamic_cast<B*>(a);}',
    'struct A{virtual~A(){}};struct B:A{};B*f(const A*a){return dynamic_cast<B*>(a);}',
    'struct A{virtual~A(){}};int*f(A*a){return dynamic_cast<int*>(a);}',
    'struct A{virtual~A(){}};struct B;B*f(A*a){return dynamic_cast<B*>(a);}',
    'struct A{virtual~A(){}};struct B:A{};B&f(A*a){return dynamic_cast<B&>(a);}',
    'const char*f(){return typeid(int).name();}',
    '#include <typeinfo>\nstruct A;const char*f(){return typeid(A).name();}',
    '#include <typeinfo>\nvoid f(){std::type_info copy=typeid(int);}',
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
