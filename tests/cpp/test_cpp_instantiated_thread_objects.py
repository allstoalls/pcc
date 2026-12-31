"""thread_local static data members of class templates, N4659 [temp.static], [basic.start.dynamic]/1, [basic.def.odr]/6.

Each unit that instantiates such a member has its definition, its initialization and the function that a use
calls. The linker keeps one of each, and each thread runs the initialization once.
"""
import pytest

from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

ALONE = r'''
#include <thread>
#include <string>
template <class T> class Current {
 public:
  explicit Current(T *p) : old(current) { current = p; }
  ~Current() { current = old; }
  static T *get() { return current; }
 private:
  T *const old;
  static thread_local T *current;
};
template <class T> thread_local T *Current<T>::current;
int made, gone;
struct Counted { int v; Counted() : v(++made) {} ~Counted() { ++gone; } };
template <class T> struct Slot { static thread_local Counted object; static thread_local std::string name; static thread_local int plain; };
template <class T> thread_local Counted Slot<T>::object;
template <class T> thread_local std::string Slot<T>::name = std::string(sizeof(T), 'x');
template <class T> thread_local int Slot<T>::plain = sizeof(T) + 1;
template <> thread_local int Slot<char>::plain = 9;
int cpp_test_entry() {
  int a = 3, b = 4;
  int r = Current<int>::get() == nullptr;
  { Current<int> one(&a); { Current<int> two(&b); r += *Current<int>::get() * 10; } r += *Current<int>::get() * 100; }
  r += (Current<int>::get() == nullptr) * 1000;
  int inner = 0;
  Slot<int>::object.v += 5;
  std::thread([&] { inner = Slot<int>::object.v + Slot<long>::object.v * 10 + Slot<int>::name.size() * 100; Slot<int>::plain = 0; }).join();
  auto local = [] {};
  return r + inner * 10000 + gone * 10000000 + (Slot<int>::object.v + Slot<int>::plain + Slot<char>::plain) * 1000000 +
         Slot<decltype(local)>::plain * 100000000;
}
'''
SHARED = r'''
extern int made, gone;
struct Counted { int v; Counted() : v(++made) {} ~Counted() { ++gone; } };
template <class T> struct Context {
  static thread_local T *current;
  static thread_local Counted object;
  static thread_local int size;
  Context(T *p) : old(current) { current = p; }
  ~Context() { current = old; }
  T *old;
};
template <class T> thread_local T *Context<T>::current;
template <class T> thread_local Counted Context<T>::object;
template <class T> thread_local int Context<T>::size = made * 0 + sizeof(T);
'''
UNITS = (
    ('first.cpp', '#include <thread>' + SHARED + r'''
int made, gone;
int step(int);
int cpp_test_entry() {
  int value = 5, r;
  { Context<int> context(&value); r = step(1); }
  Context<int>::object.v += 10;
  Context<int>::size += 2;
  int first = step(0), other = 0;
  std::thread([&] { Context<int>::size += 30; other = step(0); }).join();
  return r + first * 10 + other * 10000 + (made * 10 + gone) * 100000000;
}
'''),
    ('second.cpp', SHARED + r'''
int step(int add) {
  if (Context<int>::current) return *Context<int>::current + add;
  return Context<int>::object.v * 10 + Context<int>::size;
}
'''),
)
PROGRAMS = (
    ('one-unit', (('unit.cpp', ALONE),), 244321341),
    ('two-units', UNITS, 2100541166),
)


def preprocessed(units, target='arm64-apple-darwin'):
    return tuple((name, preprocess_cpp(source, target_triple=target, source_name=name, cpp_args=['-std=c++17']))
                 for name, source in units)


@pytest.mark.parametrize('name,units,expected', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_programs_run_natively_with_owned_compile_assemble_and_link(name, units, expected, tmp_path, monkeypatch):
    assert run_owned_cpp(preprocessed(units), tmp_path, monkeypatch) == expected


@pytest.mark.parametrize('name,units,expected', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_returns_the_same_value(name, units, expected, tmp_path):
    assert run_reference_cpp(units, tmp_path, 'c++17') == expected


@pytest.mark.parametrize('name,units,expected', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, units, expected):
    linux = preprocessed(units, 'x86_64-unknown-linux-gnu')
    artifact = compile_host_cpp(linux, owned_support_assembly=(TRAPPING_LIBRARY,))
    assert artifact == compile_host_cpp(linux, owned_support_assembly=(TRAPPING_LIBRARY,))
