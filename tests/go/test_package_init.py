"""Go package init functions and program initialization order.

Go specification, "Package initialization": an init function takes no
arguments and returns no values; a package may declare several, also within
one source file. The identifier init is not declared, so init functions cannot
be referred to from anywhere in a program. They run after the package-level
variables are initialized, in the order they appear in the source, possibly
in multiple files, as presented to the compiler.

"Program initialization": given the list of all packages sorted by import
path, each step initializes the first uninitialized package all of whose
imports (blank imports included) are already initialized. Package main is
initialized last, then main.main runs.

Diagnostics use the official gc wording and positions (observed with go1.26.2).
Execution compares the owned native program with the official toolchain
(PCC_GO_REFERENCE, else `go`) on exit status, stdout and stderr.
"""
import os
import re
import shutil
import subprocess

import pytest

from pcc.driver.cli_go_program import host_go_target, link_go_program
from pcc.frontends.go import GO_MAIN_SYMBOL, GoDiagnostic, compile_go, compile_go_packages, function_symbol
from tests.go.test_diagnostics import GRADUATED_INIT_FUNCTION_CASE
from tests.go.test_execution import forbid_external_compiler
from tests.go.reference_build_cache import reference_build_slot

HOST = host_go_target()
NO_HOST = None if HOST else "requires an arm64 Darwin or x86_64 Linux host for owned linking"
REFERENCE = os.environ.get("PCC_GO_REFERENCE") or shutil.which("go")


def init_symbol(package_path, sequence):
    return function_symbol("init", package_path) + "_init_" + str(sequence)


def entry_calls(module):
    """Callees of the program entry, in instruction order."""
    text = module.globals[GO_MAIN_SYMBOL].render()
    return re.findall(r"call void \(\) @([\w.]+)\(", text)


# Package names differ from their sorted position: depth-first import order
# (zeta, beta, alpha, gamma) is not the specification's order.
ORDER_PACKAGES = {
    "main": [
        ("a.go", 'package main\n\nimport (\n\t"zeta"\n\t"alpha"\n\t_ "gamma"\n)\n\n'
                 'var trace = 1\n\n'
                 'func init() {\n\tprintln("main a.go first", trace, zeta.Ready, alpha.Ready)\n'
                 '\ttrace = trace*10 + 2\n}\n\n'
                 'func init() {\n\tprintln("main a.go second", trace)\n\ttrace = trace*10 + 3\n}\n\n'
                 'func main() {\n\tprintln("main.main", trace)\n}\n'),
        ("b.go", 'package main\n\nfunc init() {\n\tprintln("main b.go", trace)\n\ttrace = trace*10 + 4\n}\n'),
    ],
    "zeta": [("zeta.go", 'package zeta\n\nvar Ready = 1\n\n'
                         'func init() {\n\tprintln("zeta", Ready)\n\tReady = 26\n}\n')],
    "alpha": [("alpha.go", 'package alpha\n\nimport "beta"\n\nvar Ready = 1\n\n'
                           'func init() {\n\tprintln("alpha", Ready, beta.Ready)\n\tReady = 10\n}\n')],
    "beta": [("beta.go", 'package beta\n\nvar Ready = 2\n\n'
                         'func init() {\n\tprintln("beta", Ready)\n\tReady = 20\n}\n')],
    "gamma": [("gamma.go", 'package gamma\n\nimport "alpha"\n\n'
                           'func init() {\n\tprintln("gamma", alpha.Ready)\n}\n')],
}
ORDER_OUTPUT = ("beta 2\nalpha 1 20\ngamma 10\nzeta 1\n"
                "main a.go first 1 26 10\nmain a.go second 12\nmain b.go 123\nmain.main 1234\n")


@pytest.mark.parametrize("declaration,position,message", [
    ("func init(x int) {}", (2, 6), "func init must have no arguments and no return values"),
    ("func init() int { return 0 }", (2, 6), "func init must have no arguments and no return values"),
    ("func init[T any]() {}", (2, 11), "func init must have no type parameters"),
    ("func init()", (2, 6), "func init must have a body"),
])
def test_invalid_init_declarations_report_the_gc_diagnostic(declaration, position, message, monkeypatch):
    from pcc.frontends.go.lowering import Lowerer
    monkeypatch.setattr(Lowerer, "lower", lambda *_: pytest.fail("invalid init reached IR"))
    with pytest.raises(GoDiagnostic) as caught:
        compile_go("package main\n" + declaration + "\nfunc main() {}\n", "init.go")
    assert type(caught.value) is GoDiagnostic
    assert (caught.value.filename, caught.value.line, caught.value.column, caught.value.message) == (
        "init.go", *position, message)


@pytest.mark.parametrize("body,column", [("init()", 2), ("_ = init", 6), ("f := init; _ = f", 7)])
def test_init_is_not_declared_and_cannot_be_referred_to(body, column):
    source = "package main\nfunc init() {}\nfunc main() {\n\t" + body + "\n}\n"
    with pytest.raises(GoDiagnostic, match="undefined") as caught:
        compile_go(source, "init.go")
    assert type(caught.value) is GoDiagnostic
    assert (caught.value.line, caught.value.column) == (4, column)


def test_imported_init_is_not_an_accessible_member():
    packages = {"main": [("m.go", 'package main\nimport "lib"\nfunc main() { lib.init() }\n')],
                "lib": [("lib.go", "package lib\nfunc init() {}\n")]}
    with pytest.raises(GoDiagnostic, match="unexported"):
        compile_go_packages(packages)


def test_init_entry_runs_every_package_init_in_specification_order_before_main(monkeypatch):
    forbid_external_compiler(monkeypatch)
    module = compile_go_packages(ORDER_PACKAGES)
    main_body = GO_MAIN_SYMBOL + "_body"
    assert entry_calls(module) == [
        init_symbol("beta", 0), init_symbol("alpha", 0), init_symbol("gamma", 0), init_symbol("zeta", 0),
        init_symbol(None, 0), init_symbol(None, 1), init_symbol(None, 2), main_body,
    ]
    # Inits are package-private and never callable by name; the entry keeps
    # the startup ABI, and main's own body is a separate function.
    for symbol in entry_calls(module)[:-1]:
        assert module.globals[symbol].render().startswith("define internal void @")
    assert module.globals[GO_MAIN_SYMBOL].render().startswith("define void @" + GO_MAIN_SYMBOL)


def test_graduated_init_original_and_recursive_main_do_not_rerun_initialization(monkeypatch):
    forbid_external_compiler(monkeypatch)
    _, original = GRADUATED_INIT_FUNCTION_CASE
    assert entry_calls(compile_go(original)) == [init_symbol(None, 0), GO_MAIN_SYMBOL + "_body"]
    recursive = ("package main\nvar n = 0\nfunc init() { n = 3 }\n"
                 "func main() {\n\tif n > 0 {\n\t\tn--\n\t\tmain()\n\t}\n}\n")
    module = compile_go(recursive)
    body = module.globals[GO_MAIN_SYMBOL + "_body"].render()
    assert "call void () @" + GO_MAIN_SYMBOL + "_body()" in body
    assert "@" + GO_MAIN_SYMBOL + "()" not in body


def test_program_without_init_keeps_main_as_the_entry(monkeypatch):
    forbid_external_compiler(monkeypatch)
    # A method named init is an ordinary method, not an init function.
    module = compile_go("package main\ntype T int\nfunc (T) init() int { return 7 }\n"
                        "func main() {\n\tvar t T\n\tprintln(t.init())\n}\n")
    assert GO_MAIN_SYMBOL + "_body" not in module.globals
    assert function_symbol("T.init") in module.globals


@pytest.mark.parametrize("compile_with_init", ["owner-group", "managed-component", "managed-main"])
def test_scalar_slice_programs_reject_init_instead_of_dropping_it(compile_with_init):
    from pcc.frontends.go import UnsupportedGo
    from tests.go import test_go_managed_cli_program as managed_main
    from tests.go import test_go_ordinary_managed_slice as component
    from tests.go import test_scalar_slice_owner_group as group
    with pytest.raises(UnsupportedGo, match="package init functions") as caught:
        if compile_with_init == "owner-group":
            group.compile_component(group.SOURCE + "func init() {}\n")
        elif compile_with_init == "managed-component":
            component.compile_component(producer=component.PRODUCER + "func init() {}\n")
        else:
            managed_main.compiled(managed_main.SOURCE + "func init() {}\n")
    assert caught.value.code == "go.unsupported.slice-storage"


def build_owned(packages, directory):
    module = compile_go_packages(packages, target_triple=HOST)
    binary = directory / "owned"
    binary.write_bytes(link_go_program(module, HOST))
    binary.chmod(0o755)
    return binary


def build_reference(packages, directory):
    gopath = directory / "gopath"
    main_files = []
    for import_path, units in packages.items():
        folder = gopath / "src" / import_path
        folder.mkdir(parents=True)
        for filename, text in units:
            (folder / filename).write_text(text)
            if import_path == "main":
                main_files.append(str(folder / filename))
    # Source CI already provides a shared oracle cache. Do not rebuild the
    # cold Go runtime in every test directory (especially across xdist workers).
    shared_cache = os.environ.get("PCC_GO_REFERENCE_CACHE")
    cache = shared_cache or str(directory / "gocache")
    env = dict(os.environ, GOTOOLCHAIN="local", GOPROXY="off", GOSUMDB="off", GOWORK="off",
               GO111MODULE="off", CGO_ENABLED="0", GOPATH=str(gopath), GOCACHE=cache,
               GOMAXPROCS="2")
    # A version-manager shim may replace GOPATH; run the toolchain's own go.
    goroot = subprocess.run([REFERENCE, "env", "GOROOT"], env=env, capture_output=True, text=True,
                            check=True, timeout=60).stdout.strip()
    binary = directory / "reference"
    with reference_build_slot(shared_cache):
        built = subprocess.run([os.path.join(goroot, "bin", "go"), "build", "-p=2", "-o", str(binary), *main_files],
                               cwd=directory, env=env, capture_output=True, timeout=300)
    return built, binary



@pytest.mark.parametrize("shared", [False, True])
def test_package_graph_reference_build_uses_the_shared_cache_slot_and_bounded_compiler(tmp_path, monkeypatch, shared):
    """Protocol witness: independent package source paths, exactly one selected oracle slot."""
    from contextlib import contextmanager
    cache = tmp_path / "shared-cache"
    directory = tmp_path / "reference"
    monkeypatch.delenv("PCC_GO_REFERENCE_CACHE", raising=False)
    if shared:
        monkeypatch.setenv("PCC_GO_REFERENCE_CACHE", str(cache))
    monkeypatch.setitem(globals(), "REFERENCE", "/mock/reference-go")
    state = []

    @contextmanager
    def slot(selected):
        assert selected == (str(cache) if shared else None)
        state.append("entered")
        try:
            yield
        finally:
            state.append("released")

    def invoke(command, **options):
        env = options["env"]
        assert env["GOCACHE"] == str(cache if shared else directory / "gocache")
        assert env["GOPATH"] == str(directory / "gopath")
        assert env["GOMAXPROCS"] == "2"
        if command == ["/mock/reference-go", "env", "GOROOT"]:
            assert not state
            return subprocess.CompletedProcess(command, 0, "/mock/goroot\n", "")
        assert state == ["entered"]
        assert command == [os.path.join("/mock/goroot", "bin", "go"), "build", "-p=2", "-o",
                           str(directory / "reference"), str(directory / "gopath/src/main/main.go")]
        assert options["cwd"] == directory
        return subprocess.CompletedProcess(command, 0, b"", b"")

    monkeypatch.setitem(globals(), "reference_build_slot", slot)
    monkeypatch.setattr(subprocess, "run", invoke)
    source = "package main; func main() {}"
    result, binary = build_reference({"main": [("main.go", source)]}, directory)
    assert result.returncode == 0 and binary == directory / "reference"
    assert (directory / "gopath/src/main/main.go").read_text() == source
    assert state == ["entered", "released"]


def run(binary):
    result = subprocess.run([str(binary)], capture_output=True, timeout=30)
    return result.returncode, result.stdout.decode(), result.stderr.decode()


@pytest.mark.pcc_gate(unavailable=NO_HOST)
def test_owned_program_runs_package_inits_in_specification_order(tmp_path, monkeypatch):
    with monkeypatch.context() as denied:
        forbid_external_compiler(denied)
        binary = build_owned(ORDER_PACKAGES, tmp_path)
    assert run(binary) == (0, "", ORDER_OUTPUT)


@pytest.mark.pcc_gate(unavailable=NO_HOST, probe=lambda: bool(REFERENCE))
def test_owned_init_order_matches_the_go_reference(tmp_path):
    owned = run(build_owned(ORDER_PACKAGES, tmp_path))
    built, reference = build_reference(ORDER_PACKAGES, tmp_path / "reference")
    assert built.returncode == 0, built.stderr.decode()
    assert owned == run(reference) == (0, "", ORDER_OUTPUT)


@pytest.mark.pcc_gate(probe=lambda: bool(REFERENCE))
@pytest.mark.parametrize("declarations,line,column,message", [
    ("func init(x int) {}", 2, 6, "func init must have no arguments and no return values"),
    ("func init() int { return 0 }", 2, 6, "func init must have no arguments and no return values"),
    ("func init[T any]() {}", 2, 11, "func init must have no type parameters"),
    ("func init()", 2, 6, "func init must have a body"),
    ("func f() { init() }\nfunc init() {}", 2, 12, "undefined: init"),
])
def test_go_reference_rejects_the_same_init_sources_at_the_same_position(
        declarations, line, column, message, tmp_path):
    source = "package main\n" + declarations + "\nfunc main() {}\n"
    built, _ = build_reference({"main": [("init.go", source)]}, tmp_path / "reference")
    assert built.returncode == 1
    assert "init.go:%d:%d: %s" % (line, column, message) in built.stderr.decode()
    with pytest.raises(GoDiagnostic) as caught:
        compile_go(source, "init.go")
    assert (caught.value.line, caught.value.column) == (line, column)
