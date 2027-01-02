"""`pcc FILE.go -o OUT`: package main through the CLI, run and compared.

Step 3 of "Command-line entry" in docs/multilanguage-roadmap.md. The Go
specification's print/println and run-time panics (go.dev/ref/spec#Bootstrapping,
#Run_time_panics): output goes to standard error, a terminal panic exits 2.
The owned program is compiled, emitted and linked by pcc alone; the official
Go toolchain (PCC_GO_REFERENCE, else `go`) is a labeled reference, compared
on exit status, stdout and stderr (the first stderr line for panics, since Go
then prints a goroutine trace).
"""
import os
import shutil
import subprocess
import zipfile

import pytest

from pcc.driver.cli_core import cli_main
from pcc.driver.cli_go_program import host_go_target

HOST = host_go_target()
UNAVAILABLE = None if HOST else "requires an arm64 Darwin or x86_64 Linux host for owned linking"
REFERENCE = os.environ.get("PCC_GO_REFERENCE") or shutil.which("go")

PROGRAMS = {
    "blank-scalar-fields": (
        (
            'package main\nimport "unsafe"\ntype Count uint32\n'
            'type Row struct { _ bool; N byte; _ Count; _ float64; X int32 }\n'
            'var seen int\nfunc mark(n int) int { seen = seen*10+n; return n }\n'
            'func main() { x := Row{mark(1)==1, byte(mark(2)), Count(mark(3)), 0, int32(mark(4))}; '
            'y := Row{false, 2, 9, 0, 4}; println(seen, x==y, unsafe.Offsetof(x.X), unsafe.Sizeof(x)) }\n'
        ),
        0, "1234 true 16 24\n",
    ),
    "blank-pointer-layout": (
        (
            'package main\nimport "unsafe"\n'
            'type Header struct { A uint16; _ unsafe.Pointer; _ *byte; B int32 }\n'
            'func main() { println(unsafe.Offsetof(Header{}.B), unsafe.Sizeof(Header{})) }\n'
        ),
        0, "24 32\n",
    ),
    "slice-field-layout": (
        (
            'package main\nimport "unsafe"\n'
            'type Item struct { N int; Next *byte }\n'
            'type List struct { Tag byte; Entries []Item; Final uint16 }\n'
            'func main() { println(unsafe.Sizeof(List{}), unsafe.Alignof(List{}), '
            'unsafe.Offsetof(List{}.Entries), unsafe.Offsetof(List{}.Final)) }\n'
        ),
        0, "40 8 8 32\n",
    ),
    "record-layout": (
        (
            'package main\nimport "unsafe"\n'
            'type Header struct { N uint16; Ptr *byte; Call func(int) bool; Words [2]*uint64 }\n'
            'func main() { println(unsafe.Sizeof(Header{}), unsafe.Alignof(Header{}), '
            'unsafe.Offsetof(Header{}.Call), unsafe.Offsetof(Header{}.Words)) }\n'
        ),
        0, "40 8 16 24\n",
    ),
    "pointer-layout": (
        (
            'package main\nimport "unsafe"\n'
            'type Slots [3]unsafe.Pointer\n'
            'type Entry struct { Tag byte; P Slots; Count uint32 }\n'
            'func main() { println(unsafe.Sizeof(Slots{}), unsafe.Alignof(Slots{}), '
            'unsafe.Offsetof(Entry{}.P), unsafe.Offsetof(Entry{}.Count), unsafe.Sizeof(Entry{})) }\n'
        ),
        0, "24 8 8 32 40\n",
    ),
    "println-values": ("package main\n\nfunc add(a, b int) int { return a + b }\n\n"
                       "func main() {\n\tprintln(add(20, 22), true, \"ok\")\n\tprint(\"x\", -7, \"\\n\")\n}\n",
                       0, "42 true ok\nx-7\n"),
    "integer-extremes": ("package main\n\nfunc main() {\n\tvar a int64 = -9223372036854775808\n"
                         "\tvar b uint64 = 18446744073709551615\n\tprintln(a, b, int8(-1), uint8(255))\n}\n",
                         0, "-9223372036854775808 18446744073709551615 -1 255\n"),
    "empty-main": ("package main\n\nfunc main() {}\n", 0, ""),
    "divide-by-zero": ("package main\n\nfunc main() {\n\tvar d = 0\n\tprintln(10 / d)\n}\n",
                       2, "panic: runtime error: integer divide by zero\n"),
    "string-index": ("package main\n\nfunc main() {\n\ts := \"abc\"\n\ti := 5\n\tprintln(s[i])\n}\n",
                     2, "panic: runtime error: index out of range [5] with length 3\n"),
}
SIGNED_SHIFT = ("package main\n\nfunc f(n int) int { return 1 << n }\n\n"
                "func main() {\n\tprintln(f(3))\n\tprintln(f(-1))\n}\n")
PROGRAMS["negative-shift"] = (SIGNED_SHIFT, 2, "8\npanic: runtime error: negative shift amount\n")


def record_declarations():
    """Keep the exact declaration-only inputs in the executable and reference tests."""
    from tests.go import (
        test_aggregate_equality,
        test_blank_types,
        test_diagnostics,
        test_local_types,
        test_pointers,
        test_records,
        test_struct_tags,
    )

    _, body, declarations = test_pointers.GRADUATED_POINTER_FIELD
    return {
        "record-declaration": test_diagnostics.GRADUATED_POINTER_FIELD_CASE[1],
        "record-pointer": test_pointers.source(declarations, body),
        "record-local": "package main;" + test_local_types.POINTER_FIELD_DECLARATION + ";func main(){}",
        "record-tag": test_struct_tags.POINTER_FIELD_DECLARATION,
        "blank-declaration": test_diagnostics.GRADUATED_BLANK_FIELD_CASE[1],
        "blank-record": test_records.source(*test_records.GRADUATED_BLANK_FIELD[:2]),
        "blank-type": test_blank_types.BLANK_FIELD_DECLARATION,
        "blank-tag": test_struct_tags.BLANK_FIELD_DECLARATION,
        "blank-equality": test_aggregate_equality.GRADUATED_BLANK_FIELD[1],
    }


PROGRAMS.update({name: (source, 0, "") for name, source in record_declarations().items()})
PROGRAM_CASES = sorted(PROGRAMS)


def build(tmp_path, name, text):
    source = tmp_path / (name + ".go")
    source.write_text(text)
    output = tmp_path / name
    return cli_main([str(source), "-o", str(output)]), output


def run(binary):
    result = subprocess.run([str(binary)], capture_output=True, timeout=30)
    return result.returncode, result.stdout.decode(), result.stderr.decode()


def first_lines(text, count):
    return "".join(text.splitlines(keepends=True)[:count])


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_go_command_finds_original_packages_in_the_main_module(tmp_path):
    """Go Modules Reference, resolving a package to a module."""
    (tmp_path / "go.mod").write_text("module example.org/demo // main module\n\ngo 1.22\n")
    app = tmp_path / "cmd" / "demo"
    app.mkdir(parents=True)
    lib = tmp_path / "lib"
    lib.mkdir()
    (lib / "value.go").write_text("package lib\nconst base = 40\n")
    (lib / "ignored_test.go").write_text("package lib_test\n")
    (lib / "answer.go").write_text(
        'package lib\nimport "example.org/demo/delta"\n'
        'func Answer() int { return base + delta.Add() }\n'
    )
    (tmp_path / "delta").mkdir()
    (tmp_path / "delta/value.go").write_text("package delta\nfunc Add() int { return 2 }\n")
    built, binary = build(app, "main", 'package main\nimport "example.org/demo/lib"\n'
                          'func main() { println(lib.Answer()) }\n')
    assert built == 0
    assert run(binary) == (0, "", "42\n")


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_go_directory_compiles_a_target_selected_package(tmp_path, monkeypatch, capsys):
    """https://pkg.go.dev/cmd/go#hdr-Compile_packages_and_dependencies"""
    monkeypatch.setenv("PATH", "")
    app = tmp_path / "cmd" / "demo"
    app.mkdir(parents=True)
    (tmp_path / "go.mod").write_text("module example.org/demo\n")
    entry = app / "run.go"
    entry.write_text("package main\nfunc main(){ println(answer()) }\n")
    (app / "value.go").write_text("package main\nfunc answer() int { return 42 }\n")
    for name in ("empty_test.go", ".dot.go", "_hidden.go", "foreign_plan9.go"):
        (app / name).write_text("package foreign\n")
    (app / "excluded.go").write_text("//go:build cgo\n\npackage foreign\n")
    binary = tmp_path / "demo"
    assert cli_main([str(app), "-o", str(binary)]) == 0
    assert run(binary) == (0, "", "42\n")
    # An explicitly named file must not pull in siblings.
    single = tmp_path / "single"
    assert cli_main([str(entry), "-o", str(single)]) == 1
    assert "answer" in capsys.readouterr().err
    assert not single.exists()


def test_go_directory_rejects_missing_inputs_and_protects_source(tmp_path, capsys):
    from pcc.driver.cli_language_entry import is_go_program

    app = tmp_path / "app"
    app.mkdir()
    binary = tmp_path / "out"
    (app / "ignored_test.go").write_text("package ignored\n")
    assert not is_go_program(str(app))
    source = app / "entry.go"
    source.write_text("//go:build cgo\n\npackage main\nfunc main() {}\n")
    assert cli_main([str(app), "-o", str(binary)]) == 1
    assert "no Go source files for the target" in capsys.readouterr().err
    assert not binary.exists()
    original = "package main\nfunc main() {}\n"
    source.write_text(original)
    assert cli_main([str(app), "-o", str(source)]) == 1
    assert "overwrite" in capsys.readouterr().err
    assert source.read_text() == original
    (app / "main.c").write_text("int main(void) { return 0; }\n")
    assert not is_go_program(str(app))


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_go_required_local_replacements_use_the_main_manifest(tmp_path, monkeypatch):
    """https://go.dev/ref/mod#go-mod-file-replace"""
    monkeypatch.setenv("PATH", "")
    root = tmp_path / "application"
    root.mkdir()
    (root / "go.mod").write_text(
        "module example.org/demo\n"
        "require (\n example.org/demo/core v1.2.0\n example.org/lib v0.1.0 // indirect\n)\n"
        "replace (\n example.org/demo/core => ./core\n example.org/lib => ./wrong\n"
        ' example.org/lib v0.1.0 => "../other library"\n)\n'
    )
    core = root / "core"
    core.mkdir()
    (core / "go.mod").write_text("module example.org/demo/core\nreplace example.org/lib => ./wrong\n")
    (core / "answer.go").write_text(
        'package core\nimport "example.org/lib/value"\nfunc Answer() int { return value.N + 1 }\n'
    )
    lib = tmp_path / "other library"
    (lib / "value").mkdir(parents=True)
    (lib / "go.mod").write_text("module example.org/lib\n")
    (lib / "value" / "n.go").write_text("package value\nconst N = 41\n")
    status, binary = build(root, "main", 'package main\nimport "example.org/demo/core"\n'
                           'func main() { println(core.Answer()) }\n')
    assert status == 0
    assert run(binary) == (0, "", "42\n")


def test_go_dependency_selection_does_not_guess_an_unlisted_version(tmp_path, monkeypatch):
    from pcc.frontends.go.module_sources import module_loader

    monkeypatch.delenv("GOMODCACHE", raising=False)
    mod = tmp_path / "go.mod"
    target = "arm64-apple-darwin"
    base = "module example.org/app\n"
    required = "require example.org/lib v1.0.0\n"
    replace = "replace example.org/lib => ./lib\n"
    for entry in (replace, required + "replace example.org/lib v1.1.0 => ./lib\n"):
        mod.write_text(base + entry)
        assert module_loader(str(tmp_path), target)("example.org/lib") is None
    mod.write_text(base + required + replace)
    lib = tmp_path / "lib"
    lib.mkdir()
    (lib / "go.mod").write_text("module example.org/other\n")
    with pytest.raises(ValueError, match="replacement module path"):
        module_loader(str(tmp_path), target)("example.org/lib")
    (lib / "go.mod").write_text("module example.org/lib\n")
    nested = lib / "nested"
    nested.mkdir()
    (nested / "go.mod").write_text("module example.org/lib/nested\n")
    (nested / "data.go").write_text("package nested\n")
    load = module_loader(str(tmp_path), target)
    for part in ("nested", "..", ".", "vendor", "nested//child"):
        assert load("example.org/lib/" + part) is None


@pytest.mark.parametrize("bad", (
    'module "unfinished', "require (\nexample.org/lib v1.0.0", "require example.org/lib",
    "replace example.org/lib => ./path v1.0.0", "replace a => b", "replace a => ./one\nreplace a => ./two",
    "require a v1.0.0\nexclude a v1.0.0", "module duplicate",
))
def test_go_manifest_rejects_incomplete_or_conflicting_directives(tmp_path, bad):
    from pcc.frontends.go.module_sources import module_loader

    (tmp_path / "go.mod").write_text("module example.org/app\n" + bad + "\n")
    with pytest.raises(ValueError):
        module_loader(str(tmp_path / "entry.go"), "arm64-apple-darwin")


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_go_archives_are_selected_by_requirement_and_checked_before_parsing(tmp_path, monkeypatch, capsys):
    """Go Modules Reference, module zip files and go.sum checksums."""
    cache = tmp_path / "modules"
    monkeypatch.setenv("GOMODCACHE", str(cache))
    monkeypatch.setenv("PATH", "")
    (tmp_path / "go.mod").write_text("module example.org/app\nrequire example.org/Lib v1.2.3\n")
    archive = cache / "cache/download/example.org/!lib/@v/v1.2.3.zip"
    archive.parent.mkdir(parents=True)
    source = 'package main\nimport "example.org/Lib/pkg"\nfunc main() { println(amount.Value()) }\n'
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as stream:
        stream.writestr("example.org/Lib@v1.2.3/pkg/a_test.go", "package broken\n")
        stream.writestr("example.org/Lib@v1.2.3/pkg/a.go", "package amount\nfunc Value() int { return 42 }\n")
        stream.writestr("example.org/Lib@v1.2.3/go.mod", "module example.org/Lib\n")
    status, binary = build(tmp_path, "missing", source)
    assert status == 1 and not binary.exists()
    assert "go.sum" in capsys.readouterr().err
    # Independently computed with sha256sum over the hash/name records.
    (tmp_path / "go.sum").write_text("example.org/Lib v1.2.3 h1:WzIfikqkiIs/yW8Nsiqi8liT6O1Z5vfWZGOekbp175g=\n")
    status, binary = build(tmp_path, "valid", source)
    assert status == 0
    assert run(binary) == (0, "", "42\n")
    with zipfile.ZipFile(archive, "a") as stream:
        stream.writestr("example.org/Lib@v1.2.3/other/unused.go", "invalid source")
    status, binary = build(tmp_path, "broken", source)
    assert status == 1 and not binary.exists()
    assert "checksum mismatch" in capsys.readouterr().err


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE, platforms=("darwin", "linux"))
def test_go_cli_uses_the_owned_standard_library_in_a_module(tmp_path, monkeypatch, pcc_runtime_archive):
    """A broken reference manifest in GOROOT must not affect package resolution."""
    from scripts.go_std_closure import LOCK

    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    monkeypatch.setenv("GOROOT", str(tmp_path))
    (tmp_path / LOCK).write_text("{}")
    monkeypatch.setenv("PATH", "")
    (tmp_path / "go.mod").write_text("module example.org/counter\n")
    lib = tmp_path / "bitset"
    lib.mkdir()
    (lib / "count.go").write_text(
        'package bitset\nimport "math/bits"\nfunc Count(n uint64) int { return bits.OnesCount64(n) }\n'
    )
    (lib / "count_excluded.go").write_text("//go:build !unix || cgo\n\npackage invalid\n")
    (lib / "count_linux_386.go").write_text("package invalid\n")
    (lib / "scale.go").write_text(
        "//go:build (linux || darwin) && (amd64 || arm64) && go1.22\n\n"
        "package bitset\nconst Scale = 7\n"
    )
    built, binary = build(tmp_path, "count", 'package main\nimport "example.org/counter/bitset"\n'
                          'func main() { println(bitset.Count(0x3f)*bitset.Scale) }\n')
    assert built == 0
    assert run(binary) == (0, "", "42\n")


def test_go_source_selection_uses_the_target_and_checks_all_constraints(tmp_path):
    """cmd/go build constraints, including filename suffixes and legacy conjunctions."""
    from pcc.frontends.go.module_sources import module_loader

    (tmp_path / "go.mod").write_text("module example.org/app\n")
    directory = tmp_path / "p"
    directory.mkdir()
    for filename, header in [
        ("a_linux_amd64.go", ""), ("b_arm64.go", ""), ("c_darwin.go", ""),
        ("d.go", "// +build linux,amd64 darwin,386\n// +build !cgo\n\n"),
        ("e.go", "//go:build linux && !(amd64 || arm64)\n\n"),
        ("f.go", "/*\n//go:build never\n*/\n"),
    ]:
        (directory / filename).write_text(header + "package p\n")
    path = str(tmp_path / "main.go")
    load = module_loader(path, "x86_64-unknown-linux-gnu")
    assert [os.path.basename(f) for f, _ in load("example.org/app/p")] == ["a_linux_amd64.go", "d.go", "f.go"]
    arm = module_loader(path, "arm64-apple-darwin")
    assert [os.path.basename(f) for f, _ in arm("example.org/app/p")] == ["b_arm64.go", "c_darwin.go", "f.go"]
    for condition in ("linux || )", "unix &&", "amd64 amd64", "linux\n//go:build unix"):
        (directory / "invalid.go").write_text("//go:build " + condition + "\n\npackage p\n")
        with pytest.raises(ValueError, match="invalid.go"):
            load("example.org/app/p")


def test_explicit_reference_loader_checks_the_pinned_bytes_before_parsing(tmp_path, monkeypatch):
    """The manifest is selected explicitly. Never import arbitrary sources from a host installation."""
    from pcc.frontends.go.source_plan import standard_source_loader
    from scripts.go_std_closure import FIXTURE, LOCK

    root = tmp_path / "release"
    pkg = root / "src/math/bits"
    pkg.mkdir(parents=True)
    for name in ("bits.go", "bits_errors.go", "bits_tables.go"):
        shutil.copyfile(FIXTURE / "src/math/bits" / name, pkg / name)
    monkeypatch.setenv("GOROOT", str(root))
    load = standard_source_loader(str(root), "darwin", "arm64")
    assert load is None or load("math/bits") is None
    (root / LOCK).write_text("{}")
    if not hasattr(os, "O_DIRECTORY") or not hasattr(os, "O_NOFOLLOW"):
        with pytest.raises(ValueError, match="descriptor-relative"):
            standard_source_loader(str(root), "darwin", "arm64")
        return
    with pytest.raises(ValueError, match="manifest"):
        standard_source_loader(str(root), "darwin", "arm64")("math/bits")
    shutil.copyfile(FIXTURE / LOCK, root / LOCK)
    original = (pkg / "bits.go").read_bytes()
    (pkg / "bits.go").write_bytes(b"x" + original[1:])
    with pytest.raises(ValueError, match="bits.go"):
        standard_source_loader(str(root), "darwin", "arm64")("math/bits")


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize("name", PROGRAM_CASES)
def test_owned_go_program_runs_with_go_output_semantics(name, tmp_path):
    text, status, stderr = PROGRAMS[name]
    built, binary = build(tmp_path, name, text)
    assert built == 0
    assert run(binary) == (status, "", stderr)


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE or (
    None if REFERENCE else "reference unrun: no Go toolchain (PCC_GO_REFERENCE or go)"))
@pytest.mark.parametrize("name", PROGRAM_CASES)
def test_owned_go_program_matches_the_go_reference(name, tmp_path):
    text, status, stderr = PROGRAMS[name]
    built, binary = build(tmp_path, name, text)
    assert built == 0
    reference_dir = tmp_path / "reference"
    reference_dir.mkdir()
    (reference_dir / "main.go").write_text(text)
    env = dict(os.environ, GOTOOLCHAIN="local", GOPROXY="off", GOSUMDB="off", GOWORK="off",
               GO111MODULE="off", CGO_ENABLED="0", GOCACHE=str(tmp_path / "gocache"))
    subprocess.run([REFERENCE, "build", "-o", str(reference_dir / "reference"), "main.go"],
                   cwd=reference_dir, env=env, check=True, capture_output=True, timeout=180)
    owned, reference = run(binary), run(reference_dir / "reference")
    assert owned[:2] == reference[:2] == (status, "")
    lines = stderr.count("\n")
    assert first_lines(owned[2], lines) == first_lines(reference[2], lines) == stderr


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_go_source_errors_and_missing_main_fail_without_output(tmp_path, capsys):
    built, binary = build(tmp_path, "nomain", "package main\n\nfunc helper() int { return 1 }\n")
    assert built == 1 and not binary.exists()
    assert "package main requires func main()" in capsys.readouterr().err
    built, binary = build(tmp_path, "typeerror", "package main\n\nfunc main() {\n\tvar x int = \"s\"\n\tprintln(x)\n}\n")
    assert built == 1 and not binary.exists()
    assert capsys.readouterr().err.startswith("Error: ")
