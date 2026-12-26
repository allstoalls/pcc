"""Owned Linux PIC object emission; system tools are only ABI oracles."""
import os
from pathlib import Path
import shutil
import subprocess

import pytest

from pcc.backend.elf_x86_64 import (
    R_X86_64_64, R_X86_64_GOTPCREL, R_X86_64_PLT32, parse_relocatable,
)
from pcc.backend.owned_elf_link import assemble
from pcc.backend.self_backend_x86_64_linux import _emit_x86_64_module
from pcc.tools.meson_cc import run

X86 = pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
LINUX = pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64", "aarch64"))

SOURCE = """extern int offset;
int counter = 3;
const void *const saved = &counter;
int get_counter(void) { return counter; }
int step(int x) { counter += x; return offset + get_counter(); }
int pic_macro(void) { return __PIC__ + __pic__; }
"""


def _compile_pic(tmp_path: Path):
    source = tmp_path / "pic.c"
    source.write_text(SOURCE)
    obj = tmp_path / "pic.o"
    assert run("c", ["-fPIC", "-O2", "-c", str(source), "-o", str(obj)]) == 0
    return obj


def test_arm64_pic_keeps_public_data_and_calls_interposable(tmp_path, monkeypatch):
    from pcc.backend import elf_aarch64_relocations as arm
    from pcc.backend import elf_x86_64 as elf
    from pcc.frontends.python import pipeline_targets

    monkeypatch.setattr(pipeline_targets, "host_target_triple", lambda: "aarch64-unknown-linux-gnu")
    obj = parse_relocatable(_compile_pic(tmp_path).read_bytes())
    assert obj.machine == elf.EM_AARCH64
    text = next(section for section in obj.sections if section.name == ".text")
    records = {(row.type, obj.symbols[row.symbol_index].name, row.addend)
               for row in text.relocations}
    assert records == {
        (arm.R_AARCH64_ADR_GOT_PAGE, "counter", 0),
        (arm.R_AARCH64_LD64_GOT_LO12_NC, "counter", 0),
        (arm.R_AARCH64_ADR_GOT_PAGE, "offset", 0),
        (arm.R_AARCH64_LD64_GOT_LO12_NC, "offset", 0),
        (arm.R_AARCH64_CALL26, "get_counter", 0),
    }
    pointers = [(sec.name, row.type, obj.symbols[row.symbol_index].name)
                for sec in obj.sections if sec.flags & elf.SHF_WRITE for row in sec.relocations]
    assert len(pointers) == 1 and pointers[0][0] in (".data", ".data.rel.ro")
    assert pointers[0][1:] == (arm.R_AARCH64_ABS64, "counter")


def test_arm64_pic_keeps_recursive_relocations_and_internal_page_pairs(tmp_path, monkeypatch):
    from pcc.backend import elf_aarch64_relocations as arm
    from pcc.backend import elf_x86_64 as elf
    from pcc.frontends.python import pipeline_targets

    monkeypatch.setattr(pipeline_targets, "host_target_triple", lambda: "aarch64-unknown-linux-gnu")
    source = tmp_path / "recursive.c"
    source.write_text("static int n = 3;\n"
                      "int rec(int k) { if (k) return rec(k - 1) + 1; return n++; }\n")
    out = tmp_path / "rec.o"
    run("c", ["-c", "-O0", "-fPIC", str(source), "-o", str(out)])
    obj = parse_relocatable(out.read_bytes())
    text = next(section for section in obj.sections if section.name == ".text")
    rows = [(row.type, obj.symbols[row.symbol_index]) for row in text.relocations]
    assert any(kind == arm.R_AARCH64_CALL26 and symbol.name == "rec"
               and symbol.binding == elf.STB_GLOBAL for kind, symbol in rows)
    assert any(kind == arm.R_AARCH64_ADR_PREL_PG_HI21 and symbol.binding == elf.STB_LOCAL
               for kind, symbol in rows)


def test_arm64_pic_writable_relro_and_unimplemented_relocations():
    from pcc.backend import BackendUnavailable
    from pcc.backend import elf_aarch64_relocations as arm
    from pcc.backend import elf_x86_64 as elf
    from pcc.backend.arm64_elf_driver import assemble_pic_file
    from pcc.backend.owned_object_emit import assemble_pic_object

    target = "aarch64-unknown-linux-gnu"
    header = f'target triple = "{target}"\n'
    obj = assemble_pic_object(header + "@other = external global i32\n@address = constant ptr @other\n", target)
    relro, = (s for s in obj.sections if s.name == ".data.rel.ro")
    assert relro.flags == elf.SHF_ALLOC | elf.SHF_WRITE
    row, = relro.relocations
    assert row.type == arm.R_AARCH64_ABS64 and obj.symbols[row.symbol_index].name == "other"
    with pytest.raises(BackendUnavailable, match="dynamic TLS"):
        assemble_pic_object(header + "@per_thread = thread_local global i32 0\n", target)
    with pytest.raises(BackendUnavailable, match="matching module target"):
        assemble_pic_object('target triple = "arm64-apple-darwin"\n', target)
    for bad in (
        ".section __TEXT,__const\n.quad foreign\n",
        ".section __TEXT,__text,regular,pure_instructions\nadrp x0, foreign@PAGE\nret\n",
        ".section __DATA,__data\n.globl public\npublic:\n.long 1\n"
        ".section __TEXT,__text,regular,pure_instructions\nadrp x0, public@PAGE\nret\n",
    ):
        with pytest.raises(BackendUnavailable, match="cannot publish relocation"):
            assemble_pic_file(bad)


@X86
def test_pic_global_addresses_and_calls_use_got_and_plt(tmp_path, monkeypatch):
    monkeypatch.setenv("CC", "/nonexistent")
    monkeypatch.setenv("CXX", "/nonexistent")
    obj = parse_relocatable(_compile_pic(tmp_path).read_bytes())
    text = next(section for section in obj.sections if section.name == ".text")
    records = {(row.type, obj.symbols[row.symbol_index].name, row.addend)
               for row in text.relocations}
    assert records == {
        (R_X86_64_GOTPCREL, "counter", -4),
        (R_X86_64_GOTPCREL, "offset", -4),
        (R_X86_64_PLT32, "get_counter", -4),
    }
    data = next(section for section in obj.sections if section.name == ".data")
    assert [(row.type, obj.symbols[row.symbol_index].name) for row in data.relocations] == [
        (R_X86_64_64, "counter"),
    ]


@X86
def test_pic_places_symbolic_constants_in_relocatable_readonly_data():
    target = "x86_64-unknown-linux-gnu"
    asm = _emit_x86_64_module(f'''target triple = "{target}"
@external = external global i64
@table = constant {{ i64, ptr }} {{ i64 42, ptr @external }}
@plain = constant i64 17
''', pic=True)
    obj = assemble(asm, target)
    by_name = {sec.name: sec for sec in obj.sections}
    assert not by_name[".rodata"].relocations
    section = by_name[".data.rel.ro"]
    assert [(row.type, obj.symbols[row.symbol_index].name) for row in section.relocations] == [
        (R_X86_64_64, "external"),
    ]


@X86
def test_pic_fails_closed_for_unimplemented_modes(tmp_path):
    with pytest.raises(ValueError, match="compile-only"):
        run("c", ["-fPIC", str(tmp_path / "x.c")])
    with pytest.raises(ValueError, match="unsupported"):
        run("c", ["-shared", str(tmp_path / "x.o")])
    target = "x86_64-unknown-linux-gnu"
    from pcc.backend import BackendUnavailable
    with pytest.raises(BackendUnavailable, match="dynamic TLS"):
        _emit_x86_64_module(f'''target triple = "{target}"
@worker_data = thread_local global i64 0
''', pic=True)


@pytest.mark.pcc_gate(unavailable=None if shutil.which("ld") and shutil.which("cc") and shutil.which("readelf") else "requires ELF link and runtime oracles")
@pytest.mark.integration
@LINUX
def test_pic_archive_links_and_loads_with_elf_interposition(tmp_path, monkeypatch):
    linker, cc, readelf = (shutil.which(tool) for tool in ("ld", "cc", "readelf"))
    monkeypatch.setenv("CC", "/nonexistent")
    monkeypatch.setenv("CXX", "/nonexistent")
    obj = _compile_pic(tmp_path)
    archive = tmp_path / "sample.a"
    run("ar", ["--create", str(archive), str(obj)])
    output = tmp_path / "sample.so"
    subprocess.run([linker, "-shared", "-z", "text", "-z", "relro", "-o", str(output),
                    "--whole-archive", str(archive), "--no-whole-archive"], check=True)
    tags = subprocess.check_output([readelf, "-dW", str(output)], text=True)
    assert "TEXTREL" not in tags and "(NEEDED)" not in tags
    harness = tmp_path / "harness.c"
    harness.write_text("""#include <dlfcn.h>
int offset = 5;
int counter = 11;
int get_counter(void) { return counter + 100; }
int main(int argc, char **argv) {
    void *lib = dlopen(argv[1], RTLD_NOW | RTLD_LOCAL);
    if (!lib) return 1;
    int (*step)(int) = (int (*)(int)) dlsym(lib, "step");
    const void **saved = (const void **) dlsym(lib, "saved");
    int (*macro)(void) = (int (*)(void)) dlsym(lib, "pic_macro");
    if (!step || !saved || !macro || *saved != &counter || macro() != 4) return 2;
    if (step(7) != 123 || counter != 18) return 3;
    return dlclose(lib) != 0;
}
""")
    host = tmp_path / "harness"
    subprocess.run([cc, "-Wl,--export-dynamic", str(harness), "-ldl", "-o", str(host)],
                   check=True)
    subprocess.run([str(host), str(output)], check=True,
                   env={"PATH": "/nonexistent"}, timeout=5)


@X86
def test_pic_rejects_accidental_readonly_absolute_and_global_pc32():
    from pcc.backend import BackendUnavailable
    from pcc.backend.x86_64_pic import validate_pic_relocations
    target = "x86_64-unknown-linux-gnu"
    for asm in (
        ".section .rodata\n.quad foreign\n",
        ".text\nmov eax, DWORD PTR foreign[rip]\nret\n",
    ):
        with pytest.raises(BackendUnavailable, match="cannot publish relocation"):
            validate_pic_relocations(assemble(".intel_syntax noprefix\n" + asm, target))
