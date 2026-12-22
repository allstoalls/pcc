"""Owned Linux PIC object emission; system tools are only ABI oracles."""
import os
from pathlib import Path
import platform
import shutil
import subprocess

import pytest

from pcc.backend.elf_x86_64 import (
    R_X86_64_64, R_X86_64_GOTPCREL, R_X86_64_PLT32, parse_relocatable,
)
from pcc.backend.owned_elf_link import assemble
from pcc.backend.self_backend_x86_64_linux import _emit_x86_64_module
from pcc.tools.meson_cc import run

pytestmark = pytest.mark.skipif(
    platform.system() != "Linux" or platform.machine() != "x86_64",
    reason="owned PIC objects currently target Linux x86-64",
)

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


@pytest.mark.integration
def test_pic_archive_links_and_loads_with_elf_interposition(tmp_path, monkeypatch):
    linker, cc, readelf = (shutil.which(tool) for tool in ("ld", "cc", "readelf"))
    if not (linker and cc and readelf):
        pytest.skip("requires ELF link and runtime oracles")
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
