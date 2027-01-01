"""Whole Go programs with Go's own library, compared with the official toolchain (The Go Programming Language Specification).

Each file in `programs` is one program:

* language: methods, interfaces, generics, closures, defer and recover, maps, slices, strings, range over functions;
* goroutines: channels, select, locks, timers, a loop that never calls, garbage collection, condition variables;
* formatting: fmt, errors, sort, strconv, files;
* libraries: encoding/json, regexp, text/template, math/big, crypto, compress/gzip, time, calls through reflect;
* network: TCP, HTTP, other programs, signals;
* deadlines: reads, lookups of names and waits for a connection that end because their time is over;
* details: several values for a predeclared function, packages of names in reflect, calls of nil functions;
* methods: type parameters of methods;
* places: what an assignment, a range clause and a select case change;
* profiles: of the processor, the heap and the goroutines;
* functypes: calls of functions whose type the program makes while it runs;
* blocking: system calls that wait while other goroutines go on;
* order: what an expression reads before and after the calls in it;
* callbacks: collections that happen while the functions of timers run;
* memory: cycles, finalizers, cleanups, weak pointers, pools, what only a waiting goroutine or an interior pointer keeps;
* traces: who called whom, with file and line, and a panic that ends the program.
"""
import re

import pytest

from pcc.frontends.go.program import builds
from pcc.frontends.go.program.tokens import GoError
from tests.go import program_sources as sources

pytestmark = [pytest.mark.integration]
needs_library = pytest.mark.pcc_gate(unavailable=sources.UNAVAILABLE)


def both(tmp_path, name, runtime):
    files = {"main.go": (sources.PROGRAMS / (name + ".go")).read_text(encoding="utf-8")}
    made = sources.compiled(tmp_path, files, runtime)
    return sources.run(made), sources.run(sources.reference(tmp_path))


@needs_library
@pytest.mark.parametrize("name", ("language", "goroutines", "formatting", "libraries", "network", "deadlines", "details", "methods", "places",
                                  "profiles", "functypes", "blocking", "order", "callbacks", "memory"))
def test_program_does_what_go_makes_of_it(tmp_path, pcc_runtime_archive, name):
    made, expected = both(tmp_path, name, pcc_runtime_archive)
    assert (made.returncode, made.stdout, made.stderr) == (expected.returncode, expected.stdout, expected.stderr)
    assert expected.returncode == 0 and len(expected.stdout + expected.stderr) > 100


@needs_library
@pytest.mark.parametrize("name, every", (("memory", 2000), ("language", 200), ("functypes", 20)))
def test_counts_are_the_pointers_in_memory(tmp_path, pcc_runtime_archive, name, every):
    # With PCC_GO_CHECK=n the program compares, at each nth allocation, the count of every object with the pointers to
    # it in all objects and variables, and ends with a message where they differ.
    files = {"main.go": (sources.PROGRAMS / (name + ".go")).read_text(encoding="utf-8")}
    program = sources.compiled(tmp_path, files, pcc_runtime_archive)
    made, checked = sources.run(program), sources.run(program, 200, PCC_GO_CHECK=str(every))
    assert (checked.returncode, checked.stdout, checked.stderr) == (0, made.stdout, made.stderr)


SYSTEM = {
    "main.go": """package main

import (
	"syscall"
	_ "unsafe"
)

//go:linkname call syscall.syscall
func call(fn, a1, a2, a3 uintptr) (r1, r2 uintptr, err syscall.Errno)

var libc_umask_trampoline_addr uintptr

//go:cgo_import_dynamic libc_umask umask "/usr/lib/libSystem.B.dylib"

func main() {
	call(libc_umask_trampoline_addr, 0o27, 0, 0)
	before, _, _ := call(libc_umask_trampoline_addr, 0o22, 0, 0)
	println(before)
}
""",
    "addresses_darwin_arm64.s": """#include "textflag.h"

TEXT libc_umask_trampoline<>(SB),NOSPLIT,$0-0
	JMP	libc_umask(SB)
GLOBL	·libc_umask_trampoline_addr(SB), RODATA, $8
DATA	·libc_umask_trampoline_addr(SB)/8, $libc_umask_trampoline<>(SB)
""",
}


@needs_library
def test_addresses_of_system_functions_in_variables(tmp_path, pcc_runtime_archive):
    # golang.org/x/sys declares the functions of macOS this way.
    made = sources.run(sources.compiled(tmp_path, SYSTEM, pcc_runtime_archive))
    assert (made.returncode, made.stderr) == (0, "23\n")
    expected = sources.run(sources.reference(tmp_path, "-ldflags=-checklinkname=0"))
    assert (expected.returncode, expected.stderr) == (0, "23\n")


EMBEDDING = {
    "main.go": """package main

import (
	"embed"
	"fmt"

	"program/one"
	"program/two"
)

//go:embed data/text
var text string

//go:embed data/text
var raw []byte

var (
	//go:embed data
	all embed.FS
	// A word about the file.
	//go:embed data/text
	again string
)

func main() {
	found, err := all.ReadDir("data")
	fmt.Print(text, string(raw), again, len(found), found[0].Name(), err, one.Text, two.Text)
}
""",
    "data/text": "some text\n",
    **{name + "/" + file: text for name in ("one", "two") for file, text in (
        ("file.go", "package " + name + "\n\nimport _ \"embed\"\n\n//go:embed text\nvar Text string\n"), ("text", name))},
}


@needs_library
def test_files_of_a_directory_inside_the_program(tmp_path, pcc_runtime_archive):
    made = sources.run(sources.compiled(tmp_path, EMBEDDING, pcc_runtime_archive))
    assert (made.returncode, made.stdout) == (0, "some text\n" * 3 + "1text<nil>onetwo")
    assert sources.run(sources.reference(tmp_path)).stdout == made.stdout


def _without_addresses(text):
    """A trace without arguments, offsets in the code, numbers of goroutines, and the place of the function panic."""
    text = re.sub(r" \+0x[0-9a-f]+$", "", text, flags=re.M)
    text = re.sub(r"^(\S+)\(.*\)$", r"\1", text, flags=re.M)
    text = re.sub(r"goroutine [0-9]+", "goroutine N", text)
    return re.sub(r"^panic\n\t.*$", "panic", text, flags=re.M)


@needs_library
def test_traces_name_the_same_functions_and_lines(tmp_path, pcc_runtime_archive):
    made, expected = both(tmp_path, "traces", pcc_runtime_archive)
    assert made.returncode == expected.returncode == 2
    assert _without_addresses(made.stdout) == _without_addresses(expected.stdout)
    assert _without_addresses(made.stderr) == _without_addresses(expected.stderr)
    assert "main.go:77" in made.stdout and "goroutine 1 [running]:" in made.stderr


@needs_library
@pytest.mark.parametrize("text, message", (
    ("package main\n\nfunc main() {\n\tprintln(missing)\n}\n", "main.go:4:10: undefined: missing"),
    ("package main\n\nfunc main() {\n\tvar n int = \"text\"\n\tprintln(n)\n}\n", "main.go:4:14: "),
    ("package main\n\nimport \"no/such/package\"\n\nfunc main() { such.F() }\n", "no/such/package"),
))
def test_errors_name_their_place(tmp_path, text, message):
    with pytest.raises(GoError, match=re.escape(message)):
        sources.compiled(tmp_path, {"main.go": text}, runtime=None)


def test_another_version_of_the_library_is_refused(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "VERSION").write_text("go1.3\n", encoding="utf-8")
    with pytest.raises(GoError, match="is go1.3, not " + re.escape(builds.LIBRARY_VERSION)):
        builds.build(str(tmp_path), str(tmp_path / "out"), root=str(tmp_path / "src"), work=str(tmp_path))
