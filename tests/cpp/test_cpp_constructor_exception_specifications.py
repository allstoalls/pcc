"""N4659 [except.spec]/1-3,7 and [except.ctor]/3.

A user-provided constructor has no implicit non-throwing promise. A declared
promise belongs to the selected constructor. test_cpp_exceptions.py runs
constructors that throw and functions that terminate.
"""

import struct

import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from tests.cpp.owned_execution import (
    Execution, assert_exact, compile_host_cpp, compile_reference_cpp,
    functions_with_cleanups, run_executable, unit_ir, write_host_executable,
)
from tests.cpp.test_cpp_placement_new import compile_reference_with_new


@pytest.mark.parametrize('specifier,expected', (
    ('', False),
    ('noexcept', True),
    ('noexcept(true)', True),
    ('noexcept((1+2)==3)', True),
    ('noexcept(false)', False),
    ('noexcept(1==2)', False),
    ('throw()', True),
))
def test_user_provided_c1_contract_is_not_implicit(specifier, expected):
    parser = CppParser()
    parser.parse('struct S{S()' + specifier + ';};')
    symbol, = parser.scope.names['S'].dtype.definition.constructors.overloads
    assert symbol.nonthrowing is expected
    assert not symbol.defined


@pytest.mark.parametrize('source,expected', (
    ('struct S{S()noexcept;};S::S()throw(){}', True),
    ('struct S{S()throw();};S::S()noexcept(1){}', True),
    ('struct S{S()noexcept(false);};S::S(){}', False),
    ('struct S{S();};S::S()noexcept(false){}', False),
    ('struct S{S(){} };', False),
    ('struct S{S()noexcept{} };', True),
))
def test_matching_c1_definitions_keep_contract(source, expected):
    parser = CppParser()
    parser.parse(source)
    symbol, = parser.scope.names['S'].dtype.definition.constructors.overloads
    assert symbol.defined
    assert symbol.nonthrowing is expected


@pytest.mark.parametrize('source,code', (
    ('struct S{S()noexcept;};S::S(){}', 'cpp.conflicting-exception-specification'),
    ('struct S{S();};S::S()noexcept{}', 'cpp.conflicting-exception-specification'),
    ('struct S{S()noexcept(false);};S::S()throw(){}', 'cpp.conflicting-exception-specification'),
    ('struct S{S()noexcept(2);};', 'cpp.narrowing-conversion'),
    ('struct S{S()throw(int);};', 'cpp.invalid-exception-specification'),
    ('int n;struct S{S()noexcept(n);};', 'cpp.unsupported.exceptions'),
))
def test_invalid_declarations_are_errors(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser().parse(source)
    assert error.value.code == code


@pytest.mark.parametrize('source', (
    'struct S{S()noexcept{throw 1;}};void f(){S s;}',
    'void unknown();struct S{S()noexcept{unknown();}};void f(){S s;}',
    'void unknown();struct S{S()noexcept;};S::S()noexcept{unknown();}',
    'void unknown();template<class T>struct S{S()noexcept{unknown();}};void f(){S<int>s;}',
), ids=('throw', 'inline', 'outside-the-class', 'template'))
def test_exception_in_a_nonthrowing_constructor_terminates(source):
    # The mark of the call site ends the program; the caller needs no cleanup.
    text = unit_ir(source)
    assert '@llvm.pcc.unwind.site(i32 -1)' in text
    assert functions_with_cleanups(source) == set()


@pytest.mark.parametrize('source,cleanups', (
    # The declared promise covers neither its default argument nor the
    # arguments of a later call in the constructor of the class around it.
    ('int unknown();struct M{M(int n=unknown())noexcept{}~M(){}};'
     'struct O{M first;M second;O():first(1){}~O(){}};', {'_ZN1OC1Ev'}),
    ('int unknown();struct M{M(int)noexcept;~M(){}};'
     'struct O{M first;M second;O():first(1),second(unknown()){}~O(){}};', {'_ZN1OC1Ev'}),
    ('struct M{M()noexcept;M(int);~M(){}};struct O{M m;M n;O():m(1){}~O(){}};', set()),
    ('struct M{M()noexcept;M(int);~M(){}};struct O{M m;M n;O():n(1){}~O(){}};', {'_ZN1OC1Ev'}),
    ('struct M{M()noexcept(false);~M(){}};struct O{M m;M n;O(){}~O(){}};', {'_ZN1OC1Ev'}),
    ('struct M{M();~M(){}};struct O{M m;M n;O(){}~O(){}};', {'_ZN1OC1Ev'}),
    ('struct M{M()noexcept;~M(){}};struct O{M m;M n;O(){}~O(){}};', set()),
))
def test_members_are_destroyed_when_a_later_part_may_throw(source, cleanups):
    assert functions_with_cleanups(source + 'void f(){O o;}') == cleanups


HEADER = ('struct Member{int*out;int n;Member(int*,int)noexcept;~Member();};'
          'struct Owner{Member first;Member last;Owner(int*)noexcept;~Owner();};')
PROVIDER = HEADER + (
    'Member::Member(int*p,int n)noexcept:out(p),n(n){*out=*out*10+n;}'
    'Member::~Member(){*out=*out*10+(n+4);}'
    'Owner::Owner(int*p)throw():last(p,2),first(p,1){*p=*p*10+3;}'
    'Owner::~Owner(){*first.out=*first.out*10+4;}'
)
CALLER = HEADER + 'int cpp_test_entry(){int trace=0;{Owner o(&trace);if(trace!=123)return 1;}return trace==123465?42:2;}'

# Normal C1/D1 order is observed independently on each compiled executable.
PROGRAMS = (
    ('declared-composite-c1-across-tus', (('provider.cpp', PROVIDER), ('caller.cpp', CALLER))),
    ('declared-member-c1-across-tus', (
        ('leaf.cpp', 'struct Member{int*out;int n;Member(int*,int)throw();~Member();};'
         'Member::Member(int*p,int n)noexcept:out(p),n(n){*out=*out*10+n;}'
         'Member::~Member(){*out=*out*10+(n+4);}'),
        ('owner.cpp', 'struct Member{int*out;int n;Member(int*,int)noexcept;~Member();};'
         'struct Owner{Member first;Member last;Owner(int*p):last(p,2),first(p,1){*p=*p*10+3;}~Owner(){*first.out=*first.out*10+4;}};'
         'int cpp_test_entry(){int trace=0;{Owner o(&trace);if(trace!=123)return 1;}return trace==123465?42:2;}'),
    )),
    ('templated-nonthrowing-member-c1', (('template.cpp',
         'template<class T>struct Member{T*out;T n;Member(T*p,T n)noexcept:out(p),n(n){}~Member(){*out+=n;}};'
         'struct Owner{Member<int> m;Owner(int*p)noexcept:m(p,42){}~Owner(){}};'
         'int cpp_test_entry(){int destroyed=0;{Owner o(&destroyed);}return destroyed;}'),)),
    ('selected-overload', (('overload.cpp',
         'int destroyed=0;struct Member{int n;Member(int n)noexcept:n(n){}Member(long n)noexcept(false):n(0){}~Member(){destroyed+=n;}};'
         'struct Owner{Member m;Owner()noexcept:m(42){}~Owner(){}};'
         'int cpp_test_entry(){{Owner o;}return destroyed;}'),)),
)


@pytest.mark.integration
@pytest.mark.parametrize('name,units', PROGRAMS, ids=[case[0] for case in PROGRAMS])
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_c1_contract_programs_match_cpp17(name, units, tmp_path):
    artifact = compile_host_cpp(units)
    binary = tmp_path / 'owned'
    write_host_executable(artifact, binary)
    reference = compile_reference_cpp(units, tmp_path / 'reference', compiler='g++')
    expected = Execution(42, struct.pack('<i', 42), b'')
    assert_exact(run_executable(reference), expected)
    assert_exact(run_executable(binary), expected)


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_reserved_placement_can_call_declared_nonthrowing_c1_across_tus(tmp_path):
    declaration = 'using size_type=unsigned long;void*operator new(size_type,void*)noexcept;'
    units = (
        ('provider.cpp', HEADER + PROVIDER[len(HEADER):]),
        ('caller.cpp', declaration + HEADER +
         'int cpp_test_entry(){long long storage[16];int trace=0;Owner*o=new(storage)Owner(&trace);'
         'if(trace!=123)return 1;o->~Owner();return trace==123465?42:2;}'),
    )
    artifact = compile_host_cpp(units)
    binary = tmp_path / 'owned'
    write_host_executable(artifact, binary)
    reference = compile_reference_with_new(units, tmp_path / 'reference')
    expected = Execution(42, struct.pack('<i', 42), b'')
    assert_exact(run_executable(reference), expected)
    assert_exact(run_executable(binary), expected)
