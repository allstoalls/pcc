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
def library(build):
    return build("library", LIBRARY)


@pytest.fixture(scope="module")
def run(build):
    program = build("program", PROGRAM, kind="exe")

    def start(*arguments):
        done = subprocess.run([str(program), *map(str, arguments)], capture_output=True, text=True, timeout=30)
        assert (done.returncode, done.stderr) == (0, "")
        return done.stdout.splitlines()

    return start


def test_a_static_program_opens_uses_and_closes_a_library(library, run):
    assert run("use", library) == [
        "start", "7 4 two", "16 text 25", "library: hello", "1 2",
        "absent: calls: undefined symbol", "1 9 1", "still open", "stop", "closed", "1",
        # The second life has fresh data, and its destructor runs at exit.
        "start", "4", "end", "stop",
    ]


def test_the_host_loader_accepts_the_same_file(library):
    loaded = ctypes.CDLL(str(library))
    loaded.name.restype = ctypes.c_char_p
    assert (loaded.add(3, 4), loaded.name(1), loaded.count(), loaded.count()) == (7, b"one", 1, 2)
    zeros = (ctypes.c_char * 70000).in_dll(loaded, "zeros")
    assert ctypes.c_void_p.in_dll(loaded, "inside").value == ctypes.addressof(zeros) + 60000
    assert bytes(zeros) == bytes(70000)
    zeros[60000] = 5
    assert loaded.count() == 8


def test_libraries_see_each_other_only_through_the_global_scope(build, work, run):
    from pcc.backend.elf_shared import link_shared_library
    from pcc.backend.elf_x86_64 import parse_relocatable
    from pcc.api import build as pcc_build

    first = build("first", "int shared = 40; int shared_twice(void) { return shared * 2; }")
    source = work / "second.c"
    source.write_text("extern int shared; int shared_twice(void); int both(void) { return shared + shared_twice(); }")
    pic = pcc_build(source, kind="object", out_dir=work / "object", cpp_args=[], use_compile_cache=False)
    obj = parse_relocatable(Path(pic.output_path).read_bytes())
    if any(row.type == 2 and not obj.symbols[row.symbol_index].section_index
           for section in obj.sections for row in section.relocations):
        # An ordinary x86-64 object reaches foreign data directly; ask for code that does not.
        from pcc.backend.owned_elf_link import assemble_position_independent
        from pcc.frontends.c.evaluator.c_evaluator import CEvaluator, TranslationUnit, _artifact_to_compiled_unit
        evaluator = CEvaluator(backend="self")
        artifacts = evaluator._compile_translation_units(
            [TranslationUnit(name="second.c", path=str(source), source=source.read_text())], str(work), False, 1,
            frontend_opt_level=0)
        obj = assemble_position_independent(_artifact_to_compiled_unit(artifacts[0])[1], evaluator.target_triple)
    second = work / "second.so"
    second.write_bytes(link_shared_library([obj], host_import_symbols=("shared", "shared_twice")))
    assert run("together", first, second, "global") == ["120", "1 1", "end"]
    refused = run("together", first, second)
    assert refused[0].startswith(f"refused: {second}: undefined symbol: shared")
    assert refused[1:] == ["1 0", "end"]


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
        ("libc_name.so", "library names are not searched for; open it by its path"),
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
