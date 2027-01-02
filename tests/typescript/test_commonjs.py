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
def test_a_global_can_have_a_source_of_its_own(tmp_path):
    """Node.js Globals: `node:globals/name` is a part of the program only if something mentions the name."""
    write(tmp_path, {
        "tsconfig.json": '{"compilerOptions":{"paths":{"node:*":["./library/*.ts"]}}}',
        "library/globals.ts": "globalThis.global = globalThis",
        "library/globals/blob.ts": "import { part } from '../part.ts'\nconsole.log('blob is made')\n"
                                   "globalThis.Blob = class Blob { size = part }",
        "library/globals/file.ts": "console.log('never')\nglobalThis.File = 1",
        "library/part.ts": "export const part = 7; export const late = () => performance.now()",
        "library/globals/performance.ts": "globalThis.performance = { now: () => 7 }",
        "main.cjs": "console.log('main', new Blob().size, global.Blob.name)\nimport('path').then(p => console.log(p.sep))",
        "library/path.ts": "export const sep = '/'",
    })
    outcome = execute(build(tmp_path, "main.cjs"), tmp_path, 1)
    assert (outcome.status, outcome.errors, outcome.output) == (0, "", "blob is made\nmain 7 Blob\n/\n")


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


SPACES = {
    "e.mjs": r'''export let n = 1; export function up() { n++ }; export default class K {}; export * as inner from "./g.mjs"; const q = 1; export { q as "odd name" }; export * from "./g.mjs"
''',
    "g.mjs": r'''export const zed = "z"; export const list = [1, 2]; export function late() { return first() }
import * as self from "./g.mjs"
function first() { return Object.keys(self).join() }
export * from "./d2.cjs"
let seen; try { seen = self.after } catch (e) { seen = e.name } export const early = seen; export const after = 5
''',
    "d2.cjs": r'''exports.copied = 1; exports.default = 2; if (0) exports.never = 3
''',
    "c.cjs": r'''Object.defineProperty(exports, "__esModule", { value: true })
exports.b = 1; exports.a = function f() {}
if (0) exports.never = 2
exports["str"] = 5
Object.defineProperty(exports, "got", { enumerable: true, get: function () { return 9 } })
exports[["com"] + "p"] = 3
''',
    "d.cjs": r'''module.exports = { x: 1, y, "z": 3, w: { q: 1 }, v: 2 }
function y() {}
''',
    "broken.cjs": r'''throw new Error("broken")
''',
    "one.cjs": r'''module.exports = function one() {}; module.exports.extra = 4; Object.defineProperty(module.exports, "quiet", { value: 6 })
''',
    "main.mjs": r'''import * as e from "./e.mjs"
import { inner } from "./e.mjs"
import * as c from "./c.cjs"
import * as d from "./d.cjs"
import x from "./c.cjs"
const say = (...v) => console.log(...v)
say(e, Object.keys(e)); say(inner === e.inner, inner.zed, e.inner.zed, e.inner.late(), inner.early)
e.up()
say(e.n, e.toString, Object.prototype.toString.call(e), typeof e, Object.getOwnPropertyDescriptor(e, "n"), Reflect.ownKeys(e))
say(Object.isExtensible(e), Object.isSealed(e), Object.isSealed(Object.seal({ a: 1 })), Object.isFrozen(Object.seal({ a: 1 })), Object.isFrozen(Object.seal({})))
for (const f of [() => { e.n = 5 }, () => { e.zz = 5 }, () => { delete e.n }, () => delete e.zz, () => Object.defineProperty(e, "n", { value: 2 }), () => Object.defineProperty(e, "n", { value: 7 }), () => Object.isFrozen(e), () => { c.b = 3 }, () => { "use strict"; Object.seal({}).a = 1 }]) try { say(f()) } catch (x) { say(String(x)) }
say(c, c === x, c.default === x, d, { ...d }, Object.getOwnPropertyDescriptor(c, "b"))
say({ e, k: [e.inner] }, Object.entries(e).length)
const later = [import("./e.mjs").then(x => [x === e, x.n]), import("./c.cjs").then(x => [x === c, x.a]), import("./broken.cjs").catch(x => x.message), import("./nope.mjs").catch(x => x.code),
  import("no" + "pe").catch(x => [x.code, x.message.split(" imported")[0]]), (async () => { const { zed } = await import("./g.mjs"); return zed })(), import({ toString() { throw 7 } }).catch(x => x)]
Promise.all(later).then(all => all.forEach(x => say(x)))
say("sync")
''',
    "star.ts": r'''import * as d from "./d.cjs"
import * as c from "./c.cjs"
import * as one from "./one.cjs"
const show: any[] = [c === (c as any).default, Object.keys(c), d, one, Object.keys(one), typeof (one as any).default, (d as any).default.x]
for (const item of show) console.log(item)
import("./d.cjs").then((found: any) => console.log(found.default === (d as any).default, Object.keys(found)))
''',
}
SEEN = r"""[Module: null prototype] {
  after: 5,
  copied: 1,
  default: [class K],
  early: 'ReferenceError',
  inner: [Module: null prototype] {
    after: 5,
    copied: 1,
    early: 'ReferenceError',
    late: [Function: late],
    list: [ 1, 2 ],
    never: undefined,
    zed: 'z'
  },
  late: [Function: late],
  list: [ 1, 2 ],
  n: 1,
  never: undefined,
  'odd name': 1,
  up: [Function: up],
  zed: 'z'
} [
  'after',   'copied',
  'default', 'early',
  'inner',   'late',
  'list',    'n',
  'never',   'odd name',
  'up',      'zed'
]
true z z after,copied,early,late,list,never,zed ReferenceError
2 undefined [object Module] object { value: 2, writable: true, enumerable: true, configurable: false } [
  'after',
  'copied',
  'default',
  'early',
  'inner',
  'late',
  'list',
  'n',
  'never',
  'odd name',
  'up',
  'zed',
  Symbol(Symbol.toStringTag)
]
false true true false true
TypeError: Cannot assign to read only property 'n' of object '[object Module]'
TypeError: Cannot add property zz, object is not extensible
TypeError: Cannot delete property 'n' of [object Module]
true
[Module: null prototype] {
  after: 5,
  copied: 1,
  default: [class K],
  early: 'ReferenceError',
  inner: [Module: null prototype] {
    after: 5,
    copied: 1,
    early: 'ReferenceError',
    late: [Function: late],
    list: [ 1, 2 ],
    never: undefined,
    zed: 'z'
  },
  late: [Function: late],
  list: [ 1, 2 ],
  n: 2,
  never: undefined,
  'odd name': 1,
  up: [Function: up],
  zed: 'z'
}
TypeError: Cannot redefine property: n
false
TypeError: Cannot assign to read only property 'b' of object '[object Module]'
TypeError: Cannot add property a, object is not extensible
[Module: null prototype] {
  __esModule: true,
  a: [Function: f],
  b: 1,
  default: { b: 1, a: [Function: f], str: 5, got: [Getter], comp: 3 },
  never: undefined,
  str: 5
} false true [Module: null prototype] {
  default: { x: 1, y: [Function: y], z: 3, w: { q: 1 }, v: 2 }
} { default: { x: 1, y: [Function: y], z: 3, w: { q: 1 }, v: 2 } } { value: 1, writable: true, enumerable: true, configurable: false }
{
  e: [Module: null prototype] {
    after: 5,
    copied: 1,
    default: [class K],
    early: 'ReferenceError',
    inner: [Module: null prototype] {
      after: 5,
      copied: 1,
      early: 'ReferenceError',
      late: [Function: late],
      list: [Array],
      never: undefined,
      zed: 'z'
    },
    late: [Function: late],
    list: [ 1, 2 ],
    n: 2,
    never: undefined,
    'odd name': 1,
    up: [Function: up],
    zed: 'z'
  },
  k: [
    [Module: null prototype] {
      after: 5,
      copied: 1,
      early: 'ReferenceError',
      late: [Function: late],
      list: [Array],
      never: undefined,
      zed: 'z'
    }
  ]
} 12
sync
[ true, 2 ]
[ true, [Function: f] ]
broken
ERR_MODULE_NOT_FOUND
[ 'ERR_MODULE_NOT_FOUND', "Cannot find package 'nope'" ]
z
7
"""
STARS = r"""false
[ 'b', 'a', 'str', 'got', 'comp' ]
{
  x: [Getter],
  y: [Getter],
  z: [Getter],
  w: [Getter],
  v: [Getter],
  default: { x: 1, y: [Function: y], z: 3, w: { q: 1 }, v: 2 }
}
{
  length: [Getter],
  name: [Getter],
  prototype: [Getter],
  extra: [Getter],
  default: [Function: one] { extra: 4 }
}
[ 'length', 'name', 'prototype', 'extra', 'default' ]
function
1
true [ 'x', 'y', 'z', 'w', 'v', 'default' ]
"""


@native
@pytest.mark.parametrize("name, expected", [("main.mjs", SEEN), ("star.ts", STARS)])
def test_a_namespace_is_an_object(tmp_path, name, expected):
    """ECMA-262 2024, 10.4.6 Module Namespace Exotic Objects and 13.3.10 Import Calls; the names of a CommonJS file
    are those that Node's parser finds. `star.ts` is what TypeScript 5.9 makes of it with `esModuleInterop`."""
    write(tmp_path, {**SPACES, "tsconfig.json": PROJECT["tsconfig.json"]})
    outcome = execute(build(tmp_path, name), tmp_path, 1)
    assert (outcome.status, outcome.errors, outcome.output) == (0, "", expected)


@native
def test_require_of_a_module_gives_its_namespace(tmp_path):
    """Node.js Modules, loading ECMAScript modules using require()."""
    write(tmp_path, {
        "main.cjs": "const a = require('./a.mjs'), b = require('./b.mjs')\n"
                    "console.log(a, a === require('./a.mjs'), b)\nimport('./b.mjs').then(x => console.log(x === b))",
        "a.mjs": "export default 1\nexport const z = 2", "b.mjs": "export const only = 3",
    })
    outcome = execute(build(tmp_path, "main.cjs"), tmp_path, 1)
    assert (outcome.status, outcome.errors, outcome.output) == (
        0, "", "[Module: null prototype] { __esModule: true, default: 1, z: 2 } true "
               "[Module: null prototype] { only: 3 }\ntrue\n")


@native
def test_a_call_through_a_namespace_has_it_as_this(tmp_path):
    """ECMA-262 2024, 13.3.6.1: the base of a member is the value of `this`."""
    write(tmp_path, {
        "main.mjs": "import * as a from './a.mjs'\nconsole.log(a.f() === a, a.g() === a, a.h(), a.k?.() === a)",
        "a.mjs": "export function f() { return this }\nexport const g = function () { return this }\n"
                 "export const h = () => 1\nexport let k = f",
    })
    outcome = execute(build(tmp_path, "main.mjs"), tmp_path, 1)
    assert (outcome.status, outcome.errors, outcome.output) == (0, "", "true true 1 true\n")


def test_the_targets_of_a_package_can_be_lists_and_nested_conditions(tmp_path):
    """Node.js ECMAScript modules, resolution algorithm: PACKAGE_TARGET_RESOLVE."""
    write(tmp_path, {
        "node_modules/p/package.json": json.dumps({"exports": {
            "./list": [{"browser": "./no.js"}, "no-path", "./a.js", "./b.js"],
            "./nested": {"node": {"browser": "./no.js"}, "default": "./b.js"},
            "./ended": {"node": None, "default": "./b.js"},
        }}),
        "node_modules/p/a.js": "1", "node_modules/p/b.js": "2",
    })
    main = str(tmp_path / "main.js")
    load = project_imports(main)
    assert [(load(name, main) or [None])[0] for name in ("p/list", "p/nested", "p/ended")] == ["1", "2", None]


@pytest.mark.parametrize("name, source, slug", [
    ("a.js", "require('http')", "node-module"),
    ("a.js", "const load = () => require('node:fs')\nload()", "node-module"),
    ("a.js", "setTimeout(() => {}, 1)", "global"),
    ("a.js", "console.log(typeof process)", "global"),
    ("a.js", "console.log(globalThis.Buffer)", "global"),
    ("a.mjs", "import('http')", "node-module"),
    ("a.mjs", "import('./d.mjs')", "import"),
    ("a.mjs", "import { x } from './b.cjs'\nx = 1", "import-assignment"),
])
def test_what_is_missing_of_commonjs_is_an_error_at_its_position(tmp_path, name, source, slug):
    write(tmp_path, {name: source, "b.cjs": "exports.x = 1", "d.mjs": "export const y = 2"})
    with pytest.raises(SourceError) as caught:
        build(tmp_path, name)
    assert caught.value.code == "typescript.unsupported." + slug
