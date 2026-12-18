"""One inline function defined by several linked units ([basic.def.odr]/6).

Every unit emits a weak body. The linker binds the name to one of them and
keeps the others without a name. A body that calls a function has a stack map,
and the maps of the unnamed bodies need identities of their own.
"""
import pytest

from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)

SHARED = r'''
extern int calls;
int step(int value);
inline int twice(int value) { return step(value) + step(value); }
struct Counter {
    int total;
    inline int add(int value) { total += twice(value); return total; }
};
'''
UNITS = (
    ('first.cpp', SHARED + r'''
typedef int (*Function)(int);
Function first_address() { return twice; }
int first(int value) { Counter c = {1}; return c.add(value) * 3 + twice(value); }
'''),
    ('second.cpp', SHARED + r'''
typedef int (*Function)(int);
Function second_address() { return twice; }
int second(int value) { Counter c = {2}; return c.add(value) * 5 + twice(value); }
'''),
    ('main.cpp', SHARED + r'''
typedef int (*Function)(int);
int calls;
int step(int value) { ++calls; return value + calls; }
Function first_address();
Function second_address();
int first(int);
int second(int);
int cpp_test_entry() {
    int same = first_address() == second_address() && first_address() == (Function)twice;
    int result = first(3);
    result = result * 100 + second(4);
    return same ? result * 100 + calls : -1;
}
'''),
)
# first(3) is 43, second(4) is 128 and step() ran eight times.
EXPECTED = 442808


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_units_share_one_inline_function(tmp_path, monkeypatch):
    assert run_owned_cpp(UNITS, tmp_path, monkeypatch) == EXPECTED


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_returns_the_same_value(tmp_path):
    assert run_reference_cpp(UNITS, tmp_path) == EXPECTED
