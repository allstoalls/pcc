"""Far conditional branches on the system assembler routes.

pcc's own assembler relaxes a conditional branch whose target is out of
reach.  The system assembler (PCC_SELF_LINK=cc, PCC_SELF_OBJ=system-as)
does not and stopped with "fixup value out of range": a protobuf decoder
function placed a ``tbz`` slow path 40 KiB away, past tbz's 32 KiB reach.
relax_far_branches_for_system_assembler rewrites such a branch as the
opposite condition over an unconditional ``b`` before the text reaches it.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from pcc.backend.self_backend_aarch64_darwin import (
    relax_far_branches_for_system_assembler as relax,
)


def _function(gap: int) -> str:
    lines = [
        ".section __DATA,__const",
        "L_table:",
        "  .quad L_far",
        ".section __TEXT,__text,regular,pure_instructions",
        ".globl _f",
        ".p2align 2",
        "_f:",
        "  tbz x0, #0, L_far",
        "  tbnz w1, #3, L_far",
        "  cbz x1, L_near",
        "  b.eq L_far2",
        "L_near:",
    ]
    lines += ["  nop"] * gap
    lines += ["L_far:", "  mov x0, #1", "  ret", "L_far2:", "  ret", ""]
    return "\n".join(lines)


def test_only_out_of_reach_branches_are_rewritten():
    near = _function(100)
    assert relax(near) == near
    relaxed = relax(_function(9000)).split("\n")
    start = relaxed.index("_f:") + 1
    assert relaxed[start:start + 8] == [
        "  tbnz x0, #0, L_pcc_far_branch_0",
        "  b L_far",
        "L_pcc_far_branch_0:",
        "  tbz w1, #3, L_pcc_far_branch_1",
        "  b L_far",
        "L_pcc_far_branch_1:",
        # 36 KiB is within b.cond's and cbz's 1 MiB.
        "  cbz x1, L_near",
        "  b.eq L_far2",
    ]
    # Data sections are neither measured nor rewritten.
    assert relaxed[:3] == _function(9000).split("\n")[:3]


def test_conditional_branch_beyond_one_mebibyte_is_inverted():
    lines = [".text", "_g:", "  b.lt L_end", "  cbnz w2, L_end"]
    lines += ["  nop"] * 270000
    lines += ["L_end:", "  ret"]
    relaxed = relax("\n".join(lines)).split("\n")
    assert relaxed[2:8] == [
        "  b.ge L_pcc_far_branch_0",
        "  b L_end",
        "L_pcc_far_branch_0:",
        "  cbz w2, L_pcc_far_branch_1",
        "  b L_end",
        "L_pcc_far_branch_1:",
    ]


@pytest.mark.skipif(sys.platform != "darwin", reason="Mach-O AArch64 system assembler")
def test_system_assembler_accepts_relaxed_text(tmp_path: Path):
    text = _function(9000)
    raw = tmp_path / "raw.s"
    raw.write_text(text, encoding="utf-8")
    failed = subprocess.run(
        ["cc", "-c", str(raw), "-o", str(tmp_path / "raw.o")],
        capture_output=True, text=True, timeout=60,
    )
    assert failed.returncode != 0
    assert "fixup value out of range" in failed.stderr
    relaxed = tmp_path / "relaxed.s"
    relaxed.write_text(relax(text), encoding="utf-8")
    assembled = subprocess.run(
        ["cc", "-c", str(relaxed), "-o", str(tmp_path / "relaxed.o")],
        capture_output=True, text=True, timeout=60,
    )
    assert assembled.returncode == 0, assembled.stderr
