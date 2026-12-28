"""Short jumps written into the assembly text, for a driver that knows only long ones.

``short_jumps`` repeats whole assemblies: a mark after each jump tells where it
ends, and a jump whose label is near becomes two ``.byte`` items. This shares
nothing with ``pcc/backend/x86_64_short_jumps.py`` but the rule for which jumps
may change, so the two can be compared byte for byte.
"""

from __future__ import annotations

import re

_JUMP = re.compile(r"\s*(j[a-z]+)\s+([.$A-Za-z_][.$\w]*)\s*$")
_CONDITIONS = {
    "o": 0, "no": 1, "b": 2, "c": 2, "nae": 2, "ae": 3, "nb": 3, "nc": 3, "e": 4, "z": 4, "ne": 5, "nz": 5, "be": 6, "na": 6, "a": 7, "nbe": 7,
    "s": 8, "ns": 9, "p": 10, "pe": 10, "np": 11, "po": 11, "l": 12, "nge": 12, "ge": 13, "nl": 13, "le": 14, "ng": 14, "g": 15, "nle": 15,
}
_MARK = ".Lpcc_test_after_jump_"


def _candidates(lines):
    """Line number -> (mnemonic, label) of the jumps to a private label of the same section with no padding between."""
    section, pads, places, jumps, public = ".text", {}, {}, {}, set()
    for number, line in enumerate(lines):
        text = line.strip()
        if text in (".text", ".data"):
            section = text
        elif text.startswith(".section"):
            section = text
        elif text.startswith((".globl ", ".weak ")):
            public.add(text.split(None, 1)[1].strip())
        elif text.startswith(".p2align"):
            pads[section] = pads.get(section, 0) + 1
        elif text.endswith(":"):
            places[text[:-1]] = (section, pads.get(section, 0))
        elif (match := _JUMP.match(line)) and (match[1] == "jmp" or match[1][1:] in _CONDITIONS):
            jumps[number] = (match[1], match[2], (section, pads.get(section, 0)))
    return {number: (mnemonic, label) for number, (mnemonic, label, place) in jumps.items()
            if label not in public and places.get(label) == place}


def short_jumps(text, assemble_keeping_labels):
    lines = text.splitlines()
    try:
        jumps = _candidates(lines)
        short = set()
        while True:
            written = []
            for number, line in enumerate(lines):
                if number not in jumps:
                    written.append(line)
                    continue
                mnemonic, label = jumps[number]
                if number in short:
                    opcode = 0xEB if mnemonic == "jmp" else 0x70 + _CONDITIONS[mnemonic[1:]]
                    line = f"  .byte {opcode}\n  .byte {label} - {_MARK}{number}"
                written += [line, f"{_MARK}{number}:"]
            result = "\n".join(written) + "\n"
            marks = {f"{_MARK}{number}" for number in jumps} | {label for _, label in jumps.values()}
            # An empty stack map section is refused when no maps come with it.
            probe = re.sub(r"\.section \.pcc_stackmaps[^\n]*", ".section .rodata", result)
            values = {symbol.name: symbol.value for symbol in assemble_keeping_labels(probe, marks).symbols}
            near = set()
            for number, (mnemonic, label) in jumps.items():
                away = values[label] - values[f"{_MARK}{number}"]
                own = 0 if away >= 0 or number in short else 3 if mnemonic == "jmp" else 4
                if number not in short and -128 <= away + own <= 127:
                    near.add(number)
            if not near:
                return result
            short |= near
    except Exception:
        return text  # The driver gives its own diagnostic for this text.


def with_short_jumps(module):
    """Let every entry point of a frozen driver see the text with short jumps."""
    keeping = module.assemble_file_keeping_labels
    for name in ("assemble_file", "assemble_file_keeping_labels", "assemble_file_with_stack_maps", "assemble_file_with_stack_maps_keeping_labels"):
        real = getattr(module, name)
        module.__dict__[name] = lambda text, *rest, _real=real, **named: _real(short_jumps(text, keeping), *rest, **named)
    return module
