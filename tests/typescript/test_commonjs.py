"""Programs of several files: CommonJS packages, JSON and the imports of a module from them.

The expected text is what Node.js 22 prints for the same files, with the module
translated by TypeScript 5 (`module` is `commonjs`, `esModuleInterop` is true).
"""
import json

import pytest

from pcc.frontends.source_tree import SourceError
from pcc.frontends.typescript.lowering import compile_source
from pcc.frontends.typescript.modules import read_import
from pcc.frontends.typescript.module_paths import project_imports
from tests.functional.execution import HOST, UNAVAILABLE, execute

native = pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
PROJECT = {
    "main.ts": r'''import pad, { data } from 'left'
import * as left from 'left'
import hello, { named, count, up } from 'esm'
import * as esm from 'esm'
import broken = require('broken')
console.log(pad('x', 3) + '|', data, left.a, left.count(), data.n)
console.log('main runs')
console.log(hello(), named(), count); up(); console.log(count, esm.count, esm.default === hello)
console.log(broken.try(), broken.try(), broken.missing(), broken.optional(), broken.kinds)
''',
    "node_modules/broken/index.js": r'''let runs = 0
exports.try = () => { try { return require('./lib/throws') } catch (error) { return ++runs + ' ' + error.message } }
exports.missing = () => { try { require('not-there') } catch (error) { return [error.code, error.message.split('\n')[0]] } }
exports.optional = () => { const name = 'x' + 1; try { return require(name) } catch (error) { return error.code } }
if (runs) return
exports.kinds = [typeof require, module.loaded, module.exports === exports, arguments.length]
''',
    "node_modules/broken/lib/throws.js": r'''throw new Error('from the file')
''',
    "node_modules/esm/index.js": r'''"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.default = function hello() { return 'default hello ' + (this === undefined) };
exports.named = function named() { return 'named ' + (this === undefined) };
exports.count = 0;
exports.up = () => { exports.count++ };
''',
    "node_modules/left/data.json": r'''{"n": 41, "list": [1, 2, {"x": null}]}
''',
    "node_modules/left/lib/a.js": r'''exports.early = 'a before b'
const b = require('./b')
exports.b = b.name
exports.seen = b.seen()
''',
    "node_modules/left/lib/b.js": r'''const a = require('./a.js')
exports.name = 'b'
exports.first = a.early + ' ' + a.b
exports.seen = () => exports.first
''',
    "node_modules/left/lib/index.js": r''''use strict'
console.log('left runs', typeof exports, typeof module, __filename.endsWith('left/lib/index.js'), this === exports)
const data = require('../data.json')
const a = require('./a')
function pad(text, n) { return ' '.repeat(n - text.length) + text }
module.exports = pad
module.exports.data = data
module.exports.a = a
module.exports.count = () => (data.n += 1)
''',
    "node_modules/left/package.json": r'''{"name":"left","main":"./lib"}
''',
    "tsconfig.json": r'''{"compilerOptions":{"module":"commonjs","allowJs":true,"esModuleInterop":true}}
''',
}
PRINTED = """left runs object object true true
  x| { n: 42, list: [ 1, 2, { x: null } ] } { early: 'a before b', b: 'b', seen: 'a before b undefined' } 42 42
main runs
default hello true named true 0
1 1 true
1 from the file 2 from the file [ 'MODULE_NOT_FOUND', "Cannot find module 'not-there'" ] MODULE_NOT_FOUND [ 'function', false, true, 5 ]
"""


def write(directory, files):
    for name, text in files.items():
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def build(directory, entry):
    path = directory / entry
    return compile_source(path.read_text(), str(path), HOST, read_import)


@native
def test_commonjs_packages_run_when_they_are_required(tmp_path):
    """Node.js Modules: CommonJS modules, the module wrapper, cycles and caching."""
    write(tmp_path, PROJECT)
    outcome = execute(build(tmp_path, "main.ts"), tmp_path, 1)
    assert (outcome.status, outcome.errors, outcome.output) == (0, "", PRINTED)


@native
@pytest.mark.parametrize("name, package, expected", [
    ("main.mjs", {}, "function undefined 5\n"),  # Node gives `module.exports` itself.
    ("main.mts", {"module": "nodenext"}, "function undefined 5\n"),
    ("main.ts", {"module": "commonjs", "esModuleInterop": True}, "default function 5\n"),
    ("main.ts", {"module": "commonjs"}, "default function 5\n"),
])
def test_what_the_default_import_of_a_commonjs_file_is(tmp_path, name, package, expected):
    """Node.js ECMAScript modules, CommonJS namespaces; TSConfig esModuleInterop."""
    write(tmp_path, {
        "tsconfig.json": json.dumps({"compilerOptions": {"allowJs": True, **package}}),
        "node_modules/p/index.js": "exports.__esModule = true\nexports.default = 'default'\nexports.n = 5\n"
                                   "exports.f = function () { return typeof this }",
        name: "import p, { f, n } from 'p'\nimport * as all from 'p'\n"
              "console.log(typeof p === 'object' ? 'function' : p, typeof p === 'object' ? f() : typeof f, all.n)\n"
              "export {}" if name == "main.ts" else
              "import p, { f, n } from 'p'\nconsole.log(typeof p.f, f() === 'undefined' ? undefined : 1, n)",
    })
    outcome = execute(build(tmp_path, name), tmp_path, 1)
    assert (outcome.status, outcome.errors, outcome.output) == (0, "", expected)


@native
def test_an_entry_file_can_be_commonjs(tmp_path):
    write(tmp_path, {
        "main.js": "const { twice } = require('./lib')\nconsole.log(twice(21), require('./lib') === require('./lib/index'))",
        "lib/index.js": "exports.twice = (n) => 2 * n",
    })
    outcome = execute(build(tmp_path, "main.js"), tmp_path, 1)
    assert (outcome.status, outcome.errors, outcome.output) == (0, "", "42 true\n")


@native
def test_a_module_gives_require_its_export_module_exports(tmp_path):
    """Node.js Modules, loading ECMAScript modules using require(): the export name "module.exports"."""
    write(tmp_path, {
        "tsconfig.json": '{"compilerOptions":{"paths":{"node:*":["./library/*.ts"]}}}',
        "library/path.ts": "const path = { join: (a: string, b: string) => a + '/' + b }\n"
                           "export default path\nexport { path as 'module.exports' }",
        "node_modules/path/index.js": "exports.join = () => 'the package'",
        "main.cjs": "console.log(require('path').join('a', 'b'), require('node:path') === require('path'))",
    })
    outcome = execute(build(tmp_path, "main.cjs"), tmp_path, 1)
    assert (outcome.status, outcome.errors, outcome.output) == (0, "", "a/b true\n")


@native
def test_a_project_can_supply_the_globals_of_node(tmp_path):
    """Node.js Globals: what the module `node:globals` of a project gives the global object, every file sees."""
    write(tmp_path, {
        "tsconfig.json": '{"compilerOptions":{"paths":{"node:*":["./library/*.ts"]}}}',
        "library/globals.ts": "const jobs: (() => void)[] = []\n"
                              "globalThis.setImmediate = (f: () => void) => jobs.push(f)\n"
                              "globalThis.process = { env: { MODE: 'test' }, run() { while (jobs.length) jobs.shift()!() } }\n"
                              "globalThis.global = globalThis",
        "main.cjs": "const root = typeof global !== 'undefined' ? global : window\n"
                    "setImmediate(() => console.log('later', process.env.MODE, root.process === process))\n"
                    "console.log('now', typeof setImmediate, root.globalThis === global, typeof window)\nprocess.run()",
    })
    outcome = execute(build(tmp_path, "main.cjs"), tmp_path, 1)
    assert (outcome.status, outcome.errors, outcome.output) == (
        0, "", "now function true undefined\nlater test true\n")


@native
def test_a_global_of_node_without_a_source_never_looks_undefined(tmp_path):
    write(tmp_path, {"main.cjs": "const root = globalThis\nconsole.log(root.other)\nconsole.log(root.Buffer)"})
    outcome = execute(build(tmp_path, "main.cjs"), tmp_path, 1)
    assert (outcome.status, outcome.output) == (1, "undefined\n")
    assert "typescript.unsupported.global: the global 'Buffer'" in outcome.errors


def test_files_of_packages_are_found_as_node_finds_them(tmp_path):
    """Node.js Modules, all together: files, JSON, directories and the modules of Node first."""
    write(tmp_path, {
        "tsconfig.json": '{"compilerOptions":{"baseUrl":"./src","paths":{"q":["wrong"]}}}',
        "src/wrong.ts": "", "src/dir.ts": "",
        "node_modules/p/package.json": '{"main":"lib"}', "node_modules/p/lib/index.js": "1",
        "node_modules/p/lib/a.js": "2", "node_modules/p/lib/a.ts": "3", "node_modules/p/lib/b.json": "4",
        "node_modules/p/dir/package.json": '{"main":"./m"}', "node_modules/p/dir/m.js": "5",
        "node_modules/q/index.js": "6", "node_modules/events/index.js": "7",
    })
    load = project_imports(str(tmp_path / "main.ts"))
    inside = str(tmp_path / "node_modules/p/lib/index.js")
    assert load("p", str(tmp_path / "main.ts"))[0] == "1"
    found = {name: (load(name, inside) or [None])[0]
             for name in ("./a", "./a.js", "./b", "../dir", ".", "q", "dir", "events", "node:events")}
    assert found == {"./a": "2", "./a.js": "2", "./b": "4", "../dir": "5", ".": "1", "q": "6", "dir": None,
                     "events": None, "node:events": None}


@pytest.mark.parametrize("name, source, slug", [
    ("a.js", "require('http')", "node-module"),
    ("a.js", "const load = () => require('node:fs')\nload()", "node-module"),
    ("a.js", "setTimeout(() => {}, 1)", "global"),
    ("a.js", "console.log(typeof process)", "global"),
    ("a.js", "console.log(globalThis.Buffer)", "global"),
    ("a.mjs", "import * as all from './b.cjs'\nconsole.log(all)", "namespace-object"),
    ("a.mjs", "export * from './b.cjs'", "import"),
    ("a.mjs", "import { x } from './b.cjs'\nx = 1", "import-assignment"),
    ("a.js", "require('./c.mjs')", "namespace-object"),
])
def test_what_is_missing_of_commonjs_is_an_error_at_its_position(tmp_path, name, source, slug):
    write(tmp_path, {name: source, "b.cjs": "exports.x = 1", "c.mjs": "export const y = 2"})
    with pytest.raises(SourceError) as caught:
        build(tmp_path, name)
    assert caught.value.code == "typescript.unsupported." + slug
