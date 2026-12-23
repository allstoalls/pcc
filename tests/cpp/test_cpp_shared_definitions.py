"""Definitions that several units may contain, and the ones a unit leaves out.

N4659 [basic.def.odr]/6, [dcl.inline]/6, [class.mfct]/1, [temp.inst],
[temp.explicit]. Inline functions, functions defined in a class and implicit
instantiations are weak definitions. A unit that does not call one does not
emit it. An explicit instantiation is always emitted.
"""
import re

import pytest

from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

HEADER = '''
typedef int (*Function)(int);
template <class T> T twice(T a) { return a + a; }
namespace N { template <class T, int K> T scale(T a) { return a * K; } }
inline int plain(int a) { return a + 1; }
struct S {
    int v;
    int get() const { return v; }
    template <class T> int more(T a) const { return v + a; }
    static int three() { return 3; }
};
template <class T> struct Box { T t; T get() const { return t; } static T same(T a) { return a; } };
struct Base { virtual int id() const { return 1; } virtual ~Base() {} };
struct Derived : Base { int id() const override { return 2; } };
'''
TWO_UNITS = (
    ('one.cpp', HEADER + '''
int one(int a) {
    S s{a}; Box<int> b{a}; Derived d; const Base &r = d;
    return twice(a) + N::scale<int, 3>(a) + plain(a) + s.get() + s.more(1.5) + S::three() + b.get()
         + Box<long>::same(a) + r.id();
}
Function address() { return twice<int>; }
'''),
    ('two.cpp', HEADER + '''
int one(int);
Function address();
int cpp_test_entry() {
    S s{4}; Box<int> b{5}; Derived d; const Base &r = d;
    return one(2) + twice(6) + N::scale<int, 3>(1) + plain(7) + s.get() + s.more(2L) + S::three() + b.get()
         + Box<long>::same(8) + r.id() + (address() == twice<int>) * 100;
}
'''),
)
# Nothing defines missing(). Only code that is never emitted names it.
UNUSED = '''
void missing(int);
#define LEVEL 0
template <class T> void print(T a) { missing(a); }
template <class T> void report(const T *a, int n) { if (LEVEL >= 1) print(a[0]); for (int i = 0; i < n; i++) print(a[i]); }
inline void unused() { missing(3); }
static void hidden() { unused(); }
struct S {
    int v;
    S(int a) : v(a) {}
    S(int a, int b) : v(a + b) { missing(v); }
    int get() const { return v; }
    int other() const { missing(v); return 1; }
    static int make() { unused(); return 0; }
};
template <class T> struct Box { T t; T get() const { return t; } void put(T a) { print(a); t = a; } };
template <class T> int work(T a) {
    int list[2] = {1, 2};
    if (LEVEL >= 2) { print(a); report(list, 2); }
    if (LEVEL == 0) a = a + 1; else print(a);
    return a;
}
int entered(int a) {
    if (a == 1) goto inside;
    if (LEVEL) { inside: return 10; }
    return 20;
}
int cpp_test_entry() {
    S s(5); Box<int> b{6};
    if (LEVEL) { print(1.5); hidden(); }
    if (sizeof(int) == 8) s.other(); else if (LEVEL > 3) S::make(); else s.v++;
    return work(3) + s.get() + b.get() + entered(1) + entered(2);
}
'''
EXPLICIT = '''
template <class T> T twice(T a) { return a + a; }
template <class T> T thrice(T a) { return a + a + a; }
inline int helper(int a) { return a; }
inline int unused(int a) { return a; }
template <> inline long thrice<long>(long a) { return helper(3); }
template <class T> T calls(T a) { return helper(a); }
template int calls<int>(int);
template double twice<double>(double);
int main() { return twice(0); }
'''


def units(sources, target='arm64-apple-darwin'):
    return tuple((name, preprocess_cpp(source, target_triple=target, source_name=name)) for name, source in sources)


PROGRAMS = (
    ('two-units', 178, TWO_UNITS),
    ('unused-definitions', 46, (('unit.cpp', UNUSED),)),
)


def defined(ir):
    return {match[1]: match[0].split() for match in
            re.findall(r'^define ((?:[a-z_]+ )*)\S+ @"?([\w.$]+)"?\(', ir, re.M)}


@pytest.mark.parametrize('name,expected,sources', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, sources):
    linux = units(sources, 'x86_64-unknown-linux-gnu')
    assert compile_host_cpp(linux) == compile_host_cpp(linux)


@pytest.mark.parametrize('name,expected,sources', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_programs_run_natively_with_owned_compile_assemble_and_link(name, expected, sources, tmp_path, monkeypatch):
    assert run_owned_cpp(units(sources), tmp_path, monkeypatch) == expected


@pytest.mark.parametrize('name,expected,sources', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_returns_the_same_value(name, expected, sources, tmp_path):
    assert run_reference_cpp(sources, tmp_path) == expected


def test_a_unit_emits_what_it_calls_and_its_explicit_instantiations(owned_only):
    source = units((('unit.cpp', EXPLICIT.replace('main', 'cpp_test_entry')),), 'x86_64-unknown-linux-gnu')
    functions = defined(compile_host_cpp(source).ir[0])
    assert functions == {
        '_Z14cpp_test_entryv': [], '_Z6helperi': ['weak_odr'], '_Z5callsIiET_S0_': ['weak_odr'],
        '_Z5twiceIdET_S0_': ['weak_odr'], '_Z5twiceIiET_S0_': ['weak_odr'],
    }


def test_unused_definitions_add_no_reference(owned_only):
    linux = units((('unit.cpp', UNUSED),), 'x86_64-unknown-linux-gnu')
    ir, = compile_host_cpp(linux).ir
    assert 'call' in ir and not re.search(r'call .*@_Z7missingi\(', ir)
    assert not {'_Z6unusedv', '_ZNK1S5otherEv', '_ZN1S4makeEv', '_ZN1SC1Eii', '_Z5printIiEvT_'} & set(defined(ir))
