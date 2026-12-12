"""//go:linkname object-symbol binding between supplied source packages.

cmd/compile (https://pkg.go.dev/cmd/compile#hdr-Compiler_Directives):
`//go:linkname localname importpath.name` makes importpath.name the object
symbol of the declared function or variable localname. A bodyless function
refers to that symbol's definition elsewhere ("pull"); a function with a body
defines it ("push"). The one-name form only permits other packages to name
the declaration. A variable without an initializer shares the storage of the
symbol's definition; two initialized definitions are duplicates.

cmd/link resolves the symbols over the whole program. Observed with go1.26.2:
an unreferenced pull of an undefined symbol is dropped; a referenced one is
"relocation target X not defined"; a second definition is "duplicated
definition of symbol X"; a second directive for one local is "duplicate
//go:linkname for f". PCC links within the supplied package graph. A target in
an unsupplied package has no owned definition and stays an explicit gap, as do
signatures or variable types that differ from the definition (cmd/link does
not check them) and pointer-receiver method symbols.
"""
import pytest

from pcc.frontends.go import GoDiagnostic, UnsupportedGo, compile_go_packages, function_symbol
from tests.go.test_execution import forbid_external_compiler
from tests.go.test_package_init import NO_HOST, REFERENCE, build_owned, build_reference, run

LIB = ('package lib\n\nimport _ "unsafe"\n\ntype T int\n\n'
       'func (t T) M() int { return int(t) * 3 }\n\n'
       'func F(x int) int { return x * 7 }\n\n'
       'var X = 5\n\n'
       'func Bump() { X++ }\n\n'
       '//go:linkname hook main.hook\nfunc hook() int { return 9 }\n')
MAIN = ('package main\n\nimport (\n\t"lib"\n\t_ "unsafe"\n)\n\n'
        '//go:linkname f lib.F\nfunc f(x int) int\n\n'
        '//go:linkname m lib.T.M\nfunc m(t int) int\n\n'
        '//go:linkname hook\nfunc hook() int\n\n'
        '//go:linkname x lib.X\nvar x int\n\n'
        '//go:linkname unused lib.Missing\nfunc unused() int\n\n'
        'func main() {\n\tlib.Bump()\n\tx += 10\n\tprintln(f(5), m(4), hook(), x, lib.X)\n}\n')
LINKED = {"main": [("m.go", MAIN)], "lib": [("l.go", LIB)]}
LINKED_OUTPUT = "35 12 9 16 16\n"


def graph(main_declarations, main_body, lib=LIB):
    return {"main": [("m.go", 'package main\n\nimport (\n\t_ "lib"\n\t_ "unsafe"\n)\n\n'
                      + main_declarations + '\n\nfunc main() {\n\t' + main_body + '\n}\n')],
            "lib": [("l.go", lib)]}


def test_pull_push_method_and_storage_share_one_object_symbol(monkeypatch):
    forbid_external_compiler(monkeypatch)
    module = compile_go_packages(LINKED)
    text = str(module)
    # Pulled declarations name the definition; no second function or global.
    for local in ("f", "m", "unused"):
        assert function_symbol(local) not in module.globals
    assert function_symbol("F", "lib") in module.globals
    assert function_symbol("T.M", "lib") in module.globals
    # lib's hook defines main.hook; main's bodyless hook calls it.
    assert function_symbol("hook") in module.globals and function_symbol("hook", "lib") not in module.globals
    assert function_symbol("x") not in module.globals and function_symbol("X", "lib") in module.globals
    assert text.count("@" + function_symbol("X", "lib") + " = ") == 1


@pytest.mark.parametrize("declarations,body,message", [
    # cmd/link: "duplicated definition of symbol lib.F, from main ... and lib ..."
    ("//go:linkname f lib.F\nfunc f(x int) int { return x }", "println(f(1))",
     "duplicated definition of symbol lib.F"),
    ("//go:linkname x lib.X\nvar x = 3", "println(x)", "duplicated definition of symbol lib.X"),
    # cmd/link: "main.main: relocation target lib.Missing not defined"
    ("//go:linkname f lib.Missing\nfunc f() int", "println(f())", "relocation target lib.Missing not defined"),
    ("//go:linkname g\nfunc g() int", "println(g())", "relocation target main.g not defined"),
    # cmd/compile: "duplicate //go:linkname for f"
    ("//go:linkname f lib.F\n//go:linkname f lib.G\nfunc f(x int) int", "println(f(1))",
     "duplicate //go:linkname for f"),
])
def test_invalid_object_symbols_are_ordinary_diagnostics(declarations, body, message, monkeypatch):
    from pcc.frontends.go.lowering import Lowerer
    monkeypatch.setattr(Lowerer, "lower", lambda *_: pytest.fail("invalid linkname reached IR"))
    with pytest.raises(GoDiagnostic, match=message) as caught:
        compile_go_packages(graph(declarations, body))
    assert type(caught.value) is GoDiagnostic


@pytest.mark.parametrize("declarations,body,code", [
    # cmd/link does not compare a pull with its definition; PCC's owned ABI must.
    ("//go:linkname f lib.F\nfunc f() int", "println(f())", "go.unsupported.linkname-directives"),
    ("//go:linkname x lib.X\nvar x int32", "println(x)", "go.unsupported.linkname-directives"),
    # No supplied package defines these symbols.
    ("//go:linkname f other.F\nfunc f() int", "println(f())", "go.unsupported.linkname-directives"),
    ("//go:linkname x other.X\nvar x int", "println(x)", "go.unsupported.linkname-directives"),
    ("//go:linkname f nodot\nfunc f() int", "println(f())", "go.unsupported.linkname-directives"),
    ("//go:linkname f lib.(*T).M\nfunc f(t int) int", "println(f(1))", "go.unsupported.linkname-directives"),
    ("//go:linkname g lib.G\nfunc g[T any]() {}", "g[int]()", "go.unsupported.linkname-directives"),
    # The runtime is compiler-owned: a pulled runtime function needs its
    # owned implementation, never an unchecked external symbol.
    ("//go:linkname now runtime.nanotime\nfunc now() int64", "println(now())",
     "go.unsupported.external-function-owner"),
])
def test_unowned_object_symbols_remain_explicit_gaps(declarations, body, code, monkeypatch):
    from pcc.frontends.go.lowering import Lowerer
    monkeypatch.setattr(Lowerer, "lower", lambda *_: pytest.fail("unowned linkname reached IR"))
    with pytest.raises(UnsupportedGo) as caught:
        compile_go_packages(graph(declarations, body))
    assert caught.value.code == code


@pytest.mark.pcc_gate(unavailable=NO_HOST)
def test_owned_program_links_object_symbols_across_packages(tmp_path, monkeypatch):
    with monkeypatch.context() as denied:
        forbid_external_compiler(denied)
        binary = build_owned(LINKED, tmp_path)
    assert run(binary) == (0, "", LINKED_OUTPUT)


@pytest.mark.pcc_gate(unavailable=NO_HOST, probe=lambda: bool(REFERENCE))
def test_owned_object_symbol_links_match_the_go_reference(tmp_path):
    owned = run(build_owned(LINKED, tmp_path))
    built, reference = build_reference(LINKED, tmp_path / "reference")
    assert built.returncode == 0, built.stderr.decode()
    assert owned == run(reference) == (0, "", LINKED_OUTPUT)


@pytest.mark.pcc_gate(probe=lambda: bool(REFERENCE))
@pytest.mark.parametrize("declarations,body,message", [
    ("//go:linkname f lib.F\nfunc f(x int) int { return x }", "println(f(1))",
     "duplicated definition of symbol lib.F"),
    ("//go:linkname x lib.X\nvar x = 3", "println(x)", "duplicated definition of symbol lib.X"),
    ("//go:linkname f lib.Missing\nfunc f() int", "println(f())", "relocation target lib.Missing not defined"),
    ("//go:linkname f lib.F\n//go:linkname f lib.G\nfunc f(x int) int", "println(f(1))",
     "duplicate //go:linkname for f"),
])
def test_go_reference_rejects_the_same_object_symbols(declarations, body, message, tmp_path):
    built, _ = build_reference(graph(declarations, body), tmp_path / "reference")
    assert built.returncode == 1
    assert message in built.stderr.decode()
    with pytest.raises(GoDiagnostic, match=message):
        compile_go_packages(graph(declarations, body))
