"""System instructions: exact words, and an as(1) reference where one exists."""
import platform
import shutil
import struct
import subprocess

import pytest

from pcc.backend import macho_spec as spec
from pcc.backend.aarch64_system import SYSTEM_REGISTERS
from pcc.backend.arm64_encode import EncodeError, assemble_text

_PLAIN = [
    "eret", "wfi", "isb", "dsb sy", "dsb ish", "dsb ishst", "dmb ish",
    "tlbi vmalle1is", "tlbi vaae1is, x3", "msr daifset, #15", "msr spsel, #1",
    "svc #0", "hvc #0", "smc #0", "hvc #7",
    "stp q0, q1, [sp, #304]", "stp q30, q31, [x9, #-1024]", "ldp q6, q7, [sp, #1008]",
]
_TRANSFERS = [
    line
    for name, entry in SYSTEM_REGISTERS.items()
    for line in (["mrs x7, " + name] + (["msr " + name + ", x30"] if entry[5] == "rw" else []))
]
CORPUS = _PLAIN + _TRANSFERS


def _words(lines):
    code = assemble_text("_f:\n" + "".join("  " + line + "\n" for line in lines)).code
    return struct.unpack("<" + str(len(code) // 4) + "I", code)


@pytest.mark.parametrize("line,word", [
    ("eret", 0xD69F03E0),
    ("msr vbar_el1, x9", 0xD518C009),
    ("msr cpacr_el1, x9", 0xD5181049),
    ("mrs x0, currentel", 0xD5384240),
    ("mrs x1, esr_el1", 0xD5385201),
    ("msr cntp_tval_el0, x9", 0xD51BE209),
    ("msr sp_el0, x9", 0xD5184109),
    ("mrs x0, nzcv", 0xD53B4200),
    ("msr tpidr_el0, x0", 0xD51BD040),
    ("hvc #0", 0xD4000002),
])
def test_known_words(line, word):
    assert _words([line]) == (word,)


@pytest.mark.pcc_gate(unavailable=(
    None if platform.system() == "Darwin" and platform.machine() == "arm64" and shutil.which("xcrun")
    else "needs the Darwin arm64 assembler"
))
def test_every_system_instruction_matches_as(tmp_path):
    source = tmp_path / "system.s"
    output = tmp_path / "system.o"
    source.write_text(".text\n_f:\n" + "".join("  " + line + "\n" for line in CORPUS))
    subprocess.run(["xcrun", "as", "-arch", "arm64", "-o", str(output), str(source)], check=True, timeout=60)
    obj = spec.parse_object(output.read_bytes())
    section = obj.sections()[0]
    code = obj.data[section["offset"]:section["offset"] + section["size"]]
    reference = struct.unpack("<" + str(len(code) // 4) + "I", code)
    ours = _words(CORPUS)
    assert len(ours) == len(reference) == len(CORPUS)
    assert [(line, hex(a), hex(b)) for line, a, b in zip(CORPUS, ours, reference) if a != b] == []


@pytest.mark.parametrize("line", [
    "mrs x0, hcr_el2", "msr currentel, x0", "msr esr_el1, w0", "mrs sp, esr_el1",
    "msr daifset, #1", "msr spsel, #0", "dsb nsh", "isb sy", "tlbi alle2",
    "tlbi vaae1is", "tlbi vaae1is, w0", "tlbi vaae1is, sp", "hvc #65536", "eret x0",
    "stp q0, q1, [sp, #8]", "stp q0, q1, [sp, #1024]", "stp q0, q1, [sp, #16]!",
    "stp q0, x1, [sp, #16]", "stp q0, q32, [sp, #16]",
])
def test_unlisted_system_instruction_is_rejected(line):
    with pytest.raises(EncodeError):
        _words([line])
