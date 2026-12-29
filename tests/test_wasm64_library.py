"""The C library and the JavaScript host of wasm64 programs.

References: C17 7.12 (mathematics), 7.21 (input) and 7.22 (utilities);
POSIX.1-2017 fcntl, sigaction, sigprocmask and poll; the Linux x86-64 system
call numbers and structure layouts. The numbers of ``fma`` are those of
CPython's ``math.fma``, which calls the system's C library.
"""

import json
import math
import random
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.backend.wasm64_link import link_wasm64
from pcc.backend.c_library_divisions import division_object
from pcc.backend.c_library_names import library_aliases
from pcc.backend.wasm64_program import HOST_FUNCTIONS
from pcc.driver.cli_core import cli_main
from tests.wasm64_host import HOST, UNAVAILABLE, call_exports, run_script

TARGET = "wasm64-unknown-unknown"
RUNTIME = Path(__file__).resolve().parents[1] / "pcc" / "runtime"
pytestmark = pytest.mark.pcc_gate(unavailable=UNAVAILABLE)


def bits(value: float) -> int:
    return struct.unpack("<q", struct.pack("<d", value))[0]


def number(pattern: int) -> float:
    return struct.unpack("<d", struct.pack("<q", pattern))[0]


def runtime_objects(directory, *names):
    """The runtime modules as objects, compiled as the archive's build does."""
    from pcc.frontends.python.owned_runtime_build import _compile_runtime_module, runtime_ir_passes
    from pcc.ir.optimization.driver import optimize_ir

    objects = []
    for name in names:
        path = directory / (name + ".ll")
        _compile_runtime_module(name, str(RUNTIME / "py" / (name + ".py")), str(path), TARGET)
        text = optimize_ir(path.read_text(), runtime_ir_passes(str(RUNTIME)))
        objects.append((name, emit_owned_object(text, TARGET)))
    return objects


@pytest.fixture(scope="module")
def mathematics(tmp_path_factory):
    wrappers = [f'target triple = "{TARGET}"']
    for name, kind, count in (("fma", "double", 3), ("remainder", "double", 2), ("fmal", "double", 3)):
        types = ", ".join([kind] * count)
        wrappers.append(f"declare {kind} @{name}({types})")
        wrappers.append(f"define i64 @{name}_bits({', '.join(f'i64 %a{i}' for i in range(count))}) {{")
        wrappers += [f"  %x{i} = bitcast i64 %a{i} to {kind}" for i in range(count)]
        wrappers.append(f"  %r = call {kind} @{name}({', '.join(f'{kind} %x{i}' for i in range(count))})")
        wrappers += [f"  %b = bitcast {kind} %r to i64", "  ret i64 %b", "}"]
    wrappers.append("""
declare double @remquo(double, double, ptr)
define i64 @quotient_bits(i64 %a, i64 %b) {
  %room = alloca i32
  %x = bitcast i64 %a to double
  %y = bitcast i64 %b to double
  %rest = call double @remquo(double %x, double %y, ptr %room)
  %quotient = load i32, ptr %room
  %wide = sext i32 %quotient to i64
  ret i64 %wide
}
declare float @nextafterf(float, float)
define i64 @next_bits(i64 %a, i64 %b) {
  %n = trunc i64 %a to i32
  %m = trunc i64 %b to i32
  %x = bitcast i32 %n to float
  %y = bitcast i32 %m to float
  %r = call float @nextafterf(float %x, float %y)
  %s = bitcast float %r to i32
  %w = zext i32 %s to i64
  ret i64 %w
}
declare { i32, i32 } @div(i32, i32)
define i64 @divided(i64 %a, i64 %b) {
  %n = trunc i64 %a to i32
  %m = trunc i64 %b to i32
  %both = call { i32, i32 } @div(i32 %n, i32 %m)
  %q = extractvalue { i32, i32 } %both, 0
  %r = extractvalue { i32, i32 } %both, 1
  %wide = sext i32 %q to i64
  %rest = sext i32 %r to i64
  %scaled = mul i64 %wide, 1000
  %sum = add i64 %scaled, %rest
  ret i64 %sum
}
""")
    objects = runtime_objects(tmp_path_factory.mktemp("math"), "freestanding_c_math", "freestanding_libc_numeric",
                              "freestanding_errno")
    # What the module's other functions need and none of these calls reaches.
    from pcc.backend.wasm64_link import WasmInput
    defined, wanted = set(), set()
    for _name, data in objects:
        for symbol in WasmInput(data, "object").symbols:
            (wanted if symbol.undefined else defined).add(symbol.name)
    archive = {name: ("division", division_object(TARGET)) for name in ("div",)}
    unit = ("wrappers", emit_owned_object("\n".join(wrappers), TARGET))
    exports = ["fma_bits", "fmal_bits", "remainder_bits", "quotient_bits", "next_bits", "divided"]
    return link_wasm64([unit, *objects], exports, archive=archive, aliases=library_aliases(),
                       host_functions=HOST_FUNCTIONS | (wanted - defined))


def test_fma_rounds_once(mathematics, tmp_path):
    source = random.Random(20261230)
    def draw(spread):
        return math.ldexp(source.choice((-1, 1)) * source.uniform(0.5, 1), source.randint(-spread, spread))
    triples = [(1e308, 10.0, -math.inf), (0.0, 5.0, -0.0), (2.0, 3.0, -6.0), (1 + 2**-52, 1 - 2**-52, -1.0)]
    for round_ in range(1500):
        spread = (3, 60, 500)[round_ % 3]
        x, y = draw(spread), draw(spread)
        z = draw(spread) if round_ % 4 else -x * y * (1 + source.randint(-2, 2) * 2**-52)
        triples.append((x, y, z))
        # Products near the end of the subnormal range lose one bit or more.
        x = math.ldexp(source.uniform(0.5, 1), -500 - source.randint(0, 20))
        y = math.ldexp(source.uniform(-1, 1), -source.randint(505, 540))
        triples.append((x, y, math.ldexp(source.uniform(-1, 1), -source.randint(1040, 1074))))
    expected = []
    for triple in triples:
        try:
            expected.append(bits(math.fma(*triple)))
        except OverflowError:
            expected.append(None)
    calls = [("fma_bits", tuple(map(bits, triple))) for triple in triples]
    answers = call_exports(mathematics, calls + [("fmal_bits", calls[3][1])], tmp_path)
    wrong = [(triple, number(got)) for triple, got, want in zip(triples, answers, expected)
             if want is not None and got != want]
    assert wrong == []
    # long double is double here, so its functions are the same ones.
    assert answers[-1] == expected[3]


def test_remainders_steps_and_quotients(mathematics, tmp_path):
    source = random.Random(7)
    pairs = [(source.uniform(-1e6, 1e6), source.uniform(-50, 50)) for _ in range(300)] + [(5.0, 2.0), (7.0, 2.0), (1e300, 3.0)]
    calls = [("remainder_bits", tuple(map(bits, pair))) for pair in pairs]
    assert call_exports(mathematics, calls, tmp_path) == [bits(math.remainder(*pair)) for pair in pairs]
    answers = call_exports(mathematics, [("quotient_bits", tuple(map(bits, pair))) for pair in pairs[:-1]], tmp_path)
    for (value, divisor), got in zip(pairs, answers):
        whole = round((value - math.remainder(value, divisor)) / divisor)
        assert abs(got) % 8 == abs(whole) % 8 and (got == 0 or (got < 0) == (whole < 0)), (value, divisor)
    infinity, largest, one, least = 0x7F800000, 0x7F7FFFFF, 0x3F800000, 1
    steps = [((infinity, 0), largest), ((one, 0), one - 1), ((one, infinity), one + 1), ((0, one), least),
             ((largest, infinity), infinity), ((least, 0), 0), ((0x00800000, 0), 0x007FFFFF)]
    assert call_exports(mathematics, [("next_bits", pair) for pair, _ in steps], tmp_path) == [end for _, end in steps]
    assert call_exports(mathematics, [("divided", (-17, 5)), ("divided", (17, -5))], tmp_path) == [-3002, -2998]


HANDLERS = """
@seen = global i64 0
define void @handler(i32 %number) {
  %old = load i64, ptr @seen
  %scaled = mul i64 %old, 100
  %wide = zext i32 %number to i64
  %sum = add i64 %scaled, %wide
  store i64 %sum, ptr @seen
  ret void
}
define void @detailed(i32 %number, ptr %information, ptr %context) {
  %told = load i32, ptr %information
  call void @handler(i32 %number)
  call void @handler(i32 %told)
  ret void
}
define i64 @handler_address() {
  %address = ptrtoint ptr @handler to i64
  ret i64 %address
}
define i64 @detailed_address() {
  %address = ptrtoint ptr @detailed to i64
  ret i64 %address
}
define i64 @told() {
  %value = load i64, ptr @seen
  store i64 0, ptr @seen
  ret i64 %value
}
"""


def host_answers(tmp_path, steps):
    """What a script that has ``exports``, ``call`` and ``room`` adds to ``out``."""
    module = link_wasm64([("unit", emit_owned_object(f'target triple = "{TARGET}"\n' + HANDLERS, TARGET))],
                         ["handler_address", "detailed_address", "told"])
    (tmp_path / "module.wasm").write_bytes(module)
    script = tmp_path / "steps.mjs"
    script.write_text(f"""
import fs from 'node:fs';
import {{ instantiate, ExitStatus }} from {json.dumps(HOST.as_uri())};
const source = fs.readFileSync(new URL('module.wasm', import.meta.url));
const {{ exports, host }} = await instantiate(source, {{ files: {{ '/data/one': 'text' }}, stdin: 'typed' }});
const call = (...words) => host.call(...words, 0, 0, 0, 0, 0);
const room = call(9, 0, 4096, 3, 34, -1);
const out = [];
const word = (at) => Number(host.data.getBigInt64(room + at, true));
const half = (at) => host.data.getInt32(room + at, true);
const path = (text, at = 2048) => {{ host.bytes.set(new TextEncoder().encode(text + '\\0'), room + at); return room + at; }};
{steps}
console.log(JSON.stringify(out));
""")
    done = run_script(script)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout)


def test_signals_of_the_program_to_itself(tmp_path):
    assert host_answers(tmp_path, """
const action = (number, handler, flags) => {
  host.bytes.fill(0, room, room + 32);
  host.data.setBigUint64(room, handler, true);
  host.data.setBigUint64(room + 8, BigInt(flags), true);
  return call(13, number, room, room + 32, 8);
};
out.push(action(10, exports.handler_address(), 0), word(32), call(234, 1, 1, 10), Number(exports.told()));
out.push(action(12, exports.detailed_address(), 4), call(62, 1, 12), Number(exports.told()));
// Blocked, pending, then delivered when the mask lets it through.
host.data.setBigUint64(room, 1n << 9n, true);
out.push(call(14, 0, room, 0, 8), call(62, 1, 10), Number(exports.told()), call(127, room + 64, 8), word(64));
out.push(call(14, 1, room, 0, 8), Number(exports.told()), call(127, room + 64, 8), word(64));
// Ignored, reset after one, another process, no such signal, and the default end.
out.push(action(10, 1n, 0), call(62, 1, 10), Number(exports.told()));
out.push(action(10, exports.handler_address(), 0x80000000), call(62, 1, 10), Number(exports.told()));
out.push(call(62, 77, 10), call(62, 1, 65), action(9, 1n, 0));
try { call(62, 1, 10); } catch (error) { out.push(error instanceof ExitStatus ? error.status : String(error)); }
""") == [0, 0, 0, 10, 0, 0, 1212, 0, 0, 0, 0, 512, 0, 10, 0, 0, 0, 0, 0, 0, 0, 10, -3, -22, -22, 138]


def test_descriptors_directories_and_waiting(tmp_path):
    assert host_answers(tmp_path, """
const file = call(2, path('/data/one'), 1024 | 1 | 524288);
out.push(call(72, file, 1), call(72, file, 3), call(72, file, 2, 0), call(72, file, 1));
const copy = call(72, file, 1030, 10);
out.push(copy, call(72, copy, 1), call(3, copy), call(72, copy, 1), call(3, copy));
// Appending, after which the flag goes away.
host.bytes.set([33], room); out.push(call(1, file, room, 1), call(72, file, 4, 0), call(72, file, 3));
out.push(call(80, path('/data')), call(79, room, 64), host.text(room), call(21, path('one')), call(80, path('one')), call(80, path('/no')));
out.push(call(90, path('one'), 0o600), call(4, path('one'), room), half(24) & 0o777, word(48));
// Input is ready, a file is ready, an unknown descriptor is an error, and time passes otherwise.
const watch = (...entries) => entries.forEach(([number, events], index) => {
  host.data.setInt32(room + index * 8, number, true); host.data.setInt16(room + index * 8 + 4, events, true); });
watch([0, 1], [file, 4], [99, 1], [-1, 1]);
out.push(call(7, room, 4, 0), host.data.getInt16(room + 6, true), host.data.getInt16(room + 14, true), host.data.getInt16(room + 22, true));
watch([-1, 1]);
const start = performance.now(); out.push(call(7, room, 1, 20), performance.now() - start >= 19);
out.push(call(33, file, 20), call(33, 99, 21), call(32, 99), call(0, 0, room, 64), host.bytes[room]);
""") == [1, 1025, 0, 0, 10, 1, 0, -9, -9, 1, 0, 1, 0, 6, "/data", 0, -20, -2, 0, 0, 0o600, 5,
          3, 1, 4, 32, 0, True, 20, -9, -9, 5, ord("t")]


C_PROGRAM = r"""
#define _GNU_SOURCE
#include <errno.h>
#include <dirent.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <time.h>
#include <unistd.h>
#include <wchar.h>
static void last(void) { fflush(stdout); }
int main(void) {
  int a = 0, b = 0, n; double d = 0; float f = 0; char w[16]; unsigned char k = 0;
  n = scanf("%d,%i %15s", &a, &b, w); printf("%d %d %d %s\n", n, a, b, w);
  n = scanf("%lf%f%2d%*3d%2hhu", &d, &f, &a, &k); printf("%d %g %g %d %d\n", n, d, f, a, k);
  n = scanf("%d", &a); printf("%d %c\n", n, getchar());
  char t[32] = "one, two;;three", *part = t, *item;
  while ((item = strtok(part, ",; ")) != 0) { printf("<%s>", item); part = 0; }
  char *copy = strndup("abcdef", 4); printf(" %s %d %s\n", copy, strcasecmp("HeLLo", "hello"), strcasestr("A Needle", "NEED")); free(copy);
  errno = 0; f = strtof("1e60", 0); printf("%g %d %g\n", f, errno == ERANGE, strtof("0.1", 0));
  div_t q = div(-17, 5); lldiv_t l = lldiv(1LL << 40, 1000); printf("%d %d %lld %lld\n", q.quot, q.rem, l.quot, l.rem);
  wchar_t wide[16]; mbstowcs(wide, "h\303\251llo", 16); printf("%zu %d %td\n", wcslen(wide), (int)wide[1], wcschr(wide, L'o') - wide);
  fputws(wide, stdout); putwchar(L'\n');
  time_t moment = 951827696; printf("%s", asctime(gmtime(&moment)));
  struct tm date = { .tm_year = 124, .tm_mon = 13, .tm_mday = 31, .tm_hour = 25 }; printf("%ld %d %d\n", (long)timegm(&date), date.tm_mon, date.tm_mday);
  char where[] = "/tmp/pccXXXXXX", path[64]; mkdtemp(where); snprintf(path, sizeof path, "%s/f", where);
  FILE *file = fopen(path, "w+"); fputs("first line\nsecond\n", file); rewind(file);
  char *line = 0; size_t room = 0; long size = getline(&line, &room, file); fpos_t place; fgetpos(file, &place);
  long next = getline(&line, &room, file); fsetpos(file, &place); printf("%ld %ld %c\n", size, next, fgetc(file)); fclose(file); free(line);
  DIR *listing = opendir(where); struct dirent *entry; n = 0; while ((entry = readdir(listing))) n += strcmp(entry->d_name, "f") ? 1 : 10; closedir(listing);
  printf("%d %d %d\n", n, unlink(path), rmdir(where));
  dprintf(1, "%s %d\n", "direct", 7); printf("%d\n", raise(SIGCHLD)); at_quick_exit(last); quick_exit(3);
}
"""
C_INPUT = "12,0x1F word\n1.5e3 -.25 1234567\nx"
C_OUTPUT = """3 12 31 word
4 1500 -0.25 12 67
0 x
<one><two><three> abcd 0 Needle
inf 1 0.1
-3 -2 1099511627 776
5 233 4
h\u00e9llo
Tue Feb 29 12:34:56 2000
1741050000 2 4
11 7 s
12 0 0
direct 7
0
"""

CPP_PROGRAM = r"""
#include <cstdio>
#include <stdexcept>
#include <string>
struct Part { const char *name; Part(const char *n) : name(n) {} ~Part() { std::printf("end %s\n", name); } };
static Part whole("static");
thread_local Part own("thread");
static int deep(int n) { Part here("frame"); if (n == 0) throw std::out_of_range("bottom"); return deep(n - 1); }
int main() {
  std::printf("%s\n", own.name);
  try { deep(1); } catch (const std::exception &error) { std::string text(error.what()); std::printf("caught %s\n", text.c_str()); }
}
"""
CPP_OUTPUT = "thread\nend frame\nend frame\ncaught bottom\nend thread\nend static\n"

UNCAUGHT_PROGRAM = "#include <cstdio>\nstruct S { S() { std::puts(\"starts\"); throw 7; } };\nstatic S s;\nint main() { std::puts(\"no\"); }\n"

THREADS_PROGRAM = """import asyncio
import pcc.virtual_thread as vt

log = []

def fetch(name: str, delay: int) -> str:
    vt.sleep_current(delay)
    log.append(name)
    return name.upper()

with vt.scope(timeout=5) as scope:
    first = scope.spawn(fetch, "first", 30)
    second = scope.spawn(fetch, "second", 10)
print(first.result(), second.result(), log)

async def work(name, delay):
    await asyncio.sleep(delay)
    return name

async def main():
    print(await asyncio.gather(work("a", 0.02), work("b", 0.01)))
    try:
        await asyncio.wait_for(work("late", 5), 0.01)
    except TimeoutError:
        print("timed out")

asyncio.run(main())
"""


@pytest.mark.integration
@pytest.mark.parametrize("name, text, given, status, output", [
    ("library.c", C_PROGRAM, C_INPUT, 3, C_OUTPUT),
    ("objects.cpp", CPP_PROGRAM, "", 0, CPP_OUTPUT),
    ("uncaught.cpp", UNCAUGHT_PROGRAM, "", 134, "starts\n"),
    ("waits.py", THREADS_PROGRAM, "", 0, "FIRST SECOND ['second', 'first']\n['a', 'b']\ntimed out\n"),
], ids=lambda value: value if isinstance(value, str) and value.endswith((".c", ".cpp", ".py")) else "")
def test_programs_that_link_the_runtime(name, text, given, status, output, tmp_path):
    source, script = tmp_path / name, tmp_path / "program.mjs"
    source.write_text(text, encoding="utf-8")
    assert cli_main(["--target", TARGET, str(source), "-o", str(script)]) == 0
    done = run_script(script, input=given)
    assert (done.returncode, done.stdout) == (status, output), done.stderr[-2000:]


@pytest.mark.integration
def test_compression_without_a_system_library(tmp_path):
    source, script = Path(__file__).parent / "fixtures/native/zlib_streams.py", tmp_path / "program.mjs"
    reference = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, check=True)
    assert cli_main(["--target", TARGET, str(source), "-o", str(script)]) == 0
    done = run_script(script)
    assert (done.returncode, done.stdout) == (0, reference.stdout), done.stderr[-2000:]


def test_only_the_wasm64_library_binds_public_c_names():
    from pcc.frontends.python.pipeline_freestanding import freestanding_allowed_external_symbols

    source = "from pcc.extern import c_double, extern\n__pcc_freestanding__ = True\n%s\nexp = extern(\"exp\", (%s,), c_double)\n"
    marker = "__pcc_c_library__ = True"
    assert "exp" in freestanding_allowed_external_symbols(source % (marker, "c_double"))
    assert "exp" not in freestanding_allowed_external_symbols(source % ("", "c_double"))
    assert "exp" not in freestanding_allowed_external_symbols(source % (marker, "c_int64"))
