"""The tables that a unit has for classes with virtual bases, N4659 [class.mi], [class.cdtor].

The unit that constructs or destroys a complete object defines the array of
tables for it (virtual_tables.py). The linker keeps one copy of an inline
constructor, so this one has to work for the complete objects of every unit,
also if its own unit only constructs base subobjects.
"""
import re

import pytest

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp import CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp

TARGET = 'arm64-apple-darwin'
COMMON = '''
#include <typeinfo>
extern unsigned total; extern int fuse; struct Failure { int value; };
inline void note(long value) { total = total * 31 + (unsigned)value; if (fuse > 0 && --fuse == 0) throw Failure{int(value)}; }
struct V { int v; V(int k = 4) : v(k) { note(v); } virtual int f() { return v; } virtual ~V() { note(-v); } };
struct Inline : virtual V { int a = 2; Inline() { note(f()); } int f() override { return a + v; } ~Inline() { note(f()); } };
struct Outside : virtual V { int b = 3; Outside(); int f() override { return 10 * b + v; } ~Outside(); };
struct Mixed : virtual V { int c; Mixed(int k) : c(k) { note(f()); } Mixed(); Mixed(char) : Mixed() { note(c); } ~Mixed() { note(c); } };
struct Both : Inline, Outside { int d = 5; int f() override { return 100 * d + v; } };
struct Most : virtual Both, Mixed { long e = 6; Most() : V(8), Mixed('c') {} int f() override { return 7; } };
template<int N> struct Row : virtual Row<N - 1> { int r = N; Row() { note(f()); } int f() override { return r * 3 + Row<N - 1>::r; } };
template<> struct Row<0> { int r = 9; virtual int f() { return 1; } virtual ~Row() { note(r); } };
template<class T> void examine(int base) {
    { T object; V &v = object; note(v.f()); note((char *)&v - (char *)&object); note(dynamic_cast<T *>(&v) == &object);
      note(typeid(v) == typeid(T)); T copy(object); note(copy.f()); }
    { V *v = new T; delete v; T *all = new T[2]; note(all[1].f()); delete[] all; }
    try { throw T(); } catch (V &v) { note(v.f() + base); }
    for (int step = 1; step < 20; ++step) { fuse = step; try { T object; fuse = 0; } catch (Failure &f) { note(f.value); } fuse = 0; }
}
int second();
'''
UNITS = (('first.cpp', COMMON + '''
unsigned total; int fuse;
Outside::Outside() { note(f()); }
Outside::~Outside() { note(f()); }
Mixed::Mixed() : Mixed(11) { note(c); }
int cpp_test_entry() {
    examine<Most>(1); examine<Outside>(2);
    { Row<8> row; Row<0> &last = row; note(last.f()); note(static_cast<Row<3> &>(row).f()); note(dynamic_cast<Row<5> *>(&last)->r); }
    return second();
}
'''), ('second.cpp', COMMON + '''
int second() {
    examine<Both>(3); examine<Inline>(4); { Mixed one('x'); note(one.f()); Mixed two(5); V &v = two; note(v.f()); }
    { Row<6> row; Row<0> *last = new Row<4>; note(last->f()); delete last; note(static_cast<Row<2> &>(row).f()); }
    return (int)(total & 0x7fffffff);
}
'''))
EXPECTED = 1963670899


def owned(units, target=TARGET):
    return tuple((name, preprocess_cpp(source, target_triple=target, source_name=name)) for name, source in units)


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize('order', (1, -1), ids=('first-copy-of-the-bases', 'first-copy-of-complete-objects'))
def test_either_copy_of_an_inline_constructor_makes_complete_objects(order, tmp_path, monkeypatch):
    assert run_owned_cpp(owned(UNITS)[::order], tmp_path, monkeypatch) == EXPECTED


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_returns_the_same_value(tmp_path):
    assert run_reference_cpp(UNITS, tmp_path) == EXPECTED


def tables(source, target=TARGET):
    """(the sizes of the records of tables, the names of the defined arrays, the unit) of a program."""
    unit = CppParser(target_triple=target).parse(preprocess_cpp(source, target_triple=target, source_name='unit.cpp'), 'unit.cpp')
    defined = {item.name: len(item.init.exprs) for item in unit.ext
               if isinstance(item, c_ast.Decl) and (item.name or '').startswith('__pcc_cpp_vtable_object_') and item.init}
    return [size for name, size in defined.items() if not name.endswith('_array')], [
        name for name in defined if name.endswith('_array')], unit


CHAIN = '''struct V { int v; }; template<int N> struct R : R<N - 1> { int m; %s }; template<> struct R<0> : virtual V {};
%s { R<20> r; %s }'''


@pytest.mark.parametrize('members,rest', (('', ''), ('R() {} ~R() {}', '')), ids=('implicit', 'in-class'))
def test_only_the_complete_object_has_an_array(members, rest):
    sizes, arrays, _unit = tables(CHAIN % (members, 'void f()', rest))
    # One table for each class of the chain while it is constructed: an offset, the top, the type and no function.
    assert len(arrays) == 1 and sizes == [21 * 4]


def test_a_class_that_is_only_named_has_no_tables():
    sizes, arrays, _unit = tables('struct V { int v; }; template<int N> struct R : virtual R<N - 1> { int m; };'
                                  'template<> struct R<0> : virtual V {}; int f() { return sizeof(R<9>); }')
    assert not sizes and not arrays


def test_equal_tables_exist_once():
    """Each virtual destructor is an entry that destroys a complete object, so every class has an array."""
    sizes, arrays, _unit = tables('struct V { virtual ~V() {} }; template<int N> struct R : virtual R<N - 1> {};'
                                  'template<> struct R<0> : virtual V {}; void f() { R<5> r; }')
    assert len(arrays) == 6
    # V has one table. R<k> has one for itself and for each of its k + 1 virtual bases: their offsets and four other words.
    assert sum(sizes) == 4 + sum(4 * (k + 2) + sum(range(1, k + 2)) for k in range(6))


@pytest.mark.parametrize('target', ('x86_64-pc-windows-msvc', 'x86_64-unknown-linux-gnu'))
def test_each_word_of_a_table_has_eight_bytes(target):
    """`long` has four on Windows, where the words behind the table pointer were not those that the code reads."""
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    source = ('struct V { int v; virtual ~V() {} }; struct A : virtual V { int a; }; struct B : virtual V { int b; };'
              'struct C : A, B { int c; }; int f(C *c) { return c->v; } int g() { C c; return f(&c); }')
    evaluator = CEvaluator(backend='self', target_triple=target)
    ir = str(evaluator.compile_translation_units([TranslationUnit('unit.cpp', None, source)], use_system_cpp=False,
                                                 frontend_opt_level=0, use_compile_cache=False)[0][1])
    records = [line for line in ir.splitlines() if re.match(r'@\S*vtable_object_\S*(?<!_array) = ', line)]
    assert records and all(re.search(r'global \[\d+ x i64\]', line) for line in records)
    body = ir[ir.index('@_Z1fP1C'):].split('\n}', 1)[0]
    assert re.search(r'getelementptr (inbounds )?i64, ptr', body) and 'load i64' in body
