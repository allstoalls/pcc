#!/usr/bin/env python3
"""No-libpython ratchet: build the runtime archive, link a C smoke, inspect it.

Python port of ``scripts/verify_nolibpython.sh``.  The linkage inspection is
now parsed from the artifact itself (ELF dynamic section, Mach-O load
commands, PE import table) instead of shelling out to ``ldd``/``readelf``/``nm``,
so the same gate runs on macOS, Linux and Windows.

Usage: scripts/verify_nolibpython.py [--keep]
"""

from __future__ import annotations

import argparse
import mmap
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "pcc" / "runtime"
ARCHIVE = RUNTIME / "libpy_runtime_pcc_py.a"

_SMOKE_C = """#include "py_runtime.h"

int main(void) {
    PyObject *x = py_int_from_i64(123);
    if (x == 0) return 10;
    py_print(x);
    py_decref(x);
    if (pcc_threads_enabled() < 0) return 11;
    if (pcc_refcount_strategy() < 0) return 12;
    if (pcc_stop_the_world() != 0) return 13;
    if (pcc_resume_world() != 0) return 14;
    return 0;
}
"""


def _string_at(data: bytes, base: int, size: int, index: int) -> str:
    """ELF string offsets and Mach-O n_strx are relative to their own table."""
    if not 0 <= index < size or base + size > len(data):
        raise ValueError("invalid string table reference")
    start = base + index
    end = data.find(b"\0", start, base + size)
    if end < 0:
        raise ValueError("unterminated string table entry")
    return data[start:end].decode("utf-8", "replace")


def _elf_needed_and_undefined(data: bytes) -> tuple[list[str], list[str]]:
    if len(data) < 0x40 or data[:4] != b"\x7fELF":
        return [], []
    elf_class, endian_flag = data[4], data[5]
    if elf_class not in (1, 2) or endian_flag not in (1, 2):
        raise ValueError("invalid ELF class or byte order")
    endian = "<" if endian_flag == 1 else ">"
    if elf_class == 2:
        phoff = struct.unpack_from(endian + "Q", data, 0x20)[0]
        phentsize, phnum = struct.unpack_from(endian + "HH", data, 0x36)
        shoff = struct.unpack_from(endian + "Q", data, 0x28)[0]
        shentsize = struct.unpack_from(endian + "H", data, 0x3A)[0]
        shnum = struct.unpack_from(endian + "H", data, 0x3C)[0]
        section = struct.Struct(endian + "IIQQQQIIQQ")
        dynamic = struct.Struct(endian + "QQ")
        sym_size, shndx_offset = 24, 6
    else:
        phoff = struct.unpack_from(endian + "I", data, 0x1C)[0]
        phentsize, phnum = struct.unpack_from(endian + "HH", data, 0x2A)
        shoff = struct.unpack_from(endian + "I", data, 0x20)[0]
        shentsize = struct.unpack_from(endian + "H", data, 0x2E)[0]
        shnum = struct.unpack_from(endian + "H", data, 0x30)[0]
        section = struct.Struct(endian + "IIIIIIIIII")
        dynamic = struct.Struct(endian + "II")
        sym_size, shndx_offset = 16, 14
    if shnum and (shentsize < section.size or shoff + shentsize * shnum > len(data)):
        raise ValueError("invalid ELF section table")
    sections = []
    for index in range(shnum):
        header = shoff + index * shentsize
        _, sh_type, _, _, offset, size, link, _, _, entsize = section.unpack_from(data, header)
        sections.append((sh_type, offset, size, link, entsize))
    # A loader may use PT_DYNAMIC even on a sectionless ELF. Absence of a
    # parseable dynamic section cannot prove that such an image is static.
    if phnum and (phentsize < 4 or phoff + phentsize * phnum > len(data)):
        raise ValueError("invalid ELF program table")
    if not any(row[0] == 6 for row in sections) and any(
        struct.unpack_from(endian + "I", data, phoff + i * phentsize)[0] == 2 for i in range(phnum)
    ):
        raise ValueError("ELF dynamic segment without a dynamic section")
    # SHT_DYNAMIC(6) for DT_NEEDED(1), SHT_DYNSYM(11) for undefined symbols.
    needed: list[str] = []
    undefined: list[str] = []
    for sh_type, offset, size, link, entsize in sections:
        if sh_type not in (6, 11):
            continue
        if link >= len(sections) or sections[link][0] != 3:
            raise ValueError("missing ELF dynamic string table")
        str_off, str_size = sections[link][1:3]
        minimum = dynamic.size if sh_type == 6 else sym_size
        if entsize < minimum or size % entsize or offset + size > len(data):
            raise ValueError("invalid ELF dynamic table")
        if sh_type == 6:
            for entry in range(offset, offset + size, entsize):
                tag, value = dynamic.unpack_from(data, entry)
                if tag == 0:
                    break
                if tag == 1:
                    needed.append(_string_at(data, str_off, str_size, value))
        else:
            for entry in range(offset, offset + size, entsize):
                name_at = struct.unpack_from(endian + "I", data, entry)[0]
                shndx = struct.unpack_from(endian + "H", data, entry + shndx_offset)[0]
                if shndx == 0 and name_at:
                    undefined.append(_string_at(data, str_off, str_size, name_at))
    return needed, undefined


def _macho_dylibs_and_undefined(data: bytes) -> tuple[list[str], list[str]]:
    if len(data) < 32 or data[:4] not in (
        b"\xcf\xfa\xed\xfe",
        b"\xce\xfa\xed\xfe",
    ):
        return [], []
    endian = "<"
    ncmds = struct.unpack_from(endian + "I", data, 16)[0]
    header_size, symbol_size = (32, 16) if data[:4] == b"\xcf\xfa\xed\xfe" else (28, 12)
    cursor = header_size
    dylibs: list[str] = []
    undefined: list[str] = []
    for _ in range(ncmds):
        if cursor + 8 > len(data):
            raise ValueError("truncated Mach-O load command")
        cmd, cmdsize = struct.unpack_from(endian + "II", data, cursor)
        if cmdsize < 8 or cursor + cmdsize > len(data):
            raise ValueError("invalid Mach-O load command size")
        # Weak, re-export and upward loads carry the LC_REQ_DYLD bit.
        if (cmd & 0x7fffffff) in (0xC, 0x18, 0x1F, 0x20, 0x23):
            if cmdsize < 24:
                raise ValueError("truncated Mach-O dylib command")
            name_off = struct.unpack_from(endian + "I", data, cursor + 8)[0]
            dylibs.append(_string_at(data, cursor, cmdsize, name_off))
        elif cmd == 0x2:  # LC_SYMTAB
            if cmdsize < 24:
                raise ValueError("truncated Mach-O symbol command")
            symoff, nsyms, stroff, strsize = struct.unpack_from(
                endian + "IIII", data, cursor + 8
            )
            if symoff + nsyms * symbol_size > len(data):
                raise ValueError("truncated Mach-O symbol table")
            for index in range(nsyms):
                entry = symoff + index * symbol_size
                n_type = data[entry + 4]
                if n_type & 0xE0 or n_type & 0x0E:  # Skip STAB and defined symbols.
                    continue
                strx = struct.unpack_from(endian + "I", data, entry)[0]
                if strx:
                    undefined.append(_string_at(data, stroff, strsize, strx))
        cursor += cmdsize
    return dylibs, undefined


def _pe_imports(data: bytes) -> list[str]:
    if data[:2] != b"MZ" or len(data) < 64:
        return []
    pe = struct.unpack_from("<I", data, 60)[0]
    if pe + 24 > len(data) or data[pe : pe + 4] != b"PE\0\0":
        return []
    count = struct.unpack_from("<H", data, pe + 6)[0]
    optional_size = struct.unpack_from("<H", data, pe + 20)[0]
    optional = pe + 24
    ranges = []
    for index in range(count):
        section = optional + optional_size + index * 40
        if section + 40 > len(data):
            break
        _virtual_size, rva, raw_size, raw = struct.unpack_from(
            "<IIII", data, section + 8
        )
        ranges.append((rva, raw_size, raw))

    def offset(rva: int) -> int:
        for start, size, raw in ranges:
            if start <= rva < start + size:
                return raw + rva - start
        raise ValueError("PE RVA outside file-backed sections")

    import_rva, import_size = struct.unpack_from("<II", data, optional + 112 + 8)
    libraries: list[str] = []
    if import_rva:
        for index in range(import_size // 20):
            at = offset(import_rva + index * 20)
            descriptor = struct.unpack_from("<IIIII", data, at)
            if descriptor == (0, 0, 0, 0, 0):
                break
            name_at = offset(descriptor[3])
            end = data.find(b"\0", name_at)
            libraries.append(data[name_at:end].decode("ascii", "replace").lower())
    return libraries


def linked_libraries(data: bytes) -> list[str]:
    if data[:4] == b"\x7fELF":
        return _elf_needed_and_undefined(data)[0]
    if data[:2] == b"MZ":
        return _pe_imports(data)
    return _macho_dylibs_and_undefined(data)[0]


def undefined_symbols(data: bytes) -> list[str]:
    if data[:4] == b"\x7fELF":
        return _elf_needed_and_undefined(data)[1]
    if data[:2] == b"MZ":
        return []
    return _macho_dylibs_and_undefined(data)[1]


def elf_executable_is_static(path: Path) -> bool:
    """Classify a loadable ELF executable, never a loader error string.

    Static means no interpreter or dynamic segment. Validate the program
    table and a file-backed executable entry before admitting that route.
    Symbol/import validation still belongs to check_native_linkage.
    """
    with path.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        if len(data) < 64 or data[:4] != b"\x7fELF" or data[4] not in (1, 2) or data[5] not in (1, 2):
            raise ValueError("invalid ELF executable header")
        wide = data[4] == 2
        endian = "<" if data[5] == 1 else ">"
        header = struct.Struct(endian + ("16sHHIQQQIHHHHHH" if wide else "16sHHIIIIIHHHHHH"))
        phdr = struct.Struct(endian + ("IIQQQQQQ" if wide else "IIIIIIII"))
        ident, kind, machine, version, entry, phoff, _, _, ehsize, phentsize, phnum, _, _, _ = header.unpack_from(data)
        if (ident[6] != 1 or version != 1 or kind not in (2, 3) or not machine or not entry
                or ehsize != header.size or phentsize != phdr.size or not phnum or phoff < ehsize
                or phoff + phnum * phentsize > len(data)):
            raise ValueError("invalid ELF executable program table")
        executable_entry = False
        dynamic = False
        for index in range(phnum):
            row = phdr.unpack_from(data, phoff + index * phentsize)
            if wide:
                ptype, flags, offset, virtual, _, filesz, memsz, align = row
            else:
                ptype, offset, virtual, _, filesz, memsz, flags, align = row
            if offset > len(data) or filesz > len(data) - offset:
                raise ValueError("ELF segment outside file")
            if ptype in (2, 3):  # PT_DYNAMIC, PT_INTERP
                dynamic = True
            if ptype == 1:  # PT_LOAD
                if filesz > memsz or (align > 1 and (align & (align - 1) or offset % align != virtual % align)):
                    raise ValueError("invalid ELF load segment")
                if flags & 1 and virtual <= entry < virtual + filesz:
                    executable_entry = True
        if not executable_entry:
            raise ValueError("ELF entry is not in a file-backed executable segment")
        return not dynamic


class PythonLinkageError(ValueError):
    def __init__(self, message: str, exit_code: int) -> None:
        super().__init__(message)
        self.exit_code = exit_code


def check_native_linkage(path: Path) -> list[str]:
    """Read each image once, including compiler images too large to copy."""
    with path.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        if len(data) < 64:
            raise ValueError("truncated native image")
        if data[:4] == b"\x7fELF":
            libraries, undefined = _elf_needed_and_undefined(data)
        elif data[:4] in (b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe"):
            libraries, undefined = _macho_dylibs_and_undefined(data)
        elif data[:2] == b"MZ":
            libraries, undefined = _pe_imports(data), []
        else:
            raise ValueError("unsupported native image")
    python_libraries = [name for name in libraries if "python" in name.lower()]
    if python_libraries:
        raise PythonLinkageError(f"binary links libpython: {python_libraries!r}", 21)
    python_symbols = [name for name in undefined if name.lstrip("_").startswith("Py")]
    if python_symbols:
        raise PythonLinkageError(f"binary imports CPython C-API symbols: {sorted(python_symbols)[:8]!r}", 23)
    return libraries


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", action="store_true", help="keep the work dir")
    args = parser.parse_args(argv)
    cc = os.environ.get("CC") or shutil.which("cc")
    if not cc:
        print("verify_nolibpython: a C compiler is required (set CC)", file=sys.stderr)
        return 127
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    make = shutil.which("make")
    if not make:
        print("verify_nolibpython: make is required", file=sys.stderr)
        return 127
    built = subprocess.run(
        [make, "-C", str(RUNTIME), f"PCC={os.environ.get('PCC', 'pcc')}",
         f"PYTHON={os.environ.get('PYTHON', sys.executable)}",
         "libpy_runtime_pcc_py.a"],
        cwd=str(ROOT),
        env=environment,
        check=False,
    )
    if built.returncode != 0:
        return built.returncode

    work = Path(tempfile.mkdtemp(prefix="pcc-nolibpython."))
    try:
        source = work / "nolibpython_smoke.c"
        binary = work / "nolibpython_smoke"
        source.write_text(_SMOKE_C, encoding="utf-8")
        compile_command = [
            cc,
            "-std=c11",
            f"-I{RUNTIME / 'include'}",
            str(source),
            str(ARCHIVE),
            "-o",
            str(binary),
        ]
        if os.name != "nt":
            compile_command += ["-lm", "-ldl", "-lpthread"]
        linked = subprocess.run(compile_command, check=False)
        if linked.returncode != 0:
            return linked.returncode
        ran = subprocess.run(
            [str(binary)], capture_output=True, text=True, check=False, timeout=120
        )
        if ran.stdout.strip() != "123":
            print(f"unexpected smoke output: {ran.stdout!r}", file=sys.stderr)
            return 20
        try:
            libraries = check_native_linkage(binary)
        except PythonLinkageError as error:
            print(error, file=sys.stderr)
            return error.exit_code
        print(
            "no-libpython smoke passed: "
            + str(binary)
            + " (libraries: " + (", ".join(libraries) or "none") + ")"
        )
        return 0
    finally:
        if not args.keep:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
