"""Valid forms that other test files recorded as unimplemented.

N4659 [dcl.link], [dcl.fct]/6, [class.free], [class.static.data], [expr.cast].
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import REFERENCE_UNAVAILABLE, reference_rejects

VALID = (
    'extern "C" int f(...);',
    'extern "C" int g(...); int f() { return g(1, 2.5); }',
    'using F=void() const;',
    'using F=void() noexcept;',
    'struct S{static void*operator new(unsigned long);};void f(){new S;}',
    'struct S { constexpr int f() const; };',
    'struct S{static int v, w;};',
    'using R=int&;int f(){int n=42;return R(n);}',
    'using Size=decltype(sizeof(0)); void* operator new(Size,void*) noexcept; struct S{S(){}}; void* '
    'operator new(Size,S*&); void f(S*p){new(p) S;}',
    'using Size=decltype(sizeof(0));void* operator new(Size,void*) noexcept;struct S{S(){}};void* operator '
    'new(Size,S*&);void f(S*p,S*q){new(p=q) S;}',
)


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=c++17'])),)


def parse(source):
    return CppParser('arm64-apple-darwin').parse(units(source)[0][1])


def test_valid_forms_are_accepted():
    refused = []
    for source in VALID:
        try:
            parse(source)
        except CppDiagnostic as error:
            refused.append((str(error), source))
    assert not refused


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_accepts_the_same_forms(tmp_path):
    forms = [(str(index) + '.cpp', source) for index, source in enumerate(VALID)]
    rejected, message = reference_rejects(forms, tmp_path)
    assert not rejected, message
