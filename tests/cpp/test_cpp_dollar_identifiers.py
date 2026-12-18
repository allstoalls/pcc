"""Identifiers that contain `$`, which GCC, Clang and Apple's headers use.

N4659 [lex.name] leaves further identifier characters to the implementation.
Accelerate's headers name the new LAPACK symbols with `$NEWLAPACK`, in macros
and in asm labels.
"""
import pytest

from pcc.frontends.cpp import CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('macros-labels-and-names', 913270, r'''
#define CAT_(a, b) a##b
#define CAT(a, b) CAT_(a, b)
#define SUFFIX $NEW
#define $M 3
#define F($x) ($x + #$x[0])
int CAT(f, SUFFIX)(int x$1) { return x$1; }
extern "C" int CAT(h, SUFFIX)(int x) { return x * 2; }
struct $S { int $a; };
template <class $T> $T $id($T x) { return x; }
namespace $n { int $v = 1; }
#if $M == 3 && defined($M)
int chosen = $M;
#endif
#undef $M
#ifdef $M
#error "still defined"
#endif
#define A$B 5
#define A 7
int cpp_test_entry() {
    $S s = {1};
    int values[] = {f$NEW(2), h$NEW(3), $id(s.$a), $n::$v, chosen, F(1), A$B + A};
    int hash = 0;
    for (int i = 0; i < 7; ++i) hash = hash * 13 % 1000003 + values[i];
    return hash;
}
'''),
)
ADMITTED = (
    '#define CAT_(a,b) a##b\n#define CAT(a,b) CAT_(a,b)\n#define SUF $NEW\nint CAT(f,SUF)(int x$1){return x$1;}\nint g(){return f$NEW(2);}',
    'struct $S{int $a;};\ntemplate<class $T> $T $id($T x){return x;}\nnamespace $n{int $v=1;}\nint g(){$S s={1};return $id(s.$a)+$n::$v;}',
    '#define $M 3\n#if $M==3 && defined($M)\nint g(){return $M;}\n#else\n#error no\n#endif',
    '#define F($x) ($x+#$x[0])\nint g(){return F(1);}',
    '#define CAT(a,b) a##b\nint CAT($,1)=2;int g(){return $1;}',
    'enum $E{$e=2};\nint g(){$E x=$e;switch(x){case $e:goto $l;}\n$l:return 1;}',
)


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


@pytest.mark.parametrize('source', ADMITTED)
def test_dollar_names_are_admitted(source):
    for target in ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu'):
        CppParser(target_triple=target).parse(units(source, target)[0][1])
