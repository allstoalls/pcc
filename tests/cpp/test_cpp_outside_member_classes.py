"""Member classes of a class template that are defined after it.

N4659 [temp.mem.class], [temp.inst]/2: `template <class T> struct A<T>::B { ... };`.
A specialization reads the definition where a use needs the complete member
class. What is wrong in it for unused arguments is no error. The expected
values come from the reference compiler.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('containers', 83816162, r'''
template <typename Value> class Sparse {
 public:
  class Item;
  struct Late;
  typedef Item *iterator;
  Item *at(int i) { return items + i; }
  void set(int i, Value v);
  int less(const Item &a, const Item &b);
  static int size();
  Item *items;
};
template <typename Value> class Sparse<Value>::Item {
 public:
  int index() const { return index_; }
  Value value() const { return value_; }
 private:
  friend class Sparse;
  int index_;
  Value value_;
};
template <class T> struct Sparse<T>::Late { T first; int second; };
template <typename Value> int Sparse<Value>::size() { return sizeof(Item); }
template <typename Value> void Sparse<Value>::set(int i, Value v) { items[i].index_ = i; items[i].value_ = v; }
template <typename Value> int Sparse<Value>::less(const Item &a, const Item &b) { return a.index_ < b.index_; }
int cpp_test_entry() {
  Sparse<double>::Item space[4];
  Sparse<double> s;
  s.items = space;
  s.set(1, 2.5); s.set(2, 4);
  Sparse<double>::iterator it = s.at(2);
  Sparse<char>::Late late = {'a', 3};
  return it->index() + int(it->value() + s.at(1)->value()) * 10 + s.less(*s.at(1), *it) * 100 + Sparse<double>::size() * 1000
    + Sparse<char>::size() * 100000 + late.second * 1000000 + sizeof late * 10000000;
}
'''),
    ('members-bases-and-friends', 69222566, r'''
#include <cstddef>
namespace lib {
template <class T, int N = 2> class Pool {
 public:
  struct Node;
  class Cursor;
  struct Unused;
  union Cell;
  Pool() : head(nullptr), count(0) {}
  ~Pool();
  void add(T value);
  Cursor begin();
  static int width();
  Node *head;
  int count;
};
struct Late { int extra; Late(int e = 40) : extra(e) {} };
extern int live;
int helper(int v) { return v * 3; }
template <class T, int N> struct Pool<T, N>::Node : Late {
  T value;
  Node *next = nullptr;
  int seen = N + 1;
  enum Kind { Leaf = N, Root };
  struct Inner { T first; int second() const { return helper(int(first)); } };
  Inner inner;
  Node(T v, Node *n) : value(v), next(n) { inner.first = v; ++live; }
  ~Node() { --live; }
  template <class U> U as() const { return U(value) + U(helper(1)); }
  friend int peek(const Node &node) { return int(node.value) + 100; }
  Pool<T, N> *owner() { return nullptr; }
  T list[N];
};
template <class T, int N> class Pool<T, N>::Cursor {
  Node *at;
  Pool *whole = nullptr;
  friend class Pool;
  explicit Cursor(Node *n) : at(n) {}
 public:
  T &operator*() const { return at->value; }
  Cursor &operator++() { at = at->next; return *this; }
  bool operator!=(const Cursor &other) const { return at != other.at; }
};
template <class T, int N> struct Pool<T, N>::Unused { typename T::missing field; };
template <class T, int N> union Pool<T, N>::Cell { T value; char bytes[sizeof(T) * N]; };
template <class T, int N> Pool<T, N>::~Pool() { while (head) { Node *n = head->next; delete head; head = n; } }
template <class T, int N> void Pool<T, N>::add(T value) { head = new Node(value, head); ++count; }
template <class T, int N> typename Pool<T, N>::Cursor Pool<T, N>::begin() { return Cursor(head); }
template <class T, int N> int Pool<T, N>::width() { return sizeof(Cell); }
int live = 0;
}
template <class T> struct Renamed { struct Part; Part *part; T value; };
template <class Element> struct Renamed<Element>::Part { Element one, two; Element sum() const { return one + two; } };
template <class T> struct Special { struct Part { int v; }; };
template <class T> struct Special<T *> { struct Part; static int size(); };
template <class T> struct Special<T *>::Part { T value[5]; };
template <class T> int Special<T *>::size() { return sizeof(Part); }
template <class T> struct Forced { struct Part; int get(); };
template <class T> struct Forced<T>::Part { T v; int twice() { return v * 2; } };
template <class T> int Forced<T>::get() { Part p = {21}; return p.twice(); }
template struct Forced<int>;
Renamed<short> early;
int cpp_test_entry() {
  Renamed<short>::Part part = {3, 4};
  early.part = &part;
  int r = early.part->sum();
  r += Special<short *>::size() * 10 + sizeof(Special<short>::Part) * 100;
  r += lib::Pool<double, 3>::width() * 1000 + lib::Pool<int>::width() * 7;
  r += Forced<int>().get() * 100000;
  {
    lib::Pool<int, 3> pool;
    pool.add(5); pool.add(6);
    int total = 0;
    lib::Pool<int, 3>::Cursor end = lib::Pool<int, 3>().begin();
    for (lib::Pool<int, 3>::Cursor c = pool.begin(); c != end; ++c) total = total * 10 + *c;
    r += total * 1000000;
    lib::Pool<int, 3>::Node &node = *pool.head;
    r ^= node.seen + node.extra * 3 + node.as<int>() + peek(node) + node.inner.second() + lib::Pool<int, 3>::Node::Root + lib::live * 1000;
  }
  return r + lib::live;
}
'''),
)
INVALID = (
    ('template<class T>struct S{};template<class T>struct S<T>::B{T t;};', 'cpp.no-matching-member'),
    ('template<class T>struct S{int B;};template<class T>struct S<T>::B{T t;};', 'cpp.no-matching-member'),
    ('template<class T>struct S{typedef int B;};template<class T>struct S<T>::B{};', 'cpp.no-matching-member'),
    ('template<class T>struct S{struct B;};template<class T,class U>struct S<T>::B{T t;};', 'cpp.no-matching-member'),
    ('template<class T>struct S{struct B{T t;};};template<class T>struct S<T>::B{T t;};', 'cpp.redefinition'),
    ('template<class T>struct S{struct B;};template<class T>struct S<T>::B{T t;};template<class T>struct S<T>::B{T t;};', 'cpp.redefinition'),
    ('template<class T>struct S{struct B;};template<class T>union S<T>::B{T t;};S<int>::B b;', 'cpp.class-key-mismatch'),
    ('template<class T>struct S;template<class T>struct S<T>::B{T t;};', 'cpp.incomplete-class'),
    ('template<class T>struct S{struct B;};S<int>::B b;template<class T>struct S<T>::B{T t;};', 'cpp.incomplete-class'),
    ('template<class T>struct S{struct B;};template<class T>struct S<T>::B{S<T>::B b;};S<int>::B b;', 'cpp.incomplete-class'),
    ('template<class T>struct S{struct B;};template<class T>struct S<T>::B{typename T::x t;};S<int>::B b;', 'cpp.not-a-namespace'),
    ('template<class T>class S{struct B;};template<class T>struct S<T>::B{T t;};S<int>::B*b;', 'cpp.member-access'),
    ('namespace n{template<class T>struct S{struct B;};}namespace m{template<class T>struct n::S<T>::B{T t;};}', 'cpp.member-definition-namespace'),
    ('template<class T>struct S{struct B;int k;};template<class T>struct S<T>::B{int f(){return k;}};int g(){return S<int>::B().f();}', 'cpp.nonstatic-member-without-object'),
)
GAPS = (
    ('template<class...T>struct S{struct B;};template<class...T>struct S<T...>::B{int t;};', 'cpp.unsupported.class-templates'),
    ('template<class T>struct S{struct B;};template<>struct S<int>::B{int t;};', 'cpp.unsupported.syntax'),
    ('template<class T>struct S{struct B{struct C;};};template<class T>struct S<T>::B::C{T t;};', 'cpp.unsupported.class-templates'),
    ('template<class T>struct S{struct B;};template<class T>struct S<T>::B{T f();};template<class T>T S<T>::B::f(){return 1;}', 'cpp.unsupported.template-id-declarators'),
    ('template<class T>struct S{struct B;};int T;template<class U>struct S<U>::B{U t;int f(){return T;}};', 'cpp.unsupported.class-templates'),
    ('template<class>struct S{struct B;};template<class U>struct S<U>::B{U t;};', 'cpp.unsupported.class-templates'),
    ('template<class T>struct S{template<class U>struct B;};template<class T>template<class U>struct S<T>::B{U t;};', 'cpp.unsupported.templates'),
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp', cpp_args=['-std=c++17'])),)


def parse(source, target='arm64-apple-darwin'):
    return CppParser(target).parse(units(source, target)[0][1])


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.parametrize('target', ['x86_64-unknown-linux-gnu', 'aarch64-unknown-linux-gnu'])
def test_programs_have_a_linux_form(name, expected, source, target):
    assert parse(source, target).ext


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    artifact = compile_host_cpp(linux, owned_support_assembly=(TRAPPING_LIBRARY,))
    assert artifact == compile_host_cpp(linux, owned_support_assembly=(TRAPPING_LIBRARY,))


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
def test_unimplemented_parts_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        parse(source)
    assert caught.value.code == code


def test_a_member_of_the_class_can_have_the_type():
    parse('template<class T>struct S{struct B;B b;};template<class T>struct S<T>::B{T t;};S<int> s;'
          'static_assert(sizeof(s)==4);')


def test_an_unused_definition_is_not_read():
    parse('template<class T>struct S{struct B;};template<class T>struct S<T>::B{typename T::x t;};S<int>::B*b;')
