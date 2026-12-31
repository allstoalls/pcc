"""Variable templates whose arguments have no name in another unit.

N4659 [basic.link]/8, [temp.type]. A closure type is unique, so each unit has its own specialization, also where two
units give their closure types the same internal name.
"""
import pytest

from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp

UNIT = r'''
template <class T> inline constexpr int single = sizeof(T);
template <class T, int N = 1> constexpr int counted = sizeof(T) * N;
template <class T> int changing = sizeof(T) + 1;
template <class T> struct Of { int size = sizeof(T); };
template <class T> inline constexpr Of<T> described{};
template <class T> constexpr const int *named = &single<T>;
template <class... T> constexpr int listed = (0 + ... + static_cast<int>(sizeof(T)));
namespace { struct Hidden { char bytes[SIZE]; }; }

template <class T> int measure(T) {
  const int *volatile first = &single<T>, *volatile second = &counted<T, 2>, *volatile third = &described<T>.size;
  const int *volatile fourth = &listed<T, T, T>;
  changing<T> += 1;
  return *first + *second * 10 + *third * 100 + changing<T> * 1000 + *named<T> * 10000 + *fourth * 100000;
}

int ENTRY() {
  struct { char bytes[SIZE]; } kept{};
  return measure([kept] { return kept.bytes[0]; }) + single<Hidden> + single<Hidden *> + counted<Hidden(*)()>;
}
'''
SECOND = '#define ENTRY second\n#define SIZE 3\n' + UNIT
FIRST = '#define ENTRY first\n#define SIZE 1\n' + UNIT + '''
int second();
int cpp_test_entry() { return second() - first(); }
'''
UNITS = (('first.cpp', FIRST), ('second.cpp', SECOND))


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_each_unit_has_its_own_specialization(tmp_path, monkeypatch):
    units = [(name, preprocess_cpp(source, target_triple='arm64-apple-darwin', source_name=name, cpp_args=['-std=c++17']))
             for name, source in UNITS]
    assert run_owned_cpp(units, tmp_path, monkeypatch) == 622242 + 2


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_the_reference_compiler_agrees(tmp_path):
    assert run_reference_cpp(UNITS, tmp_path) == 622242 + 2
