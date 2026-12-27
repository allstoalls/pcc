"""Which x86-64 route an application's functions take."""
from __future__ import annotations

import os


def _switched_off(name: str) -> bool:
    return str(os.environ.get(name, "") or "").strip().lower() in ("0", "false", "no", "off")


def typed_mir_modes() -> tuple[bool, bool]:
    """Typed machine records with graph colouring, and compacted frames.

    Both are on by default, as they always are for the runtime archive.
    ``PCC_SELF_X86_TYPED_MIR=0`` gives every function back to the slot route
    and ``PCC_SELF_X86_TYPED_MIR_COMPACT=0`` keeps the frames of the slot
    route under the typed one, to compare the routes. DWARF call-frame
    information describes the slot route's prologue, so a module that asks
    for it takes that route.
    """
    if _switched_off("PCC_SELF_X86_TYPED_MIR") or os.environ.get("PCC_SELF_X86_64_UNWIND_TABLES") == "1":
        return False, False
    return True, not _switched_off("PCC_SELF_X86_TYPED_MIR_COMPACT")
