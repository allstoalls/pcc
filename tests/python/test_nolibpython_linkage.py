from __future__ import annotations

import struct
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.verify_nolibpython import check_native_linkage, linked_libraries, undefined_symbols

REPO_ROOT = Path(__file__).absolute().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "verify_nolibpython.py"


def test_verify_nolibpython_uses_the_system_cc_without_clang_flags():
    text = SCRIPT.read_text(encoding="utf-8")
    assert 'os.environ.get("CC")' in text
    assert '"clang"' not in text


def test_verify_nolibpython_script_is_importable():
    result = subprocess.run(
        [sys.executable, "-m", "py_compile", str(SCRIPT)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr


def test_verify_nolibpython_reports_libraries_without_host_tools():
    """The linkage inspection parses the artifact, not ldd/readelf/nm."""

    text = SCRIPT.read_text(encoding="utf-8")
    assert "_elf_needed_and_undefined" in text
    assert "_macho_dylibs_and_undefined" in text
    assert "_pe_imports" in text
    for host_tool in ("ldd", "readelf", "otool", "objdump"):
        assert f'"{host_tool}"' not in text


@pytest.mark.parametrize("bits", [32, 64])
def test_elf_dynamic_names_are_offsets_into_the_linked_string_table(bits, tmp_path):
    # ELF gABI, Dynamic Linking (DT_NEEDED) and Symbol Table (st_name).
    wide = bits == 64
    names = b"\0libpython3.15.so\0Py_Initialize\0Py_defined\0"
    image = bytearray(640)
    image[:6] = b"\x7fELF" + bytes([2 if wide else 1, 1])
    section = struct.Struct("<IIQQQQIIQQ" if wide else "<IIIIIIIIII")
    dynamic = struct.Struct("<QQ" if wide else "<II")
    symbol = struct.Struct("<IBBHQQ" if wide else "<IIIBBH")
    struct.pack_into("<Q" if wide else "<I", image, 40 if wide else 32, 64)
    struct.pack_into("<HH", image, 58 if wide else 46, section.size, 4)
    section.pack_into(image, 64 + section.size, 0, 3, 0, 0, 512, len(names), 0, 0, 1, 0)
    section.pack_into(image, 64 + 2*section.size, 0, 6, 0, 0, 320, 2*dynamic.size, 1, 0, 8, dynamic.size)
    section.pack_into(image, 64 + 3*section.size, 0, 11, 0, 0, 368, 3*symbol.size, 1, 0, 8, symbol.size)
    image[512:512 + len(names)] = names
    dynamic.pack_into(image, 320, 1, 1)
    symbol.pack_into(image, 368 + symbol.size, names.index(b"Py_Initialize"), 0, 0, 0, 0, 0)
    symbol.pack_into(image, 368 + 2*symbol.size, names.index(b"Py_defined"), 0, 0,
                     int(wide), 0, int(not wide))
    assert linked_libraries(image) == ["libpython3.15.so"]
    assert undefined_symbols(image) == ["Py_Initialize"]
    binary = tmp_path / "pcc1"
    binary.write_bytes(image)
    with pytest.raises(ValueError, match="links libpython"):
        check_native_linkage(binary)
    # Out-of-range names must not consume bytes from another section.
    dynamic.pack_into(image, 320, 1, len(names))
    with pytest.raises(ValueError, match="string table"):
        linked_libraries(image)


@pytest.mark.parametrize("cmd", [0xC, 0x80000018, 0x8000001F, 0x20, 0x80000023])
def test_macho_dylib_commands_and_undefined_nlist_string_indices(cmd, tmp_path):
    # Mach-O loader.h / nlist.h, including LC_REQ_DYLD commands.
    image = bytearray(208)
    image[:4] = b"\xcf\xfa\xed\xfe"
    struct.pack_into("<II", image, 16, 2, 80)
    struct.pack_into("<III", image, 32, cmd, 56, 24)
    image[56:56 + 15] = b"libpython.dylib"
    names = b"\0_Py_Initialize\0_Py_defined\0"
    struct.pack_into("<6I", image, 88, 2, 24, 112, 2, 144, len(names))
    struct.pack_into("<IB", image, 112, 1, 1)
    struct.pack_into("<IB", image, 128, names.index(b"_Py_defined"), 0xF)
    image[144:144 + len(names)] = names
    assert linked_libraries(image) == ["libpython.dylib"]
    assert undefined_symbols(image) == ["_Py_Initialize"]
    image[56:71] = b"libSystem.dylib"
    binary = tmp_path / "smoke"
    binary.write_bytes(image)
    with pytest.raises(ValueError, match="CPython C-API"):
        check_native_linkage(binary)


def test_sectionless_dynamic_elf_is_not_static_evidence(tmp_path):
    binary = tmp_path / "stage"
    image = bytearray(120)
    image[:6] = b"\x7fELF\x02\x01"
    struct.pack_into("<Q", image, 32, 64)
    struct.pack_into("<HH", image, 54, 56, 1)
    struct.pack_into("<I", image, 64, 2)
    binary.write_bytes(image)
    with pytest.raises(ValueError, match="dynamic segment"):
        check_native_linkage(binary)
