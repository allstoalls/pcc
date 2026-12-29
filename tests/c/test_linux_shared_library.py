"""Shared libraries that pcc builds, opened by programs that pcc builds.

The programs are static and use the owned runtime's loader. The host's own
loader opens the same files as a second opinion on the image format.
"""

import ctypes
import os
import platform
import struct
import subprocess
from pathlib import Path

import pytest

_HOST = os.sys.platform.startswith("linux") and platform.machine() in ("x86_64", "aarch64")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.pcc_gate(unavailable=None if _HOST else "requires owned Linux shared libraries"),
]

LIBRARY = """
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
int value = 4;
static int calls;
char zeros[70000];
char *inside = &zeros[60000];
static const char *const names[] = {"zero", "one", "two"};
int add(int a, int b) { return a + b; }
int count(void) { return ++calls + *inside + zeros[69999]; }
const char *name(int index) { return names[index]; }
char *copy_of(const char *text) { return strcpy(malloc(strlen(text) + 1), text); }
int apply(int (*function)(int), int argument) { return function(argument) + 1; }
double half(double number) { return number * 0.5; }
int say(const char *text) { return printf("library: %s\\n", text); }
__attribute__((constructor)) static void start(void) { puts("start"); }
__attribute__((destructor)) static void stop(void) { puts("stop"); }
"""

PROGRAM = """
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static int triple(int number) { return number * 3; }
static void *open_it(const char *path, int flags) {
    void *library = dlopen(path, flags);
    if (!library) printf("refused: %s\\n", dlerror());
    return library;
}
static void *find(void *library, const char *name) {
    void *address = dlsym(library, name);
    if (!address) printf("absent: %s\\n", dlerror());
    return address;
}
static void use(const char *path) {
    void *library = open_it(path, RTLD_NOW);
    if (!library) return;
    int *value = (int *)find(library, "value");
    int (*count)(void) = (int (*)(void))find(library, "count");
    char *copy = ((char *(*)(const char *))find(library, "copy_of"))("text");
    printf("%d %d %s\\n", ((int (*)(int, int))find(library, "add"))(3, 4), *value,
           ((const char *(*)(int))find(library, "name"))(2));
    printf("%d %s %d\\n", ((int (*)(int (*)(int), int))find(library, "apply"))(triple, 5), copy,
           (int)(((double (*)(double))find(library, "half"))(5.0) * 10));
    free(copy);
    ((int (*)(const char *))find(library, "say"))("hello");
    printf("%d %d\\n", count(), count());
    *value = 9;
    find(library, "calls");
    if (dlerror()) puts("an error is reported once");
    void *again = open_it(path, RTLD_NOW);
    printf("%d %d %d\\n", again == library, *(int *)find(again, "value"), dlopen(path, RTLD_NOW | RTLD_NOLOAD) == library);
    dlclose(again);
    dlclose(again);
    puts("still open");
    dlclose(library);
    puts("closed");
    printf("%d\\n", dlopen(path, RTLD_NOW | RTLD_NOLOAD) == 0);
    library = open_it(path, RTLD_NOW);
    printf("%d\\n", *(int *)find(library, "value"));
}
int main(int argc, char **argv) {
    if (!strcmp(argv[1], "use")) use(argv[2]);
    if (!strcmp(argv[1], "open"))
        for (int index = 2; index < argc; index++) open_it(argv[index], RTLD_NOW);
    if (!strcmp(argv[1], "lazy")) {
        void *library = open_it(argv[2], RTLD_LAZY);
        printf("%d\\n", ((int (*)(int))find(library, "choose"))(1));
        fflush(stdout);
        ((int (*)(int))find(library, "choose"))(0);
    }
    if (!strcmp(argv[1], "together")) {
        void *first = open_it(argv[2], RTLD_NOW | (argc > 4 ? RTLD_GLOBAL : 0));
        void *second = open_it(argv[3], RTLD_NOW);
        if (second) printf("%d\\n", ((int (*)(void))find(second, "both"))());
        void *program = dlopen(0, RTLD_NOW);
        printf("%d %d\\n", dlsym(program, "strlen") == (void *)strlen, dlsym(program, "shared") != 0);
    }
    puts("end");
    return 0;
}
"""


@pytest.fixture(scope="module")
def work(tmp_path_factory):
    return tmp_path_factory.mktemp("shared")


@pytest.fixture(scope="module")
def build(work, pcc_runtime_archive):
    """Build one C source into the named output without a host compiler."""
    from pcc.api import CEvaluator
    from pcc.api import build as pcc_build

    def make(name, text, kind="sharedlib"):
        source = work / (name + ".c")
        source.write_text(text)
        patch = pytest.MonkeyPatch()
        patch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
        patch.setattr(CEvaluator, "_system_cc", lambda *_: pytest.fail("a host C compiler was requested"))
        try:
            artifact = pcc_build(source, kind=kind, out_dir=work / name, use_compile_cache=False)
        finally:
            patch.undo()
        return Path(artifact.output_path)

    return make


@pytest.fixture(scope="module")
def position_independent(work):
    """Compile one C source to an object that reaches foreign names through the GOT."""
    from pcc.backend.owned_object_emit import assemble_position_independent
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator, TranslationUnit, _artifact_to_compiled_unit

    def make(name, text):
        source = work / (name + ".c")
        source.write_text(text)
        evaluator = CEvaluator(backend="self")
        artifacts = evaluator._compile_translation_units(
            [TranslationUnit(name=source.name, path=str(source), source=text)], str(work), False, 1,
            frontend_opt_level=0)
        return assemble_position_independent(_artifact_to_compiled_unit(artifacts[0])[1], evaluator.target_triple)

    return make


@pytest.fixture(scope="module")
def library(build):
    return build("library", LIBRARY)


@pytest.fixture(scope="module")
def run(build):
    program = build("program", PROGRAM, kind="exe")

    def start(*arguments, environment=None, end=(0, "")):
        done = subprocess.run([str(program), *map(str, arguments)], capture_output=True, text=True, timeout=30,
                              env={**os.environ, **(environment or {})})
        assert (done.returncode, done.stderr) == end
        return done.stdout.splitlines()

    return start


def test_a_static_program_opens_uses_and_closes_a_library(library, run):
    assert run("use", library) == [
        "start", "7 4 two", "16 text 25", "library: hello", "1 2",
        "absent: calls: undefined symbol", "1 9 1", "still open", "stop", "closed", "1",
        # The second life has fresh data, and its destructor runs at exit.
        "start", "4", "end", "stop",
    ]


def test_library_calls_the_programs_complex_functions(build, run):
    library = build("complex_math", r"""
#include <complex.h>
#include <stdio.h>
__attribute__((constructor)) static void evaluate(void) {
    float complex a = conjf(CMPLXF(2.0f, 3.0f));
    float complex b = ccosf(CMPLXF(0.0f, 0.0f));
    printf("%d %d %d %d\n", (int)crealf(a), (int)cimagf(a), (int)crealf(b), (int)cimagf(b));
}
""")
    assert run("open", library, environment={"PATH": "/nonexistent"}) == ["2 -3 1 0", "end"]


def test_a_name_is_searched_for_in_the_chosen_directories(library, work, run):
    path = {"LD_LIBRARY_PATH": f"/nowhere::{library.parent}:{work}"}
    assert run("open", library.name, library, "libc.so.6", environment=path) == ["start", "end", "stop"]


def test_a_missing_function_matters_only_when_it_is_called(position_independent, work, run):
    from pcc.backend.elf_shared import link_shared_library

    obj = position_independent("lazy", "int absent(void); int choose(int own) { return own ? 7 : absent(); }")
    data = bytearray(link_shared_library([obj], host_import_symbols=("absent",)))
    # pcc fills every address at once. Mark them as function slots instead, as
    # host linkers do for calls, so that they may stay open under RTLD_LAZY.
    slots = {(7, "tag"): 23, (8, "tag"): 2, (6, "kind"): 7, (1025, "kind"): 1026}
    header = struct.unpack_from("<16sHHIQQQIHHHHHH", data)
    offset, size = next(struct.unpack_from("<Q", data, row + 8) + struct.unpack_from("<Q", data, row + 32)
                        for row in range(header[5], header[5] + 56 * header[10], 56)
                        if struct.unpack_from("<I", data, row) == (2,))
    entries = {struct.unpack_from("<Q", data, row)[0]: row for row in range(offset, offset + size, 16)}
    table, length = (struct.unpack_from("<Q", data, entries[tag] + 8)[0] for tag in (7, 8))
    for row in range(table + 8, table + length, 24):
        kind = struct.unpack_from("<I", data, row)[0]
        struct.pack_into("<I", data, row, slots.get((kind, "kind"), kind))
    for tag in (7, 8):
        struct.pack_into("<Q", data, entries[tag], slots[tag, "tag"])
    path = work / "lazy.so"
    path.write_bytes(data)
    assert run("open", path) == [f"refused: {path}: undefined symbol: absent", "end"]
    assert run("lazy", path, end=(127, "a shared library called an undefined symbol: absent\n")) == ["7"]


def test_the_host_loader_accepts_the_same_file(library):
    loaded = ctypes.CDLL(str(library))
    loaded.name.restype = ctypes.c_char_p
    assert (loaded.add(3, 4), loaded.name(1), loaded.count(), loaded.count()) == (7, b"one", 1, 2)
    zeros = (ctypes.c_char * 70000).in_dll(loaded, "zeros")
    assert ctypes.c_void_p.in_dll(loaded, "inside").value == ctypes.addressof(zeros) + 60000
    assert bytes(zeros) == bytes(70000)
    zeros[60000] = 5
    assert loaded.count() == 8


def test_libraries_see_each_other_only_through_the_global_scope(build, position_independent, work, run):
    from pcc.backend.elf_shared import link_shared_library

    first = build("first", "int shared = 40; int shared_twice(void) { return shared * 2; }")
    obj = position_independent(
        "second", "extern int shared; int shared_twice(void); int both(void) { return shared + shared_twice(); }")
    second = work / "second.so"
    second.write_bytes(link_shared_library([obj], host_import_symbols=("shared", "shared_twice")))
    assert run("together", first, second, "global") == ["120", "1 1", "end"]
    refused = run("together", first, second)
    assert refused[0].startswith(f"refused: {second}: undefined symbol: shared")
    assert refused[1:] == ["1 0", "end"]


def test_a_library_reads_the_programs_guard_value(build, position_independent, work, run):
    """Compilers for ARM read the value of stack guards from this name."""
    from pcc.backend.elf_shared import link_shared_library

    first = build("unguarded", "int first(void) { return 1; }")
    obj = position_independent(
        "guarded", "extern unsigned long __stack_chk_guard;"
        "int both(void) { return __stack_chk_guard != 0 && (__stack_chk_guard & 255) == 0; }")
    second = work / "guarded.so"
    second.write_bytes(link_shared_library([obj], host_import_symbols=("__stack_chk_guard",)))
    assert run("together", first, second) == ["1", "1 0", "end"]


def test_files_that_cannot_load_are_named_with_the_reason(library, work, run):
    data = library.read_bytes()
    header = struct.unpack_from("<16sHHIQQQIHHHHHH", data)
    segments = [header[5] + 56 * index for index in range(header[10])]
    dynamic = next(struct.unpack_from("<Q", data, row + 8)[0] for row in segments
                   if struct.unpack_from("<I", data, row) == (2,))

    def changed(name, offset, value):
        damaged = bytearray(data)
        damaged[offset:offset + len(value)] = value
        path = work / name
        path.write_bytes(damaged)
        return path

    flags = next(offset for offset in range(dynamic, len(data), 16) if data[offset] == 30)
    text = work / "text.so"
    text.write_text("not a library\n")
    cut = work / "cut.so"
    cut.write_bytes(data[:3000])
    cases = [
        (work / "missing.so", "cannot open the file"),
        ("libpcc_absent.so", "cannot find the library"),
        (text, "not a 64-bit little-endian ELF file"),
        (cut, "invalid loaded segment"),
        (changed("machine.so", 18, struct.pack("<H", 8)), "made for another machine"),
        (changed("program.so", 16, struct.pack("<H", 2)), "not a shared library"),
        (changed("needed.so", flags, struct.pack("<QQ", 1, 0)),
         "needs another library, which this runtime does not load: "),
        (changed("tls.so", segments[4], struct.pack("<I", 7)),
         "thread-local storage in a shared library is not supported"),
    ]
    assert run("open", *[path for path, _reason in cases]) == [
        f"refused: {path}: {reason}" for path, reason in cases] + ["end"]


def test_python_programs_open_libraries(library, work, pcc_runtime_archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    source = work / "opener.py"
    source.write_text(f'''
from pcc.unsafe import call_i64_i64, cstr, dynamic_library_open, dynamic_library_symbol, ptr_is_null

def main() -> None:
    library = dynamic_library_open(cstr("{library}"))
    print(ptr_is_null(library))
    print(ptr_is_null(dynamic_library_symbol(library, cstr("add"))))
    print(ptr_is_null(dynamic_library_symbol(library, cstr("calls"))))

main()
''')
    program = work / "opener"
    compile_python(str(source), str(program), backend="self", runtime_archive=str(pcc_runtime_archive))
    done = subprocess.run([str(program)], capture_output=True, text=True, timeout=30)
    assert (done.returncode, done.stderr) == (0, "")
    lines = done.stdout.split()
    assert sorted(lines[:1] + lines[-1:]) == ["start", "stop"] and lines[1:-1] == ["False", "False", "True"]


THREADED = """
#include <pthread.h>
static void *add_one(void *cell) { *(long *)cell += 1; return 0; }
long plainly(long number) { return number + 1; }
long in_a_thread(long number) {
    pthread_t thread;
    if (pthread_create(&thread, 0, add_one, &number)) return -1;
    return pthread_join(thread, 0) ? -2 : number;
}
"""


def test_only_a_librarys_thread_ends_the_way_of_one_thread(build, work, pcc_runtime_archive):
    """A loaded library changes nothing; its thread starts in the runtime, which then keeps its locks."""
    from pcc.frontends.python.pipeline import compile_python

    source = work / "counter.py"
    source.write_text(f'''
from pcc.unsafe import call_i64_i64, cstr, dynamic_library_open, dynamic_library_symbol, global_addr, load_i32

def word() -> int:
    return load_i32(global_addr("pcc_sole_thread"), 0)

def main() -> None:
    print(word())
    library = dynamic_library_open(cstr("{build("threaded", THREADED)}"))
    print(word())
    print(call_i64_i64(dynamic_library_symbol(library, cstr("plainly")), 4), word())
    print(call_i64_i64(dynamic_library_symbol(library, cstr("in_a_thread")), 6), word())
    items = [[number] for number in range(1000)]
    print(sum(item[0] for item in items))

main()
''')
    program = work / "counter"
    compile_python(str(source), str(program), backend="self", runtime_archive=str(pcc_runtime_archive))
    done = subprocess.run([str(program)], capture_output=True, text=True, timeout=30)
    assert (done.returncode, done.stdout, done.stderr) == (0, "1\n1\n5 1\n7 -1\n499500\n", "")


COMPRESSION = """
import zlib
import bz2
import lzma
from compression import zstd

def main() -> None:
    text = b"".join([b"%d little words " % number for number in range(3000)])
    print(zlib.crc32(text), zlib.adler32(text))
    for name, module in (("zlib", zlib), ("bz2", bz2), ("lzma", lzma), ("zstd", zstd)):
        small = module.compress(text)
        print(name, len(small) < len(text) // 3, module.decompress(small) == text)
        with open(name + ".out", "wb") as file:
            file.write(small)
    try:
        zlib.decompress(b"not compressed")
    except zlib.error as error:
        print(error)

main()
"""


def _host_compresses():
    try:
        for name in ("libz.so.1", "libbz2.so.1.0", "liblzma.so.5", "libzstd.so.1"):
            ctypes.CDLL(name)
    except OSError:
        return False
    return _HOST


@pytest.mark.pcc_gate(probe=_host_compresses)
def test_compression_modules_use_the_libraries_of_the_host(work, pcc_runtime_archive):
    import bz2
    import lzma
    import zlib

    from pcc.frontends.python.pipeline import compile_python

    source = work / "packer.py"
    source.write_text(COMPRESSION)
    program = work / "packer"
    compile_python(str(source), str(program), backend="self", runtime_archive=str(pcc_runtime_archive))
    done = subprocess.run([str(program)], capture_output=True, text=True, timeout=60, cwd=work)
    text = b"".join([b"%d little words " % number for number in range(3000)])
    assert (done.returncode, done.stderr) == (0, "")
    assert done.stdout.splitlines() == [
        f"{zlib.crc32(text)} {zlib.adler32(text)}", "zlib True True", "bz2 True True", "lzma True True",
        "zstd True True", "Error -3 while decompressing data: incorrect header check",
    ]
    for name, module in (("zlib", zlib), ("bz2", bz2), ("lzma", lzma)):
        assert module.decompress((work / (name + ".out")).read_bytes()) == text
    # The host's Python may lack its zstd module, so ask the library itself.
    small = (work / "zstd.out").read_bytes()
    room = ctypes.create_string_buffer(len(text) + 1)
    codec = ctypes.CDLL("libzstd.so.1")
    codec.ZSTD_decompress.restype = ctypes.c_size_t
    size = codec.ZSTD_decompress(room, ctypes.c_size_t(len(room)), small, ctypes.c_size_t(len(small)))
    assert room.raw[:size] == text
