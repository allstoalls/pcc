"""ELF publication binds the merged precise root table to the linked image."""
from dataclasses import replace
import struct

import pytest

from pcc.backend import elf_x86_64 as e
from pcc.backend.precise_stackmap import (
    ARCH_AARCH64,
    ARCH_X86_64,
    FunctionStackMap,
    LOCATION_MANAGED,
    LOCATION_OWNED,
    LOCATION_STACK_INDIRECT,
    NO_BASE,
    PRECISE_STACKMAP_TABLE_SYMBOL,
    PreciseStackMap,
    SAFEPOINT_ENTRY,
    SafepointRecord,
    StackMapLocation,
    decode_stack_map,
    encode_stack_map,
    function_address_offsets,
    function_id,
    safepoint_id,
)


def _object(name, arch, *, publish=False, local=False):
    machine = e.EM_X86_64 if arch == ARCH_X86_64 else e.EM_AARCH64
    record = SafepointRecord(
        safepoint_id(name, 0, SAFEPOINT_ENTRY),
        4,
        SAFEPOINT_ENTRY,
        (
            StackMapLocation(
                kind=LOCATION_STACK_INDIRECT,
                flags=LOCATION_MANAGED | LOCATION_OWNED,
                register=6 if arch == ARCH_X86_64 else 29,
                base_index=NO_BASE,
                offset=-8,
            ),
        ),
    )
    payload = encode_stack_map(PreciseStackMap(
        arch=arch,
        functions=(FunctionStackMap(
            function_id=function_id(name),
            function_address=0,
            code_size=32,
            frame_size=16,
            records=(record,),
        ),),
    ))
    address_offset = function_address_offsets(payload)[0]
    relocation = e.R_X86_64_64 if machine == e.EM_X86_64 else 257
    # This is a linking fixture, not executable instructions for either ISA.
    sections = [
        e.ElfSection(
            ".text", e.SHT_PROGBITS, e.SHF_ALLOC | e.SHF_EXECINSTR,
            16, b"\x90" * 32,
        ),
        e.ElfSection(
            ".pcc_stackmaps", e.SHT_PROGBITS, e.SHF_ALLOC, 8, payload,
            relocations=(e.ElfRelocation(address_offset, 1, relocation),),
        ),
    ]
    symbols = [
        e.ElfSymbol.null(),
        e.ElfSymbol(name, 1, 0, 32, e.STB_LOCAL if local else e.STB_GLOBAL, e.STT_FUNC),
    ]
    if publish:
        symbols.append(e.ElfSymbol(
            PRECISE_STACKMAP_TABLE_SYMBOL, e.SHN_UNDEF, 0, 0,
            e.STB_GLOBAL, e.STT_NOTYPE,
        ))
        sections.append(e.ElfSection(
            ".data", e.SHT_PROGBITS, e.SHF_ALLOC | e.SHF_WRITE, 8, b"\0" * 8,
            relocations=(e.ElfRelocation(0, 2, relocation),),
        ))
    return e.ElfObject(tuple(sections), tuple(symbols), machine)


@pytest.mark.parametrize("arch", (ARCH_X86_64, ARCH_AARCH64))
def test_elf_publishes_merged_stackmaps_at_reserved_anchor(arch):
    objects = [
        _object("_start", arch, publish=True),
        _object("local_target", arch, local=True),
    ]
    # Exercise the owned ELF serialization and parsing boundaries.
    objects = [e.parse_relocatable(e.emit_relocatable(obj)) for obj in objects]
    image = e.link_static_executable(objects, entry="_start")
    phnum = e._ELF_HEADER.unpack_from(image)[10]
    headers = [
        e._PROGRAM_HEADER.unpack_from(image, e._ELF_HEADER.size + i * e._PROGRAM_HEADER.size)
        for i in range(phnum)
    ]
    table = [h for h in headers if h[0] == e.PT_LOAD and h[1] == e.PF_R]
    assert len(table) == 1
    _, _, offset, address, _, size, _, _ = table[0]
    merged = decode_stack_map(
        bytes(image[offset:offset + size]), expected_arch=arch, final_image=True,
    )
    addresses = {f.function_id: f.function_address for f in merged.functions}
    start = e.parse_static_executable(image)["entry"]
    assert addresses == {
        function_id("_start"): start,
        function_id("local_target"): start + 32,
    }
    rw = next(h for h in headers if h[0] == e.PT_LOAD and h[1] & e.PF_W)
    assert struct.unpack_from("<Q", image, rw[2])[0] == address
    assert image.count(b"PCCSMAP1") == 1


@pytest.mark.parametrize("arch", (ARCH_X86_64, ARCH_AARCH64))
def test_elf_unrequested_stackmap_sections_remain_separate(arch):
    image = e.link_static_executable([
        _object("_start", arch), _object("local_target", arch, local=True),
    ])
    assert image.count(b"PCCSMAP1") == 2


def test_elf_stackmap_publication_refuses_missing_inputs():
    obj = _object("_start", ARCH_X86_64, publish=True)
    # Keep the pointer relocation; remove only the table input.
    obj = replace(obj, sections=(obj.sections[0], obj.sections[2]))
    with pytest.raises(e.ElfError, match="no input maps"):
        e.link_static_executable([obj])


def test_elf_stackmap_publication_refuses_duplicate_function_identity():
    with pytest.raises(e.ElfError, match="duplicate published stack-map function id"):
        e.link_static_executable([
            _object("_start", ARCH_X86_64, publish=True),
            _object("_start", ARCH_X86_64, local=True),
        ])


def test_elf_stackmap_publication_refuses_input_anchor_definition():
    obj = _object("_start", ARCH_X86_64)
    anchor = e.ElfSymbol(
        PRECISE_STACKMAP_TABLE_SYMBOL, e.SHN_ABS, 0, 0, e.STB_GLOBAL, e.STT_NOTYPE,
    )
    obj = replace(obj, symbols=obj.symbols + (anchor,))
    with pytest.raises(e.ElfError, match="must be linker-owned"):
        e.link_static_executable([obj])


@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64",))
def test_elf_published_table_is_readable_by_the_running_image(tmp_path):
    import subprocess

    # movabs rax, anchor; check magic and function count; sys_exit(status).
    # The linker's absolute relocation supplies the runtime address. The
    # mapped table is read by the actual Linux process, not a host decoder.
    code = (
        b"\x48\xb8" + b"\0" * 8
        + b"\x81\x38PCCS\x75\x0f"
        + b"\x83\x78\x0c\x02\x75\x09"
        + b"\x31\xff\xb8\x3c\0\0\0\x0f\x05"
        + b"\xbf\x01\0\0\0\xb8\x3c\0\0\0\x0f\x05"
        + b"\x90" * 3
    )
    assert len(code) == 48
    obj = _object("_start", ARCH_X86_64, publish=True)
    original = decode_stack_map(obj.sections[1].data)
    function = replace(original.functions[0], code_size=len(code))
    payload = encode_stack_map(replace(original, functions=(function,)))
    text = replace(
        obj.sections[0], data=code,
        relocations=(e.ElfRelocation(2, 2, e.R_X86_64_64),),
    )
    stackmap = replace(obj.sections[1], data=payload)
    symbols = (obj.symbols[0], replace(obj.symbols[1], size=len(code)), obj.symbols[2])
    # Remove the unused data pointer so the only anchor reference is code.
    obj = replace(obj, sections=(text, stackmap), symbols=symbols)
    image = e.link_static_executable([
        obj, _object("local_target", ARCH_X86_64, local=True),
    ])
    path = tmp_path / "table-probe"
    path.write_bytes(image)
    path.chmod(0o700)
    result = subprocess.run([str(path)], capture_output=True, timeout=10)
    assert (result.returncode, result.stdout, result.stderr) == (0, b"", b"")


def test_elf_stackmap_publication_refuses_empty_function_inventory():
    obj = _object("_start", ARCH_X86_64, publish=True)
    empty = encode_stack_map(PreciseStackMap(arch=ARCH_X86_64, functions=()))
    section = replace(obj.sections[1], data=empty, relocations=())
    obj = replace(obj, sections=(obj.sections[0], section, obj.sections[2]))
    with pytest.raises(e.ElfError, match="no input maps"):
        e.link_static_executable([obj])
