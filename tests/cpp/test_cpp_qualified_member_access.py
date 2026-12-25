"""Members named through a derived class: calls, function pointers, `operator=` and their access.

N4659 [class.qual], [class.access.base]/5, [class.protected].
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY
PROGRAMS = (
    ('members-of-base-classes', 1052630478, r'''
''' + RECORDER + r'''
template<class T> struct Base { static int plus(int v) { return v + 1; } int twice(int v) { return 2 * v; } int n = 7; template<class U> static int size(U) { return sizeof(U); } };
template<class T> struct Derived : Base<T> { int all() { return Derived<T>::twice(3) + Derived<T>::n + Derived<T>::plus(2); } };
template<class T> inline int use(T) { return Derived<T>::plus(1) + Derived<T>::size('c'); }
struct Plain { int n = 0; static int plus(int v) { return v + 1; } protected: static int hidden(int v) { return v + 10; } Plain &operator=(const Plain &o) { n = o.n; return *this; } Plain &operator=(int v) { n = v; return *this; } };
struct Child : Plain { int f() { return Child::hidden(1) + Plain::hidden(2) + hidden(3); } Child &operator=(const Child &o) { Plain::operator=(o); return *this; } void set(Child &c, int v) { c.Plain::operator=(v); } };
struct Grand : Child { int g() { return Child::hidden(4) + Grand::plus(5); } };
struct Closed : private Plain { using Plain::plus; };
template<class T, unsigned long N> int pick(T, int (&)[N]) { return N; }
template<class T> int pick(T, int (*f)(int)) { return f(5); }
template<class T> T same(T v) { return v; }
int cpp_test_entry() {
  Derived<int> d; printf("%d %d %d\n", Derived<int>::plus(1), use(1), d.all());
  int (*one)(int) = Derived<int>::plus; int (*two)(int) = Child::plus; int (*three)(int) = &Closed::plus; printf("%d %d %d\n", one(1), two(2), three(3));
  Child c, e; Grand g; e.set(e, 6); c = e; printf("%d %d %d %d\n", c.f(), g.g(), c.n, c.Child::plus(8));
  Closed closed; printf("%d %d %d\n", closed.plus(1), Closed::plus(2), closed.Closed::plus(3));
  int array[3]; printf("%d %d\n", pick(1, array), pick(1, same));
  return recorded();
}
'''),
    ('names-after-a-colon', 1324955860, r'''
''' + RECORDER + r'''
namespace n {
struct Base { int v; Base(int a) : v(a) {} };
int value = 4;
}
struct Base { int v = 3; };
template <class T> struct Held { T v; Held(T a) : v(a) {} };
struct Both : ::n::Base, ::Base {
  int w;
  Both() : ::n::Base(4), ::Base(), w(5) {}
  int sum() { return ::n::Base::v * 100 + ::Base::v * 10 + w; }
};
template <class T> struct Derived : ::Held<T> { Derived(T a) : ::Held<T>(a) {} };
int value = 7;
int calls = 0;
static int one(int a) { return a + 1; }
static int two(int a) { return a + 2; }
static void call() { calls += 2; }
enum Kind { first, second };
static int kind(int x) {
  switch (x) {
    case 1: ::value = 8; return ::value;
    case ::second + 2: return 9;
    default: ::value = 6;
  }
  return ::value;
}
int cpp_test_entry() {
  bool yes = true;
  auto chosen = yes ? ::one : ::two;
  printf("%d %d %d\n", chosen(3), yes ? 1 : ::two(4), yes ? n::value : ::value);
  printf("%d %d\n", yes ? Base{}.v : ::n::Base(6).v, yes ? ::second : ::value);
  printf("%d %d\n", Both().sum(), Derived<int>(6).v);
  int i = 0;
again: ::call();
  if (++i < 3) goto again;
  printf("%d %d %d\n", calls, kind(1), kind(3) * 10 + kind(5));
  int a = 1, b = 2;
  auto captured = [=] { return yes ? a : b; };
  auto referred = [&] { switch (a) { case 1: b += 1; } return yes ? ::value : b; };
  printf("%d %d %d\n", captured(), referred(), b);
  int list[2] = {5, 6}, sum = 0;
  for (int x : ::n::value ? list : list) sum += x;
  printf("%d\n", sum);
  return recorded();
}
'''),
)
INVALID = (
    'template<class T> struct B { static int f(); }; template<class T> struct D : private B<T> {}; int g() { return D<int>::f(); }',
    'template<class T> struct B { int f(); }; template<class T> struct D : B<T> {}; int g() { return D<int>::f(); }',
    'struct B { static int f(); }; struct D : private B {}; int g() { return D::f(); }',
    'struct B { static int f(); }; struct D : private B {}; int (*g())() { return D::f; }',
    'struct B { template<class T> static int f(T); }; struct D : private B {}; int g() { return D::f(1); }',
    'struct B { protected: B &operator=(const B &); }; struct D : B { void f(B &a, const B &b) { a = b; } };',
    'struct B { protected: B &operator=(const B &); }; struct D : B {}; struct E : B { void f(D &d, const B &b) { d.B::operator=(b); } };',
    'struct B { private: B &operator=(const B &); }; struct D : B { D &operator=(const D &o) { B::operator=(o); return *this; } };',
)


def units(source, target='arm64-apple-darwin', standard='c++20'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=' + standard])),)


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    artifact = compile_host_cpp(linux, owned_support_assembly=(LIBRARY,))
    assert artifact == compile_host_cpp(linux, owned_support_assembly=(LIBRARY,))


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
    assert run_reference_cpp((('unit.cpp', source),), tmp_path, 'c++20') == expected


@pytest.mark.parametrize('source', INVALID)
def test_invalid_programs_are_rejected(source):
    with pytest.raises(CppDiagnostic):
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])


@pytest.mark.parametrize('source', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path, 'c++20')
    assert rejected, message

# Keep the full names-after-a-colon corpus row unchanged.  These smaller
# witnesses isolate the class-head ambiguity without executing a program.
GLOBAL_BASE_CLASS_HEAD = '''
namespace n { struct Base { int v; Base(int a) : v(a) {} }; }
struct Base { int v = 3; };
struct Both : ::n::Base, ::Base {
    int w;
    Both() : ::n::Base(4), ::Base(), w(35) {}
    int sum() { return ::n::Base::v + ::Base::v + w; }
};
int f() { Both b; return b.sum(); }
'''
DECLARED_QUALIFIED_CLASS_HEAD = '''
struct Owner { struct Member; };
struct Owner::Member { int v; };
int f() { Owner::Member item{42}; return item.v; }
'''
NONADJACENT_CLASS_HEADS = (
    'struct Base {}; struct Bad : : Base {};',
    'struct Base {}; struct Bad :\n: Base {};',
)


def _class_head_compile_only(source, target, standard):
    from pcc.backend.self_backend_parse import parse_self_backend_module
    from pcc.frontends.c.ast import c_ast
    from pcc.frontends.c.codegen.c_codegen import postprocess_ir_text
    from pcc.ir import ir
    from tests.cpp.owned_execution import generate_owned_cpp_unit

    processed = units(source, target, standard)[0][1]
    parser = CppParser(target_triple=target)
    tree = parser.parse(processed, 'unit.cpp')
    entry, = parser.scope.names['f'].overloads
    assert entry.defined and entry.dtype == 'int' and entry.c_name == '_Z1fv'
    assert any(isinstance(node, c_ast.FuncDef) and node.decl.name == entry.c_name
               for node in tree.ext)
    generator = generate_owned_cpp_unit(tree, processed, 'unit.cpp', target)
    function = generator.module.get_global(entry.c_name)
    assert isinstance(function, ir.Function) and not function.is_declaration
    assert function.function_type.return_type == ir.IntType(32)
    assert not function.function_type.args
    text = postprocess_ir_text(str(generator.module))
    parse_self_backend_module(text)
    return parser, generator, text


@pytest.mark.parametrize('standard', ('c++17', 'c++20'))
@pytest.mark.parametrize('target', ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu'))
def test_inheritance_colon_before_global_scope_is_not_qualified_class_head(target, standard):
    import re

    parser, generator, text = _class_head_compile_only(GLOBAL_BASE_CLASS_HEAD, target, standard)
    both = parser.scope.names['Both'].dtype
    namespaced = parser.scope.names['n'].namespace_scope.names['Base'].dtype
    global_base = parser.scope.names['Base'].dtype
    assert namespaced is not global_base
    assert tuple(base.dtype for base in both.definition.bases) == (namespaced, global_base)
    method, = both.definition.scope.names['sum'].overloads
    assert method.defined and method.c_name == '_ZN4Both3sumEv'
    assert generator.module.get_global(method.c_name) is not None
    body = re.search(r'(?m)^define[^\n]*@"?_Z1fv"?\([^\n]*\{\n(.*?)\n\}', text, re.S)
    assert body is not None and method.c_name in body[1] and 'call i32' in body[1]


@pytest.mark.parametrize('standard', ('c++17', 'c++20'))
@pytest.mark.parametrize('target', ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu'))
def test_adjacent_scope_still_defines_declared_member_class(target, standard):
    parser, _, _ = _class_head_compile_only(DECLARED_QUALIFIED_CLASS_HEAD, target, standard)
    owner = parser.scope.names['Owner'].dtype
    member = owner.definition.scope.names['Member'].dtype
    assert member.complete and member.qualified_name == ('Owner', 'Member')


@pytest.mark.parametrize('source', NONADJACENT_CLASS_HEADS)
@pytest.mark.parametrize('standard', ('c++17', 'c++20'))
@pytest.mark.parametrize('target', ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu'))
def test_nonadjacent_colons_do_not_make_scope_operator(target, standard, source):
    with pytest.raises(CppDiagnostic):
        CppParser(target_triple=target).parse(units(source, target, standard)[0][1], 'unit.cpp')


@pytest.mark.parametrize('standard', ('c++17', 'c++20'))
@pytest.mark.parametrize('source,valid', (
    (GLOBAL_BASE_CLASS_HEAD, True), (DECLARED_QUALIFIED_CLASS_HEAD, True),
    *((source, False) for source in NONADJACENT_CLASS_HEADS),
), ids=('global-base', 'declared-member', 'space-between-colons', 'newline-between-colons'))
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_class_head_reference_syntax_only(source, valid, standard, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path, standard)
    assert rejected is not valid, message
