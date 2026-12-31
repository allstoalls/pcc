"""Private names in the arguments of explicit specializations and instantiations.

N4659 [temp.expl.spec], [temp.explicit]/12, [class.access].
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import REFERENCE_UNAVAILABLE, reference_rejects

VALID = (
    'class C { typedef int Priv; }; template <class T> const int V = 1; template <> const int V<C::Priv> = '
    '3; int f() { return V<int>; }',
    'class C { typedef int Priv; }; template <class T> struct V {}; template <> struct V<C::Priv> { int a; '
    '}; int f() { return sizeof(V<int>); }',
    'class C { typedef int Priv; }; template <class T> int V() { return 1; } template <> int V<C::Priv>() '
    '{ return 3; } int f() { return V<int>(); }',
    'class C { typedef int Priv; }; template <class T> int V() { return 1; } template int V<C::Priv>(); '
    'int f() { return V<int>(); }',
    'class C { typedef int Priv; }; template <class T> struct V { int a; }; template struct V<C::Priv>; '
    'int f() { return sizeof(V<int>); }',
    'class C { typedef int Priv; }; template <class T> inline constexpr int V = 1; template <> inline '
    'constexpr int V<C::Priv> = 3; static_assert(V<int> == 3);',
    'class C { typedef int Priv; }; template <class T> T V = 1; template <> int V<C::Priv> = 3; int f() { '
    'return V<int>; }',
    'class C { typedef int Priv; }; template <class T> T V = 1; template <> C::Priv V<int> = 3; int f() { '
    'return V<int>; }',
    'class C { typedef int Priv; }; template <class T> T V() { return 1; } template <> C::Priv V<int>() { '
    'return 3; } int f() { return V<int>(); }',
    'class C { typedef int Priv; }; template <class T> T V() { return 1; } template C::Priv V<int>(); int '
    'f() { return V<int>(); }',
    'class C { static const int P = 2; }; template <int N> const int V = 1; template <> const int V<C::P> '
    '= 3; int f() { return V<2>; }',
    'class C { static const int P = 2; }; template <int N> struct V {}; template <> struct V<C::P> { int '
    'a; }; int f() { return sizeof(V<2>); }',
)
INVALID = (
    ('class C { typedef int Priv; }; template <class T> const int V = 1; template <> const int V<char> = '
     'sizeof(C::Priv);',
     'cpp.member-access'),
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


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        parse(source)
    assert caught.value.code == code


@pytest.mark.parametrize('source,code', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, code, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected, message
