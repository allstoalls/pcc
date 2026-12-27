"""One inline function defined by several linked units ([basic.def.odr]/6).

Every unit emits a weak body. The linker binds the name to one of them and
keeps the others without a name. A body that calls a function has a stack map,
and the maps of the unnamed bodies need identities of their own.

A unit that makes no object of a polymorphic class needs none of its virtual
functions, so it does not refer to them.
"""
import pytest

from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)

SHARED = r'''
extern int calls;
int step(int value);
inline int twice(int value) { return step(value) + step(value); }
extern "C" inline int count_units() { static int count; return ++count; }
struct Counter {
    int total;
    inline int add(int value) { total += twice(value); return total; }
};
'''
UNITS = (
    ('first.cpp', SHARED + r'''
typedef int (*Function)(int);
Function first_address() { return twice; }
int first(int value) { count_units(); Counter c = {1}; return c.add(value) * 3 + twice(value); }
'''),
    ('second.cpp', SHARED + r'''
typedef int (*Function)(int);
Function second_address() { return twice; }
int second(int value) { count_units(); Counter c = {2}; return c.add(value) * 5 + twice(value); }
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
    return same && count_units() == 3 ? result * 100 + calls : -1;
}
'''),
)
# first(3) is 43, second(4) is 128 and step() ran eight times.
EXPECTED = 442808
DECLARED = r'''
struct Declared { virtual int f(); virtual ~Declared(); int a; };
struct Defined { virtual int f() { return 40; } int g() { return 1; } };
struct Derived : Declared { int f() override; };
int cpp_test_entry() {
    Defined object;
    Defined &use = object;
    return use.f() + (sizeof(Declared) == 16) + (sizeof(Derived) == 16);
}
'''


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_units_share_one_inline_function(tmp_path, monkeypatch):
    assert run_owned_cpp(UNITS, tmp_path, monkeypatch) == EXPECTED


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_returns_the_same_value(tmp_path):
    assert run_reference_cpp(UNITS, tmp_path) == EXPECTED


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_a_class_without_objects_needs_no_virtual_functions(tmp_path, monkeypatch):
    assert run_owned_cpp([("declared.cpp", DECLARED)], tmp_path, monkeypatch) == 42


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_the_reference_needs_none_either(tmp_path):
    assert run_reference_cpp([("declared.cpp", DECLARED)], tmp_path) == 42
