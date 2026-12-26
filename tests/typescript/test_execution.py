"""TypeScript programs compiled to machine code.

`programs/NAME.expected` is what Node.js 22 prints for `programs/NAME.ts` with
`node --experimental-transform-types`. Each program runs twice in one process
under an observer that counts references, so it also shows that a program
without reference cycles gives back every object.
"""
from pathlib import Path

import pytest

from pcc.frontends.source_tree import SourceError
from pcc.frontends.typescript.lowering import compile_source
from pcc.frontends.typescript.modules import read_import
from tests.functional.execution import HOST, UNAVAILABLE, execute, programs

PROGRAMS = Path(__file__).with_name("programs")
TARGETS = ("arm64-apple-macosx", "x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu")
native = pytest.mark.pcc_gate(unavailable=UNAVAILABLE)


def run(source, directory):
    return execute(compile_source(source, "a.ts", HOST), directory)


@native
@pytest.mark.parametrize("name", programs(PROGRAMS, ".ts", "mathematics"))
def test_a_program_prints_what_node_prints(tmp_path, name):
    path = PROGRAMS / (name + ".ts")
    outcome = execute(compile_source(path.read_text(), str(path), HOST, read_import), tmp_path, 2)
    expected = (PROGRAMS / (name + ".expected")).read_text()
    assert (outcome.output, outcome.errors, outcome.status) == (expected * 2, "", 0)
    assert outcome.growth == (0, 0)


@native
@pytest.mark.parametrize("source, message", [
    ("let f; f()", "TypeError: f is not a function"),
    ("const o = { a: {} }; o.a.b.c", "TypeError: Cannot read properties of undefined (reading 'c')"),
    ("throw new RangeError('mine')", "RangeError: mine"),
    ("try { throw 1 } finally { console.log('last') }", "1"),
    ("f(); function f() { return x } const x = 1", "ReferenceError: Cannot access 'x' before initialization"),
])
def test_an_uncaught_error_ends_the_program(tmp_path, source, message):
    outcome = run("console.log('start'); " + source, tmp_path)
    assert (outcome.status, outcome.errors) == (1, f"Uncaught {message}\n")
    assert outcome.output.startswith("start\n")


@native
@pytest.mark.parametrize("source, slug", [
    ("console.log([1].values())", "console-object"),
    ("console.log(new Error('x').stack)", "error-stack"),
    ("const name = 'loc' + 'aleCompare'; console.log('a'[name]('b'))", "builtin-method"),
])
def test_what_shows_only_at_run_time_stops_the_program(tmp_path, source, slug):
    outcome = run("try {" + source + "} catch { console.log('caught') }", tmp_path)
    assert (outcome.status, outcome.output) == (1, "")
    assert outcome.errors.startswith(f"typescript.unsupported.{slug}: ")


@native
def test_a_class_can_be_found_through_its_instances(tmp_path):
    """A program that mentions `constructor` has a cycle in each class, so it says nothing about growth."""
    outcome = run("""
class A { static make() { return new this() } same() { return new (this.constructor as any)() } }
class B extends A {}
console.log(B.make().same(), new B().constructor === B, new A().constructor.name)
try { (null as any).x } catch (error) { console.log(error.constructor === TypeError) }
console.log(Object.getOwnPropertyNames(B.prototype), Object.keys(B.prototype))
""", tmp_path)
    assert (outcome.output, outcome.errors) == ("B {} true A\ntrue\n[ 'constructor' ] []\n", "")


@pytest.mark.parametrize("source, slug, column", [
    ("async function f() {}", "async", 1),
    ("function* f() { yield 1 }", "generator", 1),
    ("/a+/.test('a')", "regular-expression", 1),
    ("@dec class A {}", "decorator", 1),
    ("import { a } from './a.ts'; a()", "import", 10),
    ("console.log(1n)", "bigint", 13),
    ("'a'.localeCompare('b')", "builtin-method", 1),
    ("Math.hypot(1)", "builtin", 1),
    ("fetch('x')", "global", 1),
    ("function f() { return arguments.length }", "arguments", 23),
    ("class A { constructor() { return { a: 1 } } }", "constructor-result", 27),
])
@pytest.mark.parametrize("target", TARGETS)
def test_what_cannot_be_compiled_is_an_error_at_its_position(source, slug, column, target):
    with pytest.raises(SourceError) as caught:
        compile_source(source, "a.ts", target)
    assert caught.value.code == "typescript.unsupported." + slug
    assert caught.value.position.column == column


FILES = {
    "./b.ts": "export const one = 1; export let two = 2; export type T = number; export function f() { return this }",
    "./c.ts": "export const one = 3, three = 4",
    "./stars.ts": "export * from './b.ts'; export * from './c.ts'",
}


@pytest.mark.parametrize("source, code, column", [
    ("import { missing } from './b.ts'; missing", None, 10),
    ("import { one } from './stars.ts'; one", None, 10),
    ("import { two } from './b.ts'; two = 3", "typescript.unsupported.import-assignment", 31),
    ("import * as b from './b.ts'; console.log(b)", "typescript.unsupported.namespace-object", 8),
    ("import * as b from './b.ts'; b.f()", "typescript.unsupported.namespace-object", 30),
    ("import { x } from 'other'; x", "typescript.unsupported.import", 10),
])
@pytest.mark.parametrize("target", TARGETS)
def test_an_import_that_cannot_be_compiled(source, code, column, target):
    def load(name, filename):
        return (FILES[name], name) if name in FILES else None

    compile_source("import { three } from './stars.ts'; import { type T } from 'other'; let a: T = three", "a.ts", target, load)
    with pytest.raises(SourceError) as caught:
        compile_source(source, "a.ts", target, load)
    assert (caught.value.code, caught.value.position.column) == (code, column)


@pytest.mark.parametrize("target", TARGETS)
def test_every_target_has_registers_for_a_call(target):
    source = (PROGRAMS / "functions.ts").read_text() + (PROGRAMS / "control.ts").read_text().replace("let i", "var i2, i")
    assert "define" in str(compile_source(source.replace("export {}", ""), "a.ts", target))
