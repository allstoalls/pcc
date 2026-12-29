"""setjmp and longjmp of the static Linux link, and when a program gets them."""
from pathlib import Path
import re

import pytest

from pcc.backend.elf_x86_64 import (
    EM_X86_64, SHN_UNDEF, STB_GLOBAL, STT_FUNC, STT_NOTYPE, ElfError, ElfObject, ElfRelocation,
    ElfSection, ElfSymbol, _link_static_executable_image, _global_state, R_X86_64_PLT32,
)
from pcc.backend.linux_jump_intrinsics import JUMP_FUNCTIONS, assembly, jump_object

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures/native"
# Bytes of the registers in the GNU C library's jmp_buf; the flag and the mask follow.
REGISTERS = {True: 176, False: 64}


@pytest.mark.parametrize("aarch64", [True, False])
def test_buffer_has_the_layout_of_the_c_library(aarch64):
    text = assembly(aarch64)
    if aarch64:
        saved = {int(offset or 0): size for size, offset in (
            (16 if "stp" in line else 4 if " w1," in line else 8, re.search(r"\[x0(?:, #(\d+))?\]", line)[1])
            for line in text.split("\nlongjmp:")[0].splitlines() if re.match(r"  st[rp] ", line))}
        mask = "add x2, x0, #184"
    else:
        saved = {int(offset or 0): 4 if width == "DWORD" else 8
                 for width, offset in re.findall(r"mov (DWORD|QWORD) PTR \[rdi(?: \+ (\d+))?\],", text)}
        mask = "lea rdx, [rdi + 72]"
    flag = REGISTERS[aarch64]
    assert saved.pop(flag) == 4 and mask in text
    end = 0
    for offset in sorted(saved):
        assert offset == end or (aarch64 and (end, offset) == (96, 104))  # one word is unused
        end = offset + saved[offset]
    assert end == flag


@pytest.mark.parametrize("aarch64", [True, False])
def test_object_defines_every_jump_function_and_needs_nothing(aarch64):
    definitions, undefined = _global_state([jump_object(aarch64)])
    assert set(definitions) == set(JUMP_FUNCTIONS) and not undefined


def _caller(*names):
    """An x86-64 _start with one call for each name."""
    data = b"\xe8\0\0\0\0" * len(names) + b"\x0f\x0b"
    symbols = [ElfSymbol.null(), ElfSymbol("_start", 1, 0, len(data), STB_GLOBAL, STT_FUNC)]
    symbols += [ElfSymbol(name, SHN_UNDEF, 0, 0, STB_GLOBAL, STT_NOTYPE) for name in names]
    text = ElfSection(".text", 1, 6, 16, data, relocations=tuple(
        ElfRelocation(5 * index + 1, index + 2, R_X86_64_PLT32, -4) for index in range(len(names))))
    return ElfObject((text,), tuple(symbols), EM_X86_64)


def test_program_gets_the_functions_only_when_it_names_one():
    machine_code = next(section.data for section in jump_object(False).sections if section.name == ".text")
    assert machine_code in bytes(_link_static_executable_image([_caller("_setjmp", "longjmp")]))
    assert machine_code not in bytes(_link_static_executable_image([_caller()]))
    own = _caller("setjmp")
    own = ElfObject(own.sections, own.symbols[:2] + (ElfSymbol("setjmp", 1, 5, 2, STB_GLOBAL, STT_FUNC),), EM_X86_64)
    assert machine_code not in bytes(_link_static_executable_image([own]))
    with pytest.raises(ElfError, match="undefined static ELF symbols: other$"):
        _link_static_executable_image([_caller("setjmp", "other")])


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux",))
@pytest.mark.parametrize("name,expected", [
    ("setjmp_live_values", "6154\n7846\n"),
    ("setjmp_signal_mask", "3 alarms, value 5\n1481.500 -1019.000\n"),
])
def test_programs_return_to_setjmp(tmp_path, pcc_runtime_archive, monkeypatch, name, expected):
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from tests.owned_c_corpus import run_owned_c_corpus

    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    source = FIXTURES / (name + ".c")
    result = run_owned_c_corpus(CEvaluator(), [TranslationUnit(source.name, str(source), source.read_text())],
                                base_dir=str(tmp_path), timeout=30)
    assert (result.returncode, result.stdout, result.stderr) == (0, expected, "")
