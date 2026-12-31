"""Every instruction form that an asm statement may use, against the system assembler.

arm64_asm_forms.py says which operands the encoder encodes exactly. Each form
is written with registers of both sizes, number 31, the ends of the ranges of
its immediates and each kind of address, and must give the bytes that the
system assembler gives. A line that the system assembler refuses may not
become an instruction that differs only by the operand that pcc overlooked.
"""
import itertools
import platform
import re
import shutil
import subprocess

import pytest

from pcc.backend.arm64_asm_forms import FORMS, exact
from pcc.backend.arm64_encode import EncodeError, assemble_text

LABEL = "Lpcc_asm_0_1"
SAMPLES = {
    "i": ("#0", "#1", "#7", "#0xff", "#4095", "#-1"), "l": (LABEL,), "c": ("eq", "lo", "gt", "le"),
    "z": ("lsl #16", "lsl #0"), "s": ("lsl #3", "lsr #1", "asr #31"), "t": ("ror #7", "lsr #28"),
    "b": ("[x3]", "[sp]"), "m": ("[x3]", "[x3, #16]", "[sp, #48]"),
    "n": ("[x3, x4]", "[x3, x4, lsl #3]", "[x3, x4, lsl #2]", "[x3, x4, lsl #1]"),
    "d": ("d5", "d31"), "e": ("s6",), "q": ("q7",),
}
SYSTEM = {"dmb": ("ish",), "dsb": ("ish", "sy"), "mrs": ("cntvct_el0", "cntfrq_el0", "fpcr", "tpidr_el0"), "msr": ("fpcr",)}


def _lines():
    for mnemonic, forms in FORMS.items():
        for form in forms:
            for size, scalar in itertools.product("wx" if set("rg") & set(form) else "w", "sd" if "f" in form else "s"):
                choices = []
                for index, letter in enumerate(form):
                    choices.append({
                        "r": (f"{size}{3 * index + 1}", size + ("zr" if index else "2")), "g": (f"{size}{3 * index + 2}",),
                        "x": (f"x{index + 9}", "xzr"), "w": (f"w{index + 10}", "wzr"), "f": (f"{scalar}{5 * index + 2}",),
                        "y": SYSTEM.get(mnemonic, ()),
                    }.get(letter) or SAMPLES[letter])
                for operands in itertools.product(*choices):
                    yield (mnemonic + " " + ", ".join(operands)).strip()
    for condition in "eq ne cs cc mi pl vs vc hi ls ge lt gt le".split():
        yield f"b.{condition} {LABEL}"


def _reference(lines, directory):
    """The words of the lines, or None and the numbers of the lines that are errors."""
    source, image = directory / "forms.s", directory / "forms.o"
    source.write_text(f".text\n{LABEL}:\n" + "\n".join(lines) + "\n")
    built = subprocess.run(["cc", "-c", str(source), "-o", str(image)], capture_output=True, text=True, timeout=60)
    if built.returncode:
        return None, {int(number) - 3 for number in re.findall(r"forms\.s:(\d+):\d+: error", built.stderr)}
    shown = subprocess.run(["otool", "-X", "-t", str(image)], capture_output=True, text=True, timeout=60).stdout
    return [int(word, 16) for word in shown.split() if len(word) == 8], set()


def _owned(line, position):
    try:
        text = f"{LABEL}:\n" + "nop\n" * position + exact(line)
        return int.from_bytes(assemble_text(text).code[-4:], "little")
    except EncodeError:
        return None


@pytest.mark.integration
@pytest.mark.skipif(platform.system() != "Darwin" or platform.machine() != "arm64" or shutil.which("otool") is None,
                    reason="needs the system assembler of an Apple silicon Mac")
def test_each_form_encodes_as_the_system_assembler_does(tmp_path):
    lines = list(dict.fromkeys(_lines()))
    _, refused = _reference(lines, tmp_path)
    accepted = [line for index, line in enumerate(lines) if index not in refused]
    words, _ = _reference(accepted, tmp_path)
    assert len(words) == len(accepted) > 1700
    different = [(line, hex(word)) for index, (line, word) in enumerate(zip(accepted, words))
                 if _owned(line, index) != word]
    assert different == []
    assert {line.split()[0] for line in accepted} >= set(FORMS)


@pytest.mark.parametrize("line", [
    "cmp x0, x1, lsl #3", "ret x5", "add x0, w1, x2", "add w1, wzr, #1", "add x0, x1, w2, uxtw", "mul x0, x1, w2",
    "sxtb x0, x1", "ldrb x0, [x1]", "ldr x0, [x1], #8", "ldr x0, [x1, #8]!", "csel x0, x1, x2, xx", "b.xx " + LABEL,
    "fadd d0, d1, s2", "movk x0, #1, lsr #16", "adr x0, symbol", "bl function", "nop x0", "unknown x0",
    "add x0, x1, #4096", "ldr x0, [x1, #3]", "lsl w0, w1, #32", "and x0, x1, #0",
])
def test_a_line_outside_the_table_is_an_error(line):
    assert _owned(line, 0) is None


def test_spelling_is_normalized():
    assert exact("ADD  X0 ,X1,  4") == "add x0, x1, #4"
    assert exact("ldr x0,[ x1 , 8 ]") == "ldr x0, [x1, #8]"
    assert exact("lsl x0, x1, x2") == "lslv x0, x1, x2"
    assert exact("cmp w3, #-2") == "adds wzr, w3, #2"
