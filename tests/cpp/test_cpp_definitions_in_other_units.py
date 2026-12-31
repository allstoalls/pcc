"""Programs of two units, where one unit has the definitions that the other only declares.

N4659 [temp]/6, [temp.explicit], [temp.expl.spec]/14 and [basic.start.dynamic]. A
function template without a definition and a declared specialization are
external references. An external `thread_local` object with dynamic
initialization is used through the wrapper function of the Itanium C++ ABI.
"""
import pytest

from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

SPECIALIZED = '''
extern int seen;
void note(long v);
struct Q { int v; ~Q(); };
template <class T> struct A {
  A(); A(T, Q); ~A(); int f(T) const; static int s(); operator int(); A &operator=(const A &); Q q(); int n;
};
template <class T> A<T>::A() { n = 1; }
template <class T> int A<T>::f(T) const { return 2; }
template <> A<int>::A();
template <> A<int>::A(int, Q);
template <> A<int>::~A();
template <> int A<int>::f(int) const;
template <> int A<int>::s();
template <> A<int>::operator int();
template <> A<int> &A<int>::operator=(const A<int> &);
template <> Q A<int>::q();
'''
PROGRAMS = (
    ('explicit-instantiations', '''
template <class T> T twice(T v);
template <class T> struct Big { T a, b, c; };
template <class T> Big<T> make(T v, const Big<T> &o);
namespace n { template <class T, int N> int size(T (&a)[N]); }
int cpp_test_entry() {
  int a[3];
  Big<long> b = make(5L, Big<long>{1, 2, 3});
  int (*p)(int) = twice;
  return twice(4) + 100 * (int)b.c + 10000 * n::size(a) + 1000000 * p(7);
}
''', '''
template <class T> T twice(T v) { return v + v; }
template <class T> struct Big { T a, b, c; };
template <class T> Big<T> make(T v, const Big<T> &o) { return {v, v, v + o.c}; }
namespace n {
template <class T, int N> int size(T (&a)[N]) { return N * 10; }
template int size(int (&)[3]);
}
template int twice(int);
template Big<long> make(long, const Big<long> &);
'''),
    ('specialized-members', SPECIALIZED + '''
static void run() {
  A<int> a;
  A<int> b(3, Q{4});
  note(a.f(5));
  note(b.n);
  a = b;
  Q q = a.q();
  note(a.s());
  note((int)a);
  note(a.n);
  note(q.v);
}
int cpp_test_entry() { run(); return seen; }
''', SPECIALIZED + '''
int seen = 0;
void note(long v) { seen = (seen * 31 + (int)v) % 1000003; }
Q::~Q() { note(v); }
template <> A<int>::A() : n(10) {}
template <> A<int>::A(int i, Q q) : n(i * q.v) {}
template <> A<int>::~A() { note(n); }
template <> int A<int>::f(int i) const { return n + i; }
template <> int A<int>::s() { return 77; }
template <> A<int>::operator int() { return n * 2; }
template <> A<int> &A<int>::operator=(const A<int> &o) { n = o.n + 1; return *this; }
template <> Q A<int>::q() { return Q{n * 3}; }
'''),
    ('thread-local-objects', '''
extern thread_local int shared;
extern thread_local const int fixed;
extern __thread int raw;
extern thread_local int zero;
struct H { static thread_local int *p; };
int cpp_test_entry() {
  shared += 1;
  int c = fixed;
  raw += 2;
  return shared + 100 * c + 10000 * raw + 1000000 * *H::p + zero;
}
''', '''
int make() { return 41; }
extern thread_local int shared;
extern thread_local const int fixed;
struct H { static thread_local int *p; };
thread_local int shared = make();
thread_local const int fixed = make() + 2;
__thread int raw = 5;
static int cell = 77;
thread_local int *H::p = &cell;
thread_local int zero;
'''),
)
EXPECTED = {'explicit-instantiations': 14300808, 'specialized-members': 68248, 'thread-local-objects': 77074342}


def units(name, first, second):
    return (('first.cpp', first), ('second.cpp', second))


@pytest.mark.parametrize('program', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_units_compile_to_stable_linux_artifacts(owned_only, program):
    artifact = compile_host_cpp(units(*program), owned_support_assembly=(TRAPPING_LIBRARY,))
    assert artifact == compile_host_cpp(units(*program), owned_support_assembly=(TRAPPING_LIBRARY,))


@pytest.mark.parametrize('program', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_units_run_natively_with_owned_compile_assemble_and_link(program, tmp_path, monkeypatch):
    # The linker may meet the units in either order.
    for linked in (units(*program), units(*program)[::-1]):
        assert run_owned_cpp(linked, tmp_path, monkeypatch) == EXPECTED[program[0]]


@pytest.mark.parametrize('program', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_returns_the_same_value(program, tmp_path):
    assert run_reference_cpp(units(*program), tmp_path) == EXPECTED[program[0]]
