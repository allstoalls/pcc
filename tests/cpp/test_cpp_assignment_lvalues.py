"""Assignments and prefix increments as lvalues.

N4659 [expr.ass]/1, [expr.pre.incr]/1: the result refers to the left operand.
It can be assigned, incremented, bound to a reference and have its address
taken, and `decltype` of it is an lvalue reference ([dcl.type.simple]/4). C has
no such lvalues, so the operand is evaluated once and then named.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = [
    ('results-are-the-left-operand', 42, '''
int f(){int i=0;return ++(i=1);}
int g(){int x=1;int *p=&x;(*p=2)=3;return x;}
int h(){int x=1;int *p=&x;int *q=&(*p=2);*q+=5;return x;}
static int check(){return f()-2+g()-3+h()-7;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('scalars', 42, '''
static int check(){int x=1;(x=2)=3;(x+=4)=x-1;return x-2;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('declared-types', 42, '''
int x;
using T=decltype(++x);
using U=decltype(x=1);
using V=decltype(x+=1);
static int check(){T r=x;U s=x;V t=x;r=5;s+=1;t+=1;return x-7;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('parenthesized-name', 42, '''
int x;
using T=decltype((x));
static int check(){T r=x;r=5;return x-5;}
int cpp_test_entry() { return 42 + check(); }
'''),
    ('operands-are-evaluated-once', 42, '''
int n=0;
int a[4];
int next(){return n++;}
static int check(){(a[next()]=5)+=2;int&r=(a[next()]=1);r=9;return n*100+a[0]+a[1]-216;}
int cpp_test_entry() { return 42 + check(); }
'''),
]
INVALID = [
    ('int main(){const int x=1;(x=2)=3;return x;}', 'cpp.const-assignment'),
    ('int main(){int x=1;&(x++);return x;}', 'cpp.not-lvalue'),
]
GAPS = [
]


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp')),)


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    assert compile_host_cpp(linux) == compile_host_cpp(linux)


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


@pytest.mark.parametrize('source,code', INVALID + GAPS)
def test_rejected_programs_name_their_diagnostic(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1], 'unit.cpp')
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source, _ in GAPS] + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, message
