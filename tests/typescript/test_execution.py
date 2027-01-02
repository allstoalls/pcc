"""TypeScript programs compiled to machine code.

`programs/NAME.expected` is what Node.js 22 prints for `programs/NAME.ts` with
`node --experimental-transform-types`. Each program runs twice in one process
under an observer that counts references, so it also shows that a program
without reference cycles gives back every object.
"""
import time
from pathlib import Path

import pytest

from pcc.frontends.source_tree import SourceError
from pcc.frontends.typescript.lowering import compile_source
from pcc.frontends.typescript.modules import read_import
from tests.functional.execution import HOST, NO_LIBRARY, UNAVAILABLE, c_object, execute, programs

PROGRAMS = Path(__file__).with_name("programs")
# Their objects refer to each other, which counting alone does not free.
CYCLIC = ("constructor_links", "errors_shown", "library_values", "typed_array_classes")
TARGETS = ("arm64-apple-macosx", "x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu")
native = pytest.mark.pcc_gate(unavailable=UNAVAILABLE)


def run(source, directory):
    return execute(compile_source(source, "a.ts", HOST), directory)


def test_tsconfig_paths_resolve_local_sources(tmp_path):
    """TypeScript module resolution, paths and file extension substitution."""
    (tmp_path / "tsconfig.json").write_text(
        '''{ // The most specific prefix wins.
          "compilerOptions": {"baseUrl": "./app", "paths": {
             "*": ["wrong/*"], "@/*": ["missing/*", "src/*"],
             "answer": ["src/answer.js"], /* exact match */
          },},
        }'''
    )
    src = tmp_path / "app/src"
    src.mkdir(parents=True)
    (src / "answer.ts").write_text("export const answer = 42;")
    (src / "index.ts").write_text("export {answer} from 'answer';")
    entry = src / "main.ts"
    entry.write_text("import {answer} from '@/index.js'; console.log(answer);")
    compile_source(entry.read_text(), str(entry), TARGETS[0], read_import)
    assert read_import("external", str(entry)) is None
    assert read_import("./answer.js", str(entry))[1] == str(src / "answer.ts")


@native
def test_local_imports_share_one_module_and_run_its_effects_once(tmp_path):
    """TypeScript Modules Reference, paths, baseUrl, extension substitution and directory modules."""
    config = tmp_path / "config"
    config.mkdir()
    (config / "base.json").write_text(
        '{"compilerOptions":{"baseUrl":"../lib","paths":{"*":["bad/*"],'
        '"unit/*":["missing/*","good/*"],"unit/exact":["answer.ts"]}}}'
    )
    (tmp_path / "tsconfig.json").write_text(
        '\ufeff{"extends":"./config/base",/*x*/"compilerOptions":{"module":"CommonJS"},}'
    )
    lib = tmp_path / "lib"
    (lib / "good").mkdir(parents=True)
    (lib / "bad/unit").mkdir(parents=True)
    (lib / "bad/unit/item.ts").write_text("throw Error('wrong pattern');")
    (lib / "good/exact.ts").write_text("throw Error('wrong priority');")
    (lib / "good/item.ts").write_text("console.log('init'); export const item = 40;")
    (lib / "answer.ts").write_text("export const delta = 1;")
    (lib / "extra.ts").write_text("export const extra = 1;")
    (lib / "good/index.ts").write_text("export {item} from './item.js';")
    entry = tmp_path / "main.ts"
    entry.write_text(
        "import './lib/good/item'; import {item} from 'unit/item';"
        "import {item as other} from './lib/good'; import {delta} from 'unit/exact';"
        "import {extra} from 'extra'; console.log(item + delta + extra, other);"
    )
    result = execute(compile_source(entry.read_text(), str(entry), HOST, read_import), tmp_path)
    assert (result.output, result.errors, result.status) == ("init\n42 40\n", "", 0)


@pytest.mark.pcc_gate(platforms=("darwin", "linux"))
def test_an_entry_symlink_and_a_cyclic_import_name_one_module(tmp_path):
    from pcc.frontends.typescript.modules import load_files

    actual = tmp_path / "actual.ts"
    actual.write_text("import './other.js';")
    (tmp_path / "other.ts").write_text("import './actual.js';")
    entry = tmp_path / "start.ts"
    entry.symlink_to(actual)
    files = load_files(entry.read_text(), str(entry), read_import)
    assert len(files) == 2
    assert files[0].links["./actual.js"] is files[1]


def test_source_lookup_obeys_module_mode_and_ignores_declarations(tmp_path):
    """TypeScript Modules Reference, extensionless imports and NodeNext format detection."""
    entry = str(tmp_path / "entry.ts")
    config = tmp_path / "tsconfig.json"
    config.write_text('{"compilerOptions":{"module":"NodeNext","paths":{"a/*-end":["./src/*"]}}}')
    (tmp_path / "src").mkdir()
    (tmp_path / "src/file.ts").write_text("export {};")
    (tmp_path / "src/types.d.ts").write_text("declare const value: number;")
    assert read_import("a/file-end", entry)[0] == "export {};"
    assert read_import("a/file", entry) is None
    assert read_import("./src/types.d.ts", entry) is None
    assert read_import("file", entry) is None
    (tmp_path / "package.json").write_text('{"type":"module"}')
    assert read_import("./src/file", entry) is None
    assert read_import("./src/file.js", entry)[0] == "export {};"
    assert read_import("./src/file", str(tmp_path / "entry.cts"))[0] == "export {};"


@native
def test_packages_export_runtime_sources_without_a_host_loader(tmp_path):
    """TypeScript Modules Reference, node_modules lookups and package.json exports."""
    (tmp_path / "tsconfig.json").write_text(
        '{"compilerOptions":{"module":"NodeNext","allowJs":true}}'
    )
    (tmp_path / "package.json").write_text('{"type":"module"}')
    package = tmp_path / "node_modules/@shapes/area"
    lib = package / "lib"
    lib.mkdir(parents=True)
    (package / "package.json").write_text(
        '{"type":"module","exports":{".":{"types":"./types.d.ts","import":"./lib/main.mjs",'
        '"require":"./lib/other.cjs"},"./ops/*":"./lib/*.js","./ops/private":null}}'
    )
    (package / "types.d.ts").write_text("declare const area: number;")
    (lib / "main.mts").write_text("export {square} from './square.js';")
    (lib / "square.js").write_text("export function square(n) { return n * n; }")
    (lib / "other.cts").write_text("export const marker = true;")
    (lib / "private.ts").write_text("export const hidden = 42;")
    (lib / "extra.ts").write_text("export const extra = 6;")
    legacy = tmp_path / "node_modules/increment"
    legacy.mkdir()
    (legacy / "package.json").write_text('{"main":"./impl.js"}')
    (legacy / "impl.ts").write_text("export const delta = 1;")
    entry = tmp_path / "app/main.ts"
    entry.parent.mkdir()
    entry.write_text(
        "import {square} from '@shapes/area'; import {extra} from '@shapes/area/ops/extra';"
        "import {delta} from 'increment'; console.log(square(extra) + extra * delta);"
    )
    outcome = execute(compile_source(entry.read_text(), str(entry), HOST, read_import), tmp_path)
    assert (outcome.status, outcome.output, outcome.errors) == (0, "42\n", "")
    assert read_import("@shapes/area", str(entry.with_suffix(".cts")))[1] == str(lib / "other.cts")
    for specifier in ("@shapes/area/ops/private", "@shapes/area/lib/private.js",
                      "@shapes/area/../area/lib/private.js", "node:fs"):
        assert read_import(specifier, str(entry)) is None


@native
def test_js_empty_if_evaluates_its_condition_and_keeps_the_else_branch(tmp_path):
    """ECMAScript EmptyStatement is a valid Statement in an IfStatement."""
    (tmp_path / "tsconfig.json").write_text('{"compilerOptions":{"allowJs":true}}')
    source = "let n = 0; if (++n === 1); else n = 9; if (false); else ++n; console.log(n);"
    (tmp_path / "branch.js").write_text(source)
    entry = str(tmp_path / "main.ts")
    result = execute(compile_source("import './branch.js';", entry, HOST, read_import), tmp_path)
    assert (result.status, result.output, result.errors) == (0, "2\n", "")
    with pytest.raises(SourceError, match="empty statement"):
        compile_source(source, entry, HOST)


def test_js_source_opt_in_and_declarations_never_replace_executable_code(tmp_path):
    """TSConfig allowJs and module file extension substitution."""
    entry = str(tmp_path / "main.ts")
    (tmp_path / "helper.js").write_text("export const n = 7")
    (tmp_path / "helper.d.ts").write_text("export declare const n: number")
    assert read_import("./helper.js", entry) is None
    (tmp_path / "tsconfig.json").write_text('{"compilerOptions":{"allowJs":true}}')
    assert read_import("./helper", entry)[0] == "export const n = 7"
    (tmp_path / "helper.ts").write_text("export const n = 13")
    assert read_import("./helper.js", entry)[0] == "export const n = 13"
    assert read_import("./helper.d.ts", entry) is None


def test_a_broken_project_diagnoses_the_configuration(tmp_path):
    """TypeScript TSConfig Reference, extends and paths."""
    config = tmp_path / "tsconfig.json"
    entry = str(tmp_path / "entry.ts")
    for invalid in ('{"extends":"./tsconfig"}', '{"compilerOptions":{"paths":{"a":"./a"}}}', '{/*'):
        config.write_text(invalid)
        with pytest.raises(ValueError, match="tsconfig.json"):
            read_import("a", entry)


@native
@pytest.mark.parametrize("name", programs(PROGRAMS, ".ts", "mathematics", "dates"))
def test_a_program_prints_what_node_prints(tmp_path, name, monkeypatch):
    monkeypatch.setenv("TZ", "UTC")
    path = PROGRAMS / (name + ".ts")
    outcome = execute(compile_source(path.read_text(), str(path), HOST, read_import), tmp_path, 2)
    expected = (PROGRAMS / (name + ".expected")).read_text()
    assert (outcome.output, outcome.errors, outcome.status) == (expected * 2, "", 0)
    assert name in CYCLIC or outcome.growth == (0, 0)


@native
@pytest.mark.parametrize("name", programs(PROGRAMS, ".js"))
def test_a_javascript_program_prints_what_node_prints(tmp_path, name):
    """Node changes the text of TypeScript functions before it runs them, and so these programs have no types."""
    path = PROGRAMS / (name + ".js")
    outcome = execute(compile_source(path.read_text(), str(path), HOST, read_import), tmp_path, 2)
    expected = (PROGRAMS / (name + ".expected")).read_text()
    assert (outcome.output, outcome.errors, outcome.status) == (expected * 2, "", 0)
    assert name in CYCLIC or outcome.growth == (0, 0)


@native
def test_text_that_only_the_running_program_knows_makes_no_function(tmp_path):
    """HostEnsureCanCompileStrings: this host has no compiler at run time."""
    source = """function attempt(make: () => unknown) { try { make() } catch (e: any) { console.log(e.name, e.message, e instanceof EvalError) } }
        const body = ["return", "1"].join(" "), make = Function
        attempt(() => new Function(body)); attempt(() => Function("a", body)); attempt(() => make("return 1"))"""
    outcome = run(source, tmp_path)
    line = "EvalError Code generation from strings disallowed for this context true\n"
    assert (outcome.output, outcome.errors, outcome.status) == (line * 3, "", 0)


@native
def test_functions_of_c_take_numbers_and_bytes(tmp_path):
    """Every kind of parameter and result, arguments after `...`, and what runs after the last statement."""
    library = c_object("library.c", "library.c", """
    #include <stdarg.h>
    signed char narrow(unsigned char a, signed char b, unsigned short c) { return a == 255 && b == -1 && c == 65535 ? -5 : 1; }
    long wide(long a, unsigned b, int c) { return a * 2 + b + c; }
    double half(float a, double b) { return (a + b) / 2; }
    int total(const unsigned char *bytes, long count) {
        int found = 0;
        while (bytes && count-- > 0) found += *bytes++;
        return found;
    }
    void fill(unsigned char *bytes, int value) { *bytes = value; }
    unsigned char kept[3] = {7, 8, 9};
    unsigned char *place(void) { return kept; }
    void turn(unsigned char *out, const unsigned char *units, long count) {
        while (count-- > 0) { *out++ = units[count * 2]; *out++ = units[count * 2 + 1]; }
    }
    double mixed(int count, ...) {
        va_list rest;
        double found = 0;
        va_start(rest, count);
        while (count-- > 0) { found = found * 10 + va_arg(rest, int); found += va_arg(rest, double); }
        va_end(rest);
        return found;
    }
    """)
    module = compile_source("""
import { argumentBytes, atEnd, call, format, inspect, platform, runJobs, textOf } from "pcc:system"
const bytes = new Uint8Array([1, 2, 3, 4])
console.log(call("narrow", "u8,i8,u16", "i8", 255, -1, 65535), call("wide", "i64,u32,i32", "i64", -(2 ** 50), 4294967295, -1),
  call("wide", "i64,u32,i32", "i64", 2 ** 53, 0, 0) === 2 ** 54, call("half", "f32,f64", "f64", 1.5, 2))
console.log(call("total", "bytes,i64", "i32", bytes, 4), call("total", "bytes,i64", "i32", bytes.subarray(1, 3), 2),
  call("total", "bytes,i64", "i32", null, 4), call("total", "bytes,i64", "i32", new DataView(bytes.buffer, 3), 1))
call("fill", "bytes,i32", "", bytes.subarray(2), 200); console.log(bytes, call("total", "address,i64", "i32", call("place", "", "address") + 1, 2))
console.log(call("mixed", "i32,...,i32,f64,i32,f64", "f64", 2, 1, 0.5, 2, 0.25), ["darwin", "linux", "win32"].includes(platform))
const turned = new ArrayBuffer(8); call("turn", "bytes,bytes,i64", "", turned, "a\\u1234\\u{1f600}", 4)
console.log(textOf(turned, 4) === "\\ude00\\ud83d\\u1234a", textOf(turned, 0) === "", textOf(turned, 3).length)
console.log(format("%s is %d", "a", 5, { b: "c" }), inspect({ a: { b: { c: { d: 1 } } } }), inspect({ a: { b: 1 } }, { depth: 0 }), inspect([[[[["deep"]]]]], { depth: null }), inspect("text"))
const given = new Uint8Array(argumentBytes()); console.log(given.length > 1, given[0] > 32, given[given.length - 1] === 0)
for (const wrong of [() => call("total", "bytes,i64", "i32", 5, 1), () => call("labs", "i64", "i64", 1e300), () => atEnd(1 as any),
  () => textOf(turned, 5), () => textOf(bytes as any, 1)])
  try { wrong() } catch (error) { console.log(String(error)) }
atEnd(() => { Promise.resolve().then(() => console.log("inside")); runJobs(); console.log("last") })
Promise.resolve().then(() => console.log("job"))
console.log("main")
""", "a.ts", HOST)
    outcome = execute(module, tmp_path, 1, objects=(library,))
    assert (outcome.output, outcome.errors, outcome.status) == ("""-5 -2251795518717954 true 1.75
10 5 0 4
Uint8Array(4) [ 1, 2, 200, 4 ] 17
17.25 true
true true 3
a is 5 { b: 'c' } { a: { b: { c: [Object] } } } { a: [Object] } [
  [
    [ [ [ 'deep' ] ] ]
  ]
] 'text'
true true true
TypeError: number 5 has no bytes for a function of C
RangeError: not a whole number for a function of C: 1e+300
TypeError: number 1 is not a function
RangeError: textOf reads units of an ArrayBuffer
RangeError: textOf reads units of an ArrayBuffer
main
job
inside
last
""", "", 0)
    assert outcome.growth == (0, 0)


@native
@pytest.mark.parametrize("name, order", [("a.cjs", "end job"), ("a.ts", "job end")])
def test_the_end_of_a_commonjs_program_comes_before_its_jobs(name, order, tmp_path):
    (tmp_path / "b.ts").write_text(
        'import { atEnd, runJobs } from "pcc:system"; const log: string[] = []; export { log, log as "module.exports" }\n'
        'atEnd(() => { log.push("end"); runJobs(); console.log(log.join(" ")) })')
    source = ('const log = require("./b.ts")' if name == "a.cjs" else 'import { log } from "./b.ts"')
    module = compile_source(source + '; Promise.resolve().then(() => log.push("job"))', str(tmp_path / name), HOST, read_import)
    outcome = execute(module, tmp_path)
    assert (outcome.output, outcome.errors, outcome.status) == (order + "\n", "", 0)


@pytest.mark.parametrize("source", [
    'import { call } from "pcc:system"; const name: any = "f"; call(name, "", "")',
    'import { call } from "pcc:system"; call("f", "i32", "")', 'import { call } from "pcc:system"; call("f", "i33", "", 1)',
    'import { call } from "pcc:system"; call("f", "", "bytes")', 'import { calls } from "pcc:system"; calls()'])
def test_a_wrong_call_of_c_is_an_error_in_the_source(source):
    with pytest.raises(SourceError):
        compile_source(source, "a.ts", TARGETS[0])


@native
def test_the_context_goes_along_with_what_waits_for_a_promise(tmp_path):
    """What the program sets while a function waits is not what the function finds afterwards."""
    outcome = run("""
import { context, setContext } from "pcc:system"
const log: string[] = []
const note = (place: string) => log.push(place + "=" + context())
async function work(name: string) {
  note(name + 1)
  await null
  note(name + 2)
  setContext(name + "'s own")
  await { then(done: (value: number) => void) { note(name + 3); Promise.resolve(1).then(done) } }
  note(name + 4)
}
function within(value: string, action: () => any) { const before = setContext(value); const found = action(); setContext(before); return found }
const both = Promise.all([within("A", () => work("a")), within("B", () => work("b"))])
let open = (value: number) => {}
const gate = new Promise<number>(resolve => { open = resolve })
within("C", () => gate.then(() => note("then")))
within("D", () => open(1))
setContext("main")
both.then(() => { note("all"); console.log(log.join(" ")) })
""", tmp_path)
    assert outcome.errors == ""
    assert outcome.output == (
        "a1=A b1=B a2=A b2=B then=C a3=a's own b3=b's own a4=a's own b4=b's own all=main\n")


@native
@pytest.mark.parametrize("collection, status", [("WeakMap", 0), ("Map", 99)])
def test_an_entry_of_a_weak_map_ends_with_its_key(tmp_path, monkeypatch, collection, status):
    """The memory of the observer is too small for all of these entries at once. That of the runtime is not."""
    monkeypatch.delenv("PCC_RUNTIME_ARCHIVE", raising=False)
    outcome = run(f"""
const kept = new {collection}<object, number[]>()
let found = 0
for (let i = 0; i < 200000; i++) {{
  const key = {{ i }}
  kept.set(key, [i, i + 1, i + 2])
  found += kept.get(key)![1] - i
}}
console.log(found)
""", tmp_path)
    assert (outcome.status, outcome.output) == (status, "200000\n" if status == 0 else "")


@native
@pytest.mark.parametrize("zone, output", [
    ("America/New_York", "300 240 2024-03-10T07:30:00.000Z 2024-11-03T05:30:00.000Z 2024-03-10T07:00:00.000Z\n"),
    ("Asia/Kolkata", "-330 -330 2024-03-09T21:00:00.000Z 2024-11-02T20:00:00.000Z 2024-03-09T20:30:00.000Z\n"),
])
@pytest.mark.pcc_gate(unavailable=NO_LIBRARY)
def test_local_times_follow_the_time_zone(tmp_path, monkeypatch, zone, output):
    """New York has no 02:30 on the first of these days, and 01:30 twice on the second one."""
    monkeypatch.setenv("TZ", zone)
    outcome = run("""
const winter = new Date(2024, 0, 1), summer = new Date(2024, 6, 1)
console.log(winter.getTimezoneOffset(), summer.getTimezoneOffset(), new Date(2024, 2, 10, 2, 30).toISOString(),
  new Date(2024, 10, 3, 1, 30).toISOString(), new Date("2024-03-10T02:00:00").toISOString())
""", tmp_path)
    assert (outcome.output, outcome.errors) == (output, "")


@native
@pytest.mark.pcc_gate(unavailable=NO_LIBRARY)
def test_the_clock_and_random_numbers(tmp_path):
    started = int(time.time() * 1000)
    outcome = run("const start = " + str(started) + """
const ages = [Date.now(), new Date().getTime()].map((now) => now - start)
console.log(ages.every((age) => age >= 0 && age < 300000))
const found = Array.from({ length: 2000 }, () => Math.random())
console.log(found.every((x) => x >= 0 && x < 1), new Set(found).size > 1990,
  Math.abs(found.reduce((a, b) => a + b, 0) / 2000 - 0.5) < 0.05)
""", tmp_path)
    assert (outcome.output, outcome.errors) == ("true\ntrue true true\n", "")


@native
def test_a_long_async_function_compiles(tmp_path):
    """What follows each `await` is nested in what comes before it."""
    lines = "".join(f"  total += await next({index})\n" for index in range(400))
    outcome = run(f"const next = async (n: number) => n\nasync function all() {{\n  let total = 0\n{lines}"
                  "  return total\n}\nall().then(console.log)", tmp_path)
    assert (outcome.output, outcome.errors, outcome.growth) == ("79800\n", "", (0, 0))


@native
@pytest.mark.parametrize("source, message", [
    ("let f; f()", "TypeError: f is not a function"),
    ("const o = { a: {} }; o.a.b.c", "TypeError: Cannot read properties of undefined (reading 'c')"),
    ("throw new RangeError('mine')", "RangeError: mine"),
    ("try { throw 1 } finally { console.log('last') }", "1"),
    ("f(); function f() { return x } const x = 1", "ReferenceError: Cannot access 'x' before initialization"),
    ("async function f() { await 1; throw new Error('nobody waits') } f().then(() => {})", "Error: nobody waits"),
])
def test_an_uncaught_error_ends_the_program(tmp_path, source, message):
    outcome = run("console.log('start'); " + source, tmp_path)
    assert (outcome.status, outcome.errors) == (1, f"Uncaught {message}\n")
    assert outcome.output.startswith("start\n")


@native
@pytest.mark.parametrize("source, slug", [
    ("console.log([1].values())", "console-object"),
    ("console.log([TypeError])", "console-object"),
    ("const name = 'toLocale' + 'String'; (new Date(0) as any)[name]()", "builtin-method"),
    ("const name = 'loc' + 'aleCompare'; console.log('a'[name]('b'))", "builtin-method"),
    ("const math: any = Math, name = 'hy' + 'pot'; console.log(math[name])", "builtin"),
    ("const kind: any = Array; console.log(kind.fromAsync([]))", "builtin"),
    ("const kind: any = Object; kind.keys = () => 1", "builtin"),
    ("const kind: any = Array; kind.prototype.last = () => 1", "builtin"),
    ("console.log(Object.getOwnPropertyNames(Promise))", "builtin"),
    ("console.log(async function () {}.constructor)", "builtin"),
    ("const name = 'getBig' + 'Int64'; (new DataView(new ArrayBuffer(8)) as any)[name](0)", "bigint"),
    ("new ArrayBuffer(8, { maxByteLength: 16 })", "builtin"),
    ("new WeakMap<any, any>().set(new Map(), 1)", "weak-key"),
    ("new WeakSet<any>().add(Promise.resolve())", "weak-key"),
    ("const name = 'copy' + 'Within'; ([1, 2] as any)[name](0, 1)", "builtin-method"),
])
def test_what_shows_only_at_run_time_stops_the_program(tmp_path, source, slug):
    outcome = run("try {" + source + "} catch { console.log('caught') }", tmp_path)
    assert (outcome.status, outcome.output) == (1, "")
    assert outcome.errors.startswith(f"typescript.unsupported.{slug}: ")


@native
def test_regexp_literals_execute_on_utf16_and_keep_their_own_state(tmp_path):
    """ECMA-262 22.2.7.2 RegExpBuiltinExec and 22.2.2.3.1 RepeatMatcher."""
    source = r"""
function fresh() { return /a+/g; }
const r = fresh();
console.log(/a+/.test('a'), r instanceof RegExp, r === fresh(), r.source, r.flags);
const first = r.exec("🐝aaa-baa");
console.log(first[0], first.index, first.input, first.groups, r.lastIndex);
console.log(r.test("🐝aaa-baa"), r.lastIndex, r.test("🐝aaa-baa"), r.lastIndex);
const sticky = /[a-c]+\d+?/y;
sticky.lastIndex = 1;
console.log(sticky.exec("!abc123")[0], sticky.lastIndex, sticky.test("!abc123"), sticky.lastIndex);
console.log(/a*ab/.exec("aaaab")[0], /a+?a/.exec("aaa")[0], /b|ab/.exec("ab")[0], /a|ab/.exec("ab")[0]);
console.log(/^[^\s]+$/.test("x y"), /^x.y$/s.test("x\ny"), /^x.y$/.test("x\ny"), /^ok$/m.test("a\nok\nb"));
console.log(/\b[A-Z]?\w+\b/.exec("!Test_8!")[0], /\.\d+$/.test("v.12"), /^\D\S\W$/.test("a9!"));
const literal = /x*/g;
console.log(literal.exec("abc")[0].length, literal.lastIndex, literal.toString());
const plain = new RegExp("x+", "ms");
plain.lastIndex = 2;
console.log(plain.exec("xx")[0], plain.lastIndex, plain.flags);
"""
    result = execute(compile_source(source, "regular.ts", HOST), tmp_path, 2)
    expected = ("true true false a+ g\n"
                "aaa 2 🐝aaa-baa undefined 5\ntrue 9 false 0\nabc1 5 false 0\n"
                "aaaab aa ab a\nfalse true false true\nTest_8 true true\n0 0 /x*/g\nxx 2 ms\n")
    assert (result.status, result.output, result.errors) == (0, expected * 2, "")
    assert result.growth == (0, 0)


@native
def test_unmapped_arguments_use_actual_calls_and_the_nearest_ordinary_function(tmp_path):
    """ECMA-262 CreateUnmappedArgumentsObject and FunctionDeclarationInstantiation."""
    source = """
function f(value = arguments.length, ...rest) {
  const see = () => arguments;
  function nested() { return arguments.length; }
  console.log(value, arguments.length, nested(7, 8), see() === arguments, Array.isArray(arguments));
  arguments[0] = 9;
  value = 42;
  if (rest.length) rest[0] = 88;
  return see;
}
console.log(f.length, f()().length);
const get = f(undefined, 2, 3, 4);
const a = get();
console.log(Object.keys(a).join(), a[0], a[1], [...a].join(), a === get());
a.length = 2;
console.log(Array.from(a).join(), a[3], a[Symbol.iterator] === Array.prototype.values);
try { a.callee } catch (err) { console.log(err instanceof TypeError) }
class Sample {
  constructor() { this.n = arguments.length }
  count(x) { return arguments.length }
}
const sample = new Sample(0, 1, 2);
const call = sample.count;
console.log(sample.n, sample.count(), sample.count(undefined), call(...[1,2,3,4,5]));
function original() { return arguments.length }
console.log(original(1,2), original.length, original.apply(null, a));
"""
    outcome = execute(compile_source(source, "args.ts", HOST), tmp_path, 2)
    expected = ("0 0 2 true false\n0 0\n4 4 2 true false\n"
                "0,1,2,3 9 2 9,2,3,4 true\n9,2 4 true\ntrue\n3 0 1 5\n2 0 2\n")
    assert (outcome.status, outcome.output, outcome.errors) == (0, expected * 2, "")
    assert outcome.growth == (0, 0)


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
    ("await 1; export {}", "async", 1),
    ("for await (const x of [1]) ; export {}", "async", 1),
    (r"/[a--b]/v.test('a')", "regular-expression", 1),
    ("@dec class A {}", "decorator", 1),
    ("import { a } from './a.ts'; a()", "import", 10),
    ("console.log(tag`a`)", "tagged-template", 13),
    ("'a'.localeCompare('b')", "builtin-method", 1),
    ("Math.hypot(1)", "builtin", 1),
    ("fetch('x')", "global", 1),
    ("() => arguments.length", "arguments", 7),
    ("class A {} class B extends A { constructor() { super(); return { a: 1 } } }", "constructor-result", 57),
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
