"""Constructor calls before the constructor's out-of-line definition.

N4659 [class.base.init], [except.ctor]/3, [basic.def.odr]/4. TinyXML2 has
`XMLText(XMLDocument* doc) : XMLNode(doc)` in its header and defines
`XMLNode::XMLNode` in tinyxml2.cpp (projects/tinyxml2-11.0.0, Zlib). The
programs below are original.
"""
import pytest

from tests.cpp.darwin_execution import REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp
from tests.cpp.owned_execution import compile_host_cpp, functions_with_cleanups
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    # The XMLNode/XMLText shape: protected explicit base constructor defined
    # after the derived class's inline mem-initializer.
    ('base-defined-after-derived', (('s.cpp',
     'struct P{int v;P():v(0){}~P(){}};'
     'class B{protected:explicit B(int n);~B(){}P p;int v;public:int get()const{return v;}};'
     'class D:public B{public:explicit D(int n):B(n){}~D(){}};'
     'B::B(int n):p(),v(n){}int cpp_test_entry(){D d(42);return d.get();}'),)),
    ('object-constructed-before-definition', (('s.cpp',
     'struct P{int v;P():v(2){}~P(){}};struct S{S(int);~S(){}P p;int v;};'
     'int f(){S s(40);return s.v+s.p.v;}S::S(int n):p(),v(n){}int cpp_test_entry(){return f();}'),)),
    ('out-of-class-derived-before-base', (('s.cpp',
     'struct P{int v;P():v(1){}~P(){}};'
     'class B{protected:B(int n);~B(){}P p;int v;public:int get()const{return v+p.v;}};'
     'class D:public B{public:D();~D(){}};D::D():B(41){}B::B(int n):p(),v(n){}'
     'int cpp_test_entry(){D d;return d.get();}'),)),
)


@pytest.mark.parametrize('name,units', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, units):
    assert compile_host_cpp(units) == compile_host_cpp(units)


@pytest.mark.parametrize('name,units', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_programs_run_natively_with_owned_compile_assemble_and_link(name, units, tmp_path, monkeypatch):
    assert run_owned_cpp(units, tmp_path, monkeypatch) == 42


@pytest.mark.parametrize('name,units', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_returns_the_same_value(name, units, tmp_path):
    assert run_reference_cpp(units, tmp_path) == 42


@pytest.mark.integration
@pytest.mark.parametrize('name,units', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_programs_execute_against_real_cpp17_reference_on_linux(name, units, tmp_path, monkeypatch):
    from tests.cpp.sizeof_execution import execute_row_pair
    execute_row_pair(tmp_path, monkeypatch, units)


@pytest.mark.parametrize('source,cleanups', [
    # Never defined in this unit.
    ('struct P{P(){}~P(){}};struct S{S(int);~S(){}P p;};int f(){S s(1);return 0;}', set()),
    # Defined later, with a call that may throw after the member is complete.
    ('int g();struct P{P(){}~P(){}};struct S{S(int);~S(){}P p;int v;};int f(){S s(1);return s.v;}'
     'S::S(int n):p(),v(g()){}', {'_ZN1SC1Ei'}),
])
def test_construction_before_the_definition_needs_no_body(source, cleanups):
    assert functions_with_cleanups(source) == cleanups
