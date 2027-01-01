"""Long chains of base classes, N4659 [class.derived], [implimits].

A library derives each specialization of a template from the previous one, as
std::tuple does. Each class of such a chain may ask all of its bases once, so
twice the length costs at most four times the work. The work is the number of
Python calls that the frontend makes, which no load of the machine changes.
"""
import sys

import pytest

from pcc.frontends.cpp import CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from pcc.support.recursion import nested_frames
from tests.cpp.darwin_execution import REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp

CHAINS = {
    'empty': 'template<int N> struct R : R<N - 1> {}; template<> struct R<0> {}; R<%d> r;',
    'members': 'template<int N> struct R : R<N - 1> { int v; }; template<> struct R<0> { int v; }; R<%d> r;',
    'member-of-the-last-base': 'template<int N> struct R : R<N - 1> {}; template<> struct R<0> { int v; }; R<%d> r;',
    'constructors': 'template<int N> struct R : R<N - 1> { R() {} ~R() {} }; template<> struct R<0> { R() {} ~R() {} };'
                    'void f() { R<%d> r; }',
    'two-bases': 'template<int N> struct H { H() {} }; template<int N> struct R : H<N>, R<N - 1> {};'
                 'template<> struct R<0> {}; R<%d> r;',
    'virtual-functions': 'template<int N> struct R : R<N - 1> { int f() override { return N; } };'
                         'template<> struct R<0> { virtual int f() { return 0; } }; void f() { R<%d> r; }',
    'virtual-base-of-the-last-base': 'struct V { int v; }; template<int N> struct R : R<N - 1> { int m; };'
                                     'template<> struct R<0> : virtual V {}; void f() { R<%d> r; }',
    'virtual-functions-and-a-virtual-base': 'struct V { virtual int f() { return 0; } }; template<int N> struct R : R<N - 1> {'
                                            'int m; int f() override { return N; } }; template<> struct R<0> : virtual V {};'
                                            'void f() { R<%d> r; }',
    'one-virtual-base-again': 'struct V { int v; }; template<int N> struct R : R<N - 1>, virtual V { int m; };'
                              'template<> struct R<0> {}; void f() { R<%d> r; }',
    'another-virtual-base-each': 'template<int N> struct H { int h; }; template<int N> struct R : R<N - 1>, virtual H<N> {};'
                                 'template<> struct R<0> {}; void f() { R<%d> r; }',
    'virtual-bases-of-a-named-class': 'template<int N> struct R : virtual R<N - 1> { int m; }; template<> struct R<0> {};'
                                      'int f() { return sizeof(R<%d>); }',
}
# A complete object has a table for each pair of these classes, and in it the offset of each base.
VIRTUAL = 'template<int N> struct R : virtual R<N - 1> { int m; }; template<> struct R<0> { int v; }; void f() { R<%d> r; }'

# Every class is a field of the next one in C and in LLVM IR, and `{}` initializes the members of each base.
PROGRAM = '''
template<int N> struct R : R<N - 1> {}; template<> struct R<0> { int v; };
struct Empty {}; struct Both : R<200>, Empty { char c; };
template<int N> struct D : D<N - 1> { int v; }; template<> struct D<0> { int v; };
template<int N> struct F : F<N - 1> { int f() override { return N + F<N - 1>::f() % 2; } };
template<> struct F<0> { virtual int f() { return 0; } };
template<int N> struct H { H() { total += N; } static int total; }; template<int N> int H<N>::total = 0;
template<int N> struct T : H<N>, T<N - 1> {}; template<> struct T<0> {};
Both object;
int cpp_test_entry() {
    object.v = 40; object.c = 2; Both copy = object;
    D<200> d{}; d.v = 7; d.D<0>::v = 8;
    F<200> f; F<0> &base = f; T<60> t;
    return copy.v + copy.c + (sizeof(Both) + sizeof(D<200>) + sizeof(T<60>)) * 100
        + d.v * 1000000 + d.D<0>::v * 10000000 + d.D<150>::v + base.f() + H<60>::total;
}
'''
EXPECTED = 87081602


def parse(source, target='arm64-apple-darwin'):
    CppParser(target_triple=target).parse(
        preprocess_cpp(source, target_triple=target, source_name='unit.cpp'), 'unit.cpp')


def calls(source):
    count = 0

    def event(_frame, kind, _argument):
        nonlocal count
        count += kind == 'call'
    previous = sys.getprofile()
    sys.setprofile(event)
    try:
        parse(source)
    finally:
        sys.setprofile(previous)
    return count


@pytest.mark.parametrize('source', CHAINS.values(), ids=CHAINS)
def test_twice_the_length_costs_at_most_four_times_the_calls(source):
    parse(source % 2)  # Import what the frontend loads on demand.
    short, long = calls(source % 40), calls(source % 80)
    assert long <= 4 * short, (short, long)


def test_a_chain_of_virtual_bases_costs_what_its_tables_need():
    parse(VIRTUAL % 2)
    short, long = calls(VIRTUAL % 20), calls(VIRTUAL % 40)
    assert long <= 6 * short, (short, long)


@pytest.mark.parametrize('target', ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu'))
def test_a_chain_of_500_classes_has_its_layout(target):
    """Each question about the complete class asks 500 classes in turn."""
    parse('''
template<int N> struct R : R<N - 1> {}; template<> struct R<0> { int v; };
struct Empty {}; struct Both : R<500>, Empty { char c; };
static_assert(sizeof(R<500>) == 4 && alignof(R<500>) == 4 && sizeof(Both) == 8, "");
Both object; int f() { Both copy = object; return copy.v + copy.c; }
''', target)
    parse('''
template<int N> struct E : E<N - 1> {}; template<> struct E<0> {};
struct Twice : E<500> { E<0> first; E<500> second; };
static_assert(sizeof(E<500>) == 1 && __is_empty(E<500>) && sizeof(Twice) == 3, "");
''', target)


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_objects_with_200_nested_bases_run_natively(tmp_path, monkeypatch):
    with nested_frames(16):  # As CEvaluator does for the backend.
        assert run_owned_cpp((('unit.cpp', PROGRAM),), tmp_path, monkeypatch) == EXPECTED


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_returns_the_same_value(tmp_path):
    assert run_reference_cpp((('unit.cpp', PROGRAM),), tmp_path) == EXPECTED


@pytest.mark.parametrize('target', ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu'))
def test_the_driver_emits_an_object_of_300_nested_bases(target, tmp_path):
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    evaluator = CEvaluator(backend='self', target_triple=target)
    source = CHAINS['member-of-the-last-base'] % 300
    limit = sys.getrecursionlimit()
    compiled = evaluator.compile_translation_units(
        [TranslationUnit('unit.cpp', None, source)], use_system_cpp=False, frontend_opt_level=0, use_compile_cache=False)
    evaluator.emit_compiled_units(compiled, emit_obj=str(tmp_path / 'unit.o'), optimize=False)
    assert (tmp_path / 'unit.o').stat().st_size and sys.getrecursionlimit() == limit
