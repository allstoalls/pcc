"""The A64 instructions that a person may write in an asm statement.

The encoder (arm64_instruction.py) trusts its caller: it was made for the
lines of pcc's own code generator and does not look at an operand that they
never have. This table says which operands of which instruction it encodes
exactly. Any other line is an error here, never different code. Arm ARM,
"A64 Base Instruction Descriptions" and "Scalar floating-point".
"""
import re

from pcc.backend.arm64_encode import EncodeError
from pcc.backend.arm64_instruction import _SCALAR_FP_BINARY

# One letter for each operand. `r` is a general register and `f` a scalar
# floating-point register, each of one size in the whole instruction; `g` is an
# `r` where number 31 would be the stack pointer.
_OPERANDS = {
    "r": r"([wx])(?:[12]?[0-9]|30|zr)", "x": r"x(?:[12]?[0-9]|30|zr)", "w": r"w(?:[12]?[0-9]|30|zr)",
    "g": r"([wx])(?:[12]?[0-9]|30)", "f": r"([sd])(?:[12]?[0-9]|3[01])", "d": r"d(?:[12]?[0-9]|3[01])", "e": r"s(?:[12]?[0-9]|3[01])",
    "h": r"h(?:[12]?[0-9]|3[01])", "q": r"q(?:[12]?[0-9]|3[01])", "i": r"#-?(?:0x[0-9a-f]+|[0-9]+)", "l": r"Lpcc_asm_[0-9]+_[0-9]+",
    "c": r"eq|ne|cs|hs|cc|lo|mi|pl|vs|vc|hi|ls|ge|lt|gt|le", "z": r"lsl #[0-9]+", "s": r"(?:lsl|lsr|asr) #[0-9]+",
    "t": r"(?:lsl|lsr|asr|ror) #[0-9]+", "b": r"\[(?:x(?:[12]?[0-9]|30)|sp)\]",
    "m": r"\[(?:x(?:[12]?[0-9]|30)|sp)(?:, #-?(?:0x[0-9a-f]+|[0-9]+))?\]",
    "n": r"\[(?:x(?:[12]?[0-9]|30)|sp), x(?:[12]?[0-9]|30|zr)(?:, lsl #[0-9])?\]", "y": r"[a-z][a-z0-9_]*",
}
_FORMS = {
    "add sub": "rrr rrrs ggi", "adds subs": "rrr rrrs rgi", "and orr eor": "rrr rrrt gri", "mov": "rr ri",
    "movz movk movn": "ri riz", "lsl lsr asr": "rri", "lslv lsrv asrv": "rrr", "mul sdiv udiv": "rrr",
    "smulh umulh": "xxx", "smull umull": "xww", "madd": "xxxx", "msub": "rrrr", "neg mvn clz rbit rev rev16": "rr",
    "sxtb sxth": "ww xw", "sxtw": "xw", "cmp": "rr gi", "tst": "rr ri", "csel csinv": "rrrc", "cset": "rc", "cneg": "rrc",
    "ldr str": "rm rn dm em qm", "ldrb strb ldrh strh": "wm wn", "ldrsw": "xm", "ldur stur": "rm dm em qm",
    "ldurb sturb ldurh sturh": "wm", "ldp stp": "rrm", "ldxr ldaxr ldar stlr": "rb",
    "ldxrb ldxrh ldaxrb ldaxrh ldarb ldarh stlrb stlrh": "wb", "stxr stlxr": "wrb", "stxrb stxrh stlxrb stlxrh": "wwb",
    "adr": "xl", "b": "l", "cbz cbnz": "rl", "tbz tbnz": "ril", "br blr": "x", "nop yield clrex isb": "", "dmb": "y", "dsb": "y",
    "mrs": "xy", "msr": "yx", "svc brk": "i", " ".join(_SCALAR_FP_BINARY): "fff", "fcmp": "ff", "fcsel": "fffc",
    "fneg fabs fsqrt frintn frintp frintm frintz": "ff", "fmov": "ff ew we dx xd", "fcvt": "de ed eh dh he hd",
    "scvtf ucvtf": "fr", "fcvtzs fcvtzu": "rf",
}
FORMS = {mnemonic: tuple(forms.split()) or ("",) for names, forms in _FORMS.items() for mnemonic in names.split()}
_NEGATED = {"add": "sub", "sub": "add", "adds": "subs", "subs": "adds"}
_SPLIT = re.compile(r",(?![^\[]*\])")


def exact(line: str) -> str:
    """The line in the spelling that the encoder reads, or EncodeError."""
    mnemonic, _, rest = line.strip().partition(" ")
    mnemonic, operands = mnemonic.lower(), []
    for text in _SPLIT.split(rest) if rest.strip() else ():
        text = " ".join(text.split())
        if not text.startswith("Lpcc_asm_"):
            text = re.sub(r" ?, ?", ", ", text.lower()).replace("[ ", "[").replace(" ]", "]")
            text = re.sub(r"^(?=-?[0-9])|(?<=, )(?=-?[0-9])|(?<=lsl |lsr |asr |ror )(?=[0-9])", "#", text)
        operands.append(text)
    if mnemonic in ("lsl", "lsr", "asr") and len(operands) == 3 and not operands[2].startswith("#"):
        mnemonic += "v"
    if mnemonic == "cmp" and len(operands) == 2 and operands[1].startswith("#-"):
        mnemonic, operands = "subs", [operands[0][:1] + "zr", *operands]
    if operands and operands[-1].startswith("#-") and mnemonic in _NEGATED:
        mnemonic, operands[-1] = _NEGATED[mnemonic], "#" + operands[-1][2:]
    forms = FORMS.get(mnemonic, ())
    if mnemonic.startswith("b.") and re.fullmatch(_OPERANDS["c"], mnemonic[2:]):
        forms = ("l",)
    if not any(_matches(form, operands) for form in forms):
        raise EncodeError("the operands of " + repr(line) + " are not in the table of asm statements")
    return mnemonic + (" " + ", ".join(operands) if operands else "")


def _matches(form, operands):
    if len(form) != len(operands):
        return False
    sizes: dict[str, str] = {}
    for letter, text in zip(form, operands):
        found = re.fullmatch(_OPERANDS[letter], text)
        if found is None or letter in "grf" and sizes.setdefault("f" if letter == "f" else "r", found[1]) != found[1]:
            return False
    return True
