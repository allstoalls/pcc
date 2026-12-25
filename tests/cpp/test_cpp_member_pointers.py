"""Pointers to non-static member functions.

N4659 [dcl.mptr], [expr.unary.op]/4, [expr.mptr.oper], [conv.mem]; Itanium
ABI 2.3. The calls must follow the same record as clang's, also for a virtual
function that a base class declares. GAPS are valid C++17 that stays
diagnosed; INVALID must be rejected by both compilers.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAMS = (
    ('member-pointers', 18569, r'''
enum class E { A, B };
template <E e> struct Buf { char *p; int n; Buf(char *a, int b) { p = a; n = b; }
  bool first() { return p[0] == 'a'; } bool second() { return p[1] == 'b' && e == E::B; } bool any() { n++; return n > 3; } int get(int k) const { return p[k] * 2 + n; } };
template <E e> using method = bool (Buf<e>::*)();
struct P { int v; long w; int add(int x) { v += x; return v; } int mul(int x) const { return v * x; } static int st(int x) { return x; } };
typedef int (P::*PM)(int);
using PC = int (P::*)(int) const;
static int apply(P &p, int (P::*f)(int), int x) { return (p.*f)(x) + (&p->*f)(1); }
static int applyc(const P *p, PC f, int x) { return (p->*f)(x); }
template <E e> int run(void *data, char *s) { method<e> is_it = *(method<e> *)(data); Buf<e> b(s, 3); return (b.*is_it)() * 10 + b.n; }
static PM pick(int k) { if (k) return &P::add; return nullptr; }
static PM table[] = { &P::add, nullptr, &P::add };
int cpp_test_entry() {
  static method<E::A> as[] = { &Buf<E::A>::first, &Buf<E::A>::second, &Buf<E::A>::any };
  static method<E::B> bs[] = { &Buf<E::B>::first, &Buf<E::B>::second, &Buf<E::B>::any };
  char s[4] = "abc"; int t = 0;
  for (int i = 0; i < 3; i++) { t = t * 3 + run<E::A>(&as[i], s); t = t * 5 + run<E::B>(&bs[i], s); }
  P p = {4, 5}; PM f = &P::add; t += apply(p, f, 3) * 7; PC g = &P::mul; t += applyc(&p, g, 9);
  int (P::*h)(int) const = g; t += (p.*h)(2); h = &P::mul; t += (p.*h)(3); t += (p.*pick(1))(6);
  t += (p.*table[2])(1); t += sizeof(f) + sizeof(table);
  int (Buf<E::A>::*q)(int) const = &Buf<E::A>::get; Buf<E::A> b(s, 9); const Buf<E::A> c = b; t += (c.*q)(1);
  return t % 65521;
}
'''),
    ('comparisons', 1290347, r'''
struct P { int f() { return 0; } int g() { return 1; } int c() const { return 7; } };
typedef int (P::*M)(); typedef int (P::*K)() const;
static int calls = 0; static M get() { ++calls; return &P::f; }
template <class T> int pick(T t) { if (t) return 1; return 2; }
template <class T> bool same(T a, T b) { return a == b; }
static int compare() {
  M a = &P::f, b = &P::g, c = &P::f, n = nullptr, z = 0;
  return (a == b) + (a == c) * 2 + (a != b) * 4 + (a != c) * 8 + (n == z) * 16 + (n == a) * 32 + (n == nullptr) * 64
    + (a != nullptr) * 128 + (0 == n) * 256 + same(a, c) * 512 + same(a, b) * 1024;
}
static int test() {
  P p; K m = &P::c, n = nullptr; bool b = m; bool c(n); int r = b * 10 + c;
  if (m) r += 100; if (!n) r += 1000; while (n) r = 0; r += (m && 1) * 10000 + (n || 0) * 20000;
  return r + (m ? (p.*m)() : 0) - (n ? 1 : 0);
}
int cpp_test_entry() {
  M n = nullptr; bool a = n && get(); bool b = get() || get();
  return (compare() * 31 + test()) * 31 + a * 100 + b * 10 + calls + pick(&P::f) * 7 + pick(n) * 1000;
}
'''),
)
# Original valid GAPS row: the old first diagnostic was the global argc
# entry, not the ordinary conditional expression. Keep its exact source.
ORIGINAL_ARGC_CONDITIONAL_MEMBER = 'struct P { int f() { return 0; } int g() { return 1; } }; int main(int c, char **) { P p; int (P::*m)() = c ? &P::f : &P::g; return (p.*m)(); }'


ADMITTED = (
    ORIGINAL_ARGC_CONDITIONAL_MEMBER,
    'struct P { int f() { return 0; } }; int main() { P p; int (P::*m)() = &P::f; return (p.*m)(); }',
    'struct P { static int f() { return 0; } }; int main() { int (*m)() = &P::f; return m(); }',
    'struct P { int f() { return 0; } }; struct Q : P {}; int main() { Q q; int (P::*m)() = &P::f; return (q.*m)(); }',
    'struct P { int f() { return 0; } }; struct Q : P {}; int main() { Q q; int (P::*m)() = &Q::f; return (q.*m)(); }',
    'struct P { int f() const { return 0; } }; int main() { const P p = {}; int (P::*m)() const = &P::f; return (p.*m)(); }',
    'struct P { int f() { return 0; } }; int main() { P p; P *q = &p; int (P::*m)() = &P::f; return (q->*m)(); }',
    'struct P { int f() { return 0; } }; int main() { int (P::*m)() = &P::f; int (P::*k)(); k = m; P p; return (p.*k)(); }',
    'struct P { int f() { return 0; } }; int g(int (P::*)()) { return 0; } int main() { return g(&P::f); }',
    'struct P { int f() { return 0; } }; int g(int (P::*m)(), P &p) { return (p.*m)(); } int main() { P p; return g(&P::f, p); }',
    'struct P { int f() { return 0; } }; int main() { return sizeof(&P::f) - 16; }',
    'struct P; int (P::*m)(); int main() { return 0; }',
    'struct P { int f() { return 0; } }; int main() { P p; return (p.*&P::f)(); }',
    'struct P { int f() { return 3; } }; int main() { P a[2]; int (P::*m)() = &P::f; return (a[1].*m)() * 2 - 6; }',
    'struct P { int f() { return 0; } }; int main() { P p; int (P::*m)() = &P::f; return (p.*m)() + (p.*m)() * (p.*m)(); }',
    'struct P { int f() { return 0; } }; int main() { P p; return (int)(p.*&P::f)(); }',
    'struct P { int f() { return 0; } }; int main() { P p; return ((p.*&P::f))(); }',
    'struct P { int f() { return 0; } int go() { return (this->*&P::f)(); } }; int main() { P p; return p.go(); }',
    'struct P { int f() { return 0; } int (P::*m)(); }; int main() { P p; p.m = &P::f; return (p.*p.m)(); }',
    'struct P { int f() { return 0; } }; int main() { int (P::*a[2])() = {&P::f}; P p; return (p.*a[0])(); }',
    'struct P { int f() { return 0; } }; int main() { int (P::**pp)(); int (P::*m)() = &P::f; pp = &m; P p; return (p.**pp)(); }',
    'struct P { void f() { } }; int main() { P p; void (P::*m)() = &P::f; (p.*m)(); return 0; }',
    'struct P { int &f(int &x) { return x; } }; typedef int &(P::*M)(int &); int main() { P p; int k = 4; M m = &P::f; (p.*m)(k) = 0; return k; }',
    'namespace n { struct P { int f() { return 0; } }; } int main() { n::P p; int (n::P::*m)() = &n::P::f; return (p.*m)(); }',
    'namespace n { int f() { return 0; } } int main() { int (*m)() = &n::f; return m(); }',
    'namespace n { int x = 0; } int main() { int *m = &n::x; return *m; }',
    'int x = 0; int main() { int *m = &::x; return *m; }',
    'struct P { static int x; }; int P::x = 0; int main() { int *m = &P::x; return *m; }',
    'struct P { int f() { return 0; } int v; }; int main() { P p; P *q = &p; int (P::*m)() = &P::f;  return ((q->*m))(); }',
    'struct P { int f() { return 0; } int v; }; int main() { P p; P *q = &p; int (P::*m)() = &P::f;  return sizeof((p.*m)()) - sizeof(int); }',
    'struct P { int f() { return 0; } }; struct H { int (P::*m)(); int k; }; static H hs[] = {{&P::f, 1}, {nullptr, 2}}; int main() { P p; return (p.*hs[0].m)(); }',
    'struct P { int f() { return 0; } }; int main() { int (P::*m)() = 0; return m != nullptr; }',
    'struct P { int f() { return 0; } }; int main() { int (P::*m)() = nullptr; return m ? 1 : 0; }',
    'struct P { int f() { return 0; } }; int main() { P p; int (P::*m)() = &P::f; return !m; }',
    'struct P { int f() { return 0; } }; int main() { P p; int (P::*m)() = &P::f; return m == m ? 0 : 1; }',
    'struct P { int f() { return 0; } }; int main() { P p; int (P::*m)() = &P::f; return m && 1; }',
    'struct P { int f() { return 0; } }; int main() { bool b = &P::f; return 0; }',
)
INVALID = (
    ('struct P { int f() { return 0; } }; int main() { P p; int (P::*m)() = P::f; return (p.*m)(); }', 'cpp.unsupported.syntax'),
    ('struct P { int f() { return 0; } }; int main() { P p; int (P::*m)() = &(P::f); return (p.*m)(); }', 'cpp.unsupported.syntax'),
    ('struct P { int f() { return 0; } }; int main() { P p; int (*m)() = &P::f; return 0; }', 'cpp.invalid-conversion'),
    ('struct P { int f() { return 0; } }; struct Q {}; int main() { Q q; int (P::*m)() = &P::f; return (q.*m)(); }', 'cpp.invalid-operands'),
    ('struct P { int f() { return 0; } }; int main() { const P p = {}; int (P::*m)() = &P::f; return (p.*m)(); }', 'cpp.no-viable-overload'),
    ('struct P { int f() const { return 0; } }; int main() { P p = {}; int (P::*m)() = &P::f; return (p.*m)(); }', 'cpp.invalid-conversion'),
    ('struct P { int f() { return 0; } }; int main() { P p; int (P::*m)() const = &P::f; return (p.*m)(); }', 'cpp.invalid-conversion'),
    ('struct P { int f() { return 0; } }; int main() { P p; int (P::*m)() = &P::f; p.*m; return 0; }', 'cpp.member-function-use'),
    ('struct P { int f() { return 0; } }; int main() { P p; int (P::*m)() = &P::f; auto x = p.*m; return 0; }', 'cpp.member-function-use'),
    ('struct P { int f() { return 0; } }; int main() { P p; int (P::*m)() = &P::f; return p.*m(); }', 'cpp.not-callable'),
    ('struct P { int f() { return 0; } }; int main() { P p; P *q = &p; int (P::*m)() = &P::f; return (q.*m)(); }', 'cpp.invalid-operands'),
    ('struct P { int f() { return 0; } }; int main() { P p; int (P::*m)() = &P::f; return (p->*m)(); }', 'cpp.unsupported.member-pointers'),
    ('struct P { int f(int x) { return x; } }; int main() { P p; int (P::*m)(int) = &P::f; return (p.*m)(); }', 'cpp.no-viable-overload'),
    ('struct P { int f(int x) { return x; } }; int main() { P p; int (P::*m)(int) = &P::f; return (p.*m)(0, 1); }', 'cpp.no-viable-overload'),
    ('class P { int f() { return 0; } }; int main() { int (P::*m)() = &P::f; return 0; }', 'cpp.member-access'),
    ('struct P { int f() { return 0; } }; int main() { int (P::*m)() = 1; return 0; }', 'cpp.invalid-conversion'),
    ('struct P { int f() { return 0; } }; int main() { int (P::*m)() = &P::f; void *p = (void *)m; return 0; }', 'cpp.invalid-conversion'),
    ('struct P { int f() { return 0; } }; int main() { int (P::*const m)() = &P::f; m = &P::f; return 0; }', 'cpp.const-assignment'),
    ('struct P { P() {} }; int main() { auto m = &P::P; return 0; }', 'cpp.undeclared'),
    ('struct P { int f() { return 0; } }; int main() { P p; int (P::*m)() = &P::f; return (p. *m)(); }', 'cpp.unsupported.pointers'),
    ('int (int::*m)(); int main() { return 0; }', 'cpp.unsupported.syntax'),
    ('struct P { int f() { return 0; } }; int main() { P p; int (P::*m)() = &P::f; m++; return 0; }', 'cpp.invalid-operands'),
    ('struct P { int f() { return 0; } }; int main() { P p; int (P::*m)() = &P::f; m++; return 0; }', 'cpp.invalid-operands'),
    ('struct P { int f() { return 0; } }; int main() { P p; int (P::*m)() = &P::f; --m; return 0; }', 'cpp.invalid-operands'),
    ('struct P { int f() { return 0; } }; int main() { P p; int (P::*m)() = &P::f; m += 1; return 0; }', 'cpp.invalid-operands'),
    ('struct P { int f() { return 0; } }; int main() { P p; int (P::*m)() = &P::f; return m - m; }', 'cpp.invalid-operands'),
    ('struct P { int f() { return 0; } }; int main() { P p; int (P::*m)() = &P::f; return m[0]; }', 'cpp.invalid-subscript'),
    ('struct P { int f() { return 0; } }; int main() { P p; int (P::*m)() = &P::f; return m < m; }', 'cpp.invalid-operands'),
    ('struct P { int f() { return 0; } }; int main() { P p; int (P::*m)() = &P::f; return *m; }', 'cpp.invalid-dereference'),
    ('struct P { int f() { return 0; } }; int main() { P p; int (P::*m)() = &P::f; return m + 1; }', 'cpp.invalid-operands'),
    ('struct P { int f() { return 0; } }; int main() { P p; int (P::*m)() = &P::f; return -m; }', 'cpp.invalid-conversion'),
    ('struct P { int f() { return 0; } }; int main() { P p; return (1 + p.*&P::f)(); }', 'cpp.member-function-use'),
    ('struct P { int f() { return 0; } }; int main() { P p; return (0, p.*&P::f)(); }', 'cpp.not-callable'),
    ('struct P { int f() { return 0; } }; int main() { P p; return sizeof(p.*&P::f); }', 'cpp.member-function-use'),
    ('struct P { int f() { return 0; } }; int main() { P p; return (&(p.*&P::f))(); }', 'cpp.member-function-use'),
    ('struct P { int f() { return 0; } }; int main() { void *p = &P::f; return 0; }', 'cpp.invalid-conversion'),
    ('int f() { return 0; } int main() { int (*p)() = f; p++; return 0; }', 'cpp.invalid-operands'),
    ('struct P { int &f(int &x) { return x; } }; int main() { P p; int (&(P::*m))(int &) = &P::f; return 0; }', 'cpp.unsupported.member-pointers'),
    ('struct P { int f() { return 0; } int v; }; int main() { P p; P *q = &p; int (P::*m)() = &P::f;  return (1 + p.*m)(); }', 'cpp.member-function-use'),
    ('struct P { int f() { return 0; } int v; }; int main() { P p; P *q = &p; int (P::*m)() = &P::f;  return (-(p.*m))(); }', 'cpp.member-function-use'),
    ('struct P { int f() { return 0; } int v; }; int main() { P p; P *q = &p; int (P::*m)() = &P::f;  return (p.v ? p.*m : p.*m)(); }', 'cpp.member-function-use'),
    ('struct P { int f() { return 0; } int v; }; int main() { P p; P *q = &p; int (P::*m)() = &P::f;  return (0, p.*m)(); }', 'cpp.not-callable'),
    ('struct P { int f() { return 0; } int v; }; int main() { P p; P *q = &p; int (P::*m)() = &P::f;  return (p.*m, 0); }', 'cpp.member-function-use'),
    ('struct P { int f() { return 0; } int v; }; int main() { P p; P *q = &p; int (P::*m)() = &P::f;  return ((int)(p.*m))(); }', 'cpp.member-function-use'),
    ('struct P { int f() { return 0; } int v; }; int main() { P p; P *q = &p; int (P::*m)() = &P::f;  return (p.*m = 0)(); }', 'cpp.member-function-use'),
    ('struct P { int f() { return 0; } int v; }; int main() { P p; P *q = &p; int (P::*m)() = &P::f;  return (p.v = p.*m)(); }', 'cpp.member-function-use'),
    ('struct P { int f() { return 0; } int v; }; int main() { P p; P *q = &p; int (P::*m)() = &P::f;  return (*(p.*m))(); }', 'cpp.member-function-use'),
    ('struct P { int f() { return 0; } int v; }; int main() { P p; P *q = &p; int (P::*m)() = &P::f;  return (&(p.*m))(); }', 'cpp.member-function-use'),
    ('struct P { int f() { return 0; } int v; }; int main() { P p; P *q = &p; int (P::*m)() = &P::f;  return (p.*m)[0](); }', 'cpp.member-function-use'),
    ('struct P { int f() { return 0; } int v; }; int main() { P p; P *q = &p; int (P::*m)() = &P::f;  return sizeof(p.*m); }', 'cpp.member-function-use'),
    ('struct P { int f() { return 0; } int v; }; int main() { P p; P *q = &p; int (P::*m)() = &P::f;  auto x = p.*m; return 0; }', 'cpp.member-function-use'),
    ('struct P { int f() { return 0; } int v; }; int main() { P p; P *q = &p; int (P::*m)() = &P::f;  return ((p.*m)++)(); }', 'cpp.member-function-use'),
    ('struct P { int f() { return 0; } int v; }; int main() { P p; P *q = &p; int (P::*m)() = &P::f;  return (p.*m).v(); }', 'cpp.member-function-use'),
    ('struct P { int f() { return 0; } int v; }; int main() { P p; P *q = &p; int (P::*m)() = &P::f;  return (!(p.*m))(); }', 'cpp.member-function-use'),
    ('struct P { int f() { return 0; } int v; }; int main() { P p; P *q = &p; int (P::*m)() = &P::f;  return (p.*m && 1); }', 'cpp.member-function-use'),
)
GAPS = (
    ('struct P { int f() { return 0; } }; struct Q : P {}; int main() { Q q; int (Q::*m)() = &P::f; return (q.*m)(); }', 'cpp.unsupported.member-pointers'),
    ('struct P { int f(int x) { return x; } int f() { return 0; } }; int main() { P p; int (P::*m)(int) = &P::f; return (p.*m)(0); }', 'cpp.unsupported.member-pointers'),
    ('struct P { int x; }; int main() { P p = {0}; int P::*m = &P::x; return p.*m; }', 'cpp.unsupported.syntax'),
    ('struct P { virtual int f() { return 0; } }; int main() { int (P::*m)() = &P::f; P p; return (p.*m)(); }', 'cpp.unsupported.member-pointers'),
    ('struct P { int f() { return 0; } }; int main() { int (P::*m)() = &P::f; return (P().*m)(); }', 'cpp.unsupported.member-pointers'),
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
def test_former_gaps_are_admitted(source):
    for target in ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu'):
        CppParser(target_triple=target).parse(units(source, target)[0][1])


@pytest.mark.parametrize('target', ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu'))
def test_original_argc_conditional_member_row_has_typed_compile_only_ir(target):
    import re

    from pcc.backend.self_backend_parse import parse_self_backend_module
    from pcc.frontends.c.ast import c_ast
    from pcc.frontends.c.codegen.c_codegen import postprocess_ir_text
    from pcc.frontends.cpp.types import PointerType
    from pcc.ir import ir
    from tests.cpp.owned_execution import generate_owned_cpp_unit

    # The original valid source now reaches its same ordinary typed body.
    # This is parser and owned IR compilation only, not code execution.
    source = units(ORIGINAL_ARGC_CONDITIONAL_MEMBER, target)[0][1]
    parser = CppParser(target_triple=target)
    tree = parser.parse(source)
    symbol, = parser.scope.names['main'].overloads
    assert symbol.defined and symbol.owner is parser.scope and symbol.dtype == 'int'
    assert symbol.parameters == ('int', PointerType(PointerType('char')))
    main, = (node for node in tree.ext
             if isinstance(node, c_ast.FuncDef) and node.decl.name == 'main')

    def walk(node):
        yield node
        for _, child in node.children():
            yield from walk(child)

    def names(node):
        return {item.name for item in walk(node) if isinstance(item, c_ast.ID)}

    # Preserve both selected method identities and the scalar condition.
    argc = main.decl.type.args.params[0].name
    selected = [node for node in walk(main.body)
                if isinstance(node, c_ast.TernaryOp) and argc in names(node.cond)
                and '_ZN1P1fEv' in names(node.iftrue) and '_ZN1P1gEv' in names(node.iffalse)]
    assert len(selected) == 1

    generator = generate_owned_cpp_unit(tree, source, 'unit.cpp', target)
    entry = generator.module.get_global('main')
    assert isinstance(entry, ir.Function) and entry.function_type.return_type == ir.IntType(32)
    assert len(entry.function_type.args) == 2 and entry.function_type.args[0] == ir.IntType(32)
    assert isinstance(entry.function_type.args[1], ir.PointerType) and not entry.function_type.var_arg
    text = postprocess_ir_text(str(generator.module))
    body = re.search(r'(?m)^define[^\n]*@"?main"?\([^\n]*\{\n(.*?)\n\}', text, re.S)
    assert body is not None
    assert '_ZN1P1fEv' in body[1] and '_ZN1P1gEv' in body[1]
    assert 'br i1' in body[1] and 'call i32' in body[1] and 'ret i32' in body[1]
    # Check the actual owned backend admits the IR, without emission/link/run.
    parse_self_backend_module(text)


@pytest.mark.parametrize('source,code', INVALID)
def test_invalid_programs_are_rejected(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1])
    assert error.value.code == code


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_forms_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as error:
        CppParser(target_triple='arm64-apple-darwin').parse(units(source)[0][1])
    assert error.value.code == code


@pytest.mark.parametrize('source,valid', [(source, True) for source in ADMITTED]
                         + [(source, True) for source, _ in GAPS] + [(source, False) for source, _ in INVALID])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_agrees_on_validity(source, valid, tmp_path):
    rejected, output = reference_rejects((('unit.cpp', source),), tmp_path)
    assert rejected is not valid, output
