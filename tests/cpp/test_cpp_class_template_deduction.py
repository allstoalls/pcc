"""Class template arguments that an initializer gives.

N4659 [over.match.class.deduct], [temp.deduct.guide], [dcl.type.class.deduct].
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
    ('initializers', 276433522, r'''
''' + RECORDER + r'''
template <class T> struct Kind { static constexpr int id = 0; };
template <> struct Kind<int> { static constexpr int id = 1; };
template <> struct Kind<long> { static constexpr int id = 2; };
template <> struct Kind<char> { static constexpr int id = 3; };
template <> struct Kind<short> { static constexpr int id = 4; };
namespace box {
template <class T> struct Box {
  using item = T;
  T value;
  Box(const item &v) : value(v) {}
  Box(const T *p, int n) : value(p[n]) {}
  template <class U> Box(U a, T b, char) : value(b + a) {}
};
template <class T, int N> Box(const T (&)[N]) -> Box<const T *>;
Box(bool) -> Box<long>;
}
template <class T> int kind(const box::Box<T> &) { return Kind<T>::id; }

struct Mutex {
  int held = 0, taken = 0;
  void lock() { ++held, ++taken; }
  void unlock() { --held; }
};
template <class M> class Guard {
public:
  using mutex_type = M;
  explicit Guard(mutex_type &m) : owner(m) { owner.lock(); }
  ~Guard() { owner.unlock(); }
  Guard(const Guard &) = delete;

private:
  mutex_type &owner;
};
template <class... T> struct Count {
  static constexpr int size = sizeof...(T);
  Count(const T &...) {}
};
template <class T = short, int N = 3> struct Sized;
template <class T, int N> struct Sized {
  T first;
  Sized() : first(N) {}
  Sized(T v) : first(v) {}
};
template <class A, class B> struct Pair { A a; B b; };
template <class A, class B> Pair(A, B) -> Pair<A, B>;
struct Flag {
  template <class T> int read(T value) {
    box::Box held(value);
    return kind(held);
  }
};

template <class T> int twice(T value) {
  using namespace box;
  Box a(value);
  Box b = a;
  return kind(a) * 10 + kind(b) + sizeof(Box{value}.value);
}
template <class T> struct Holder {
  T item;
  Mutex mutex;
  int read() {
    Guard g(mutex);
    return mutex.held * 100 + int(item);
  }
  int again();
};
template <class T> int Holder<T>::again() {
  const Guard g{mutex};
  return mutex.held * 1000 + mutex.taken;
}
int made(box::Box<int> b) { return b.value; }

int cpp_test_entry() {
  using box::Box;
  int n = 4;
  long numbers[] = {7, 8, 9};
  short s = 6;
  Box a(n), b(5);
  const Box c{s};
  Box d(numbers, 2), e(1, 2L, 'x');
  Box f(a), g{a}, h = Box(8);
  printf("%d %d %d %d %d\n", kind(a), kind(b), kind(c), kind(d), kind(e));
  printf("%d %d %d %ld %ld %d\n", kind(f), kind(g), h.value, d.value, e.value, c.value);
  Box list(numbers);
  Box flag(true);
  printf("%ld %d %ld\n", list.value[1], kind(flag), flag.value);
  box::Box named = box::Box('q');
  printf("%c %d %d\n", named.value, made(Box(3)), made(Box{n}));
  Mutex m;
  {
    Guard first(m);
    Guard second{m};
    printf("%d %d\n", m.held, m.taken);
  }
  printf("%d %d\n", m.held, m.taken);
  Count none;
  Count three(1, 'c', 2L);
  printf("%d %d\n", none.size, three.size);
  Sized plain;
  Sized given(2.5);
  Sized empty{};
  printf("%d %d %d %d\n", plain.first, int(sizeof plain), int(given.first * 2), empty.first);
  Pair p{1, 'z'}, q = {2, 'y'};
  printf("%d %c %d %c %d\n", p.a, p.b, q.a, q.b, int(sizeof(Pair{1L, 2L})));
  Box<int> *made_here = new Box(12);
  printf("%d\n", made_here->value);
  delete made_here;
  int sum = 0;
  for (Box left(3); left.value; --left.value) sum += left.value;
  printf("%d %d %d %d\n", sum, twice(1), twice('a'), twice(2L));
  Holder<short> holder{5, {}};
  printf("%d %d %d\n", holder.read(), holder.again(), holder.mutex.held);
  Flag reader;
  auto closure = [](short v) { Box inner(v); return kind(inner); };
  printf("%d %d\n", reader.read(3L), closure(2));
  return recorded();
}
'''),
)
INVALID = (
    'template<class T> struct A { T v; A(T x) : v(x) {} }; int f() { A a(3), b(4L); return a.v; }',
    'template<class T> struct A { T v; A(T x) : v(x) {} }; int f() { A a; return a.v; }',
    'template<class T> struct A { T v; A(T x) : v(x) {} }; int f() { A a(3, 4); return a.v; }',
    'template<class T> struct A { T v; A(T x) : v(x) {} }; struct S { A a = 3; };',
    'template<class T> struct A { T v; A(T x) : v(x) {} }; int g(A a) { return a.v; }',
    'template<class T> struct A { T v; A(T x) : v(x) {} }; A g() { return A<int>(3); }',
    'template<class T> struct A { T v; A(T x) : v(x) {} }; template<class T> A(T) -> A<T>; template<class T> A(T) -> A<T>;',
    'template<class T> struct A { T v; A(T x) : v(x) {} }; template<class T> struct B { }; template<class T> A(T) -> B<T>;',
    'template<class T> struct A { explicit A(T) {} }; int f() { A a = 3; return 0; }',
    'template<class T> struct A { A(T, T) {} }; int f() { A a(3, 4L); return 0; }',
    'template<class T> struct A { A(int) {} }; int f() { A a(3); return 0; }',
    'template<class T> class A { A(T) {} }; int f() { A a(3); return 0; }',
    'template<class T> struct A { long n; A(T x) : n(1) {} }; template<class T> A(T) -> A<T *>; int f() { return 0; } bool g(int *p) { A a(p); return sizeof a; }',
)
GAPS = (
    ('template<class T> struct A { T v; A(T x) : v(x) {} }; int f() { static A a(3); return a.v; }', 'cpp.unsupported.class-templates'),
    ('template<class T> struct A { T v; A(T x) : v(x) {} }; A a(3);', 'cpp.unsupported.class-templates'),
    ('template<class T> struct P { T a; }; int f() { P p{1}; return p.a; }', 'cpp.unsupported.class-template-deduction'),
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
