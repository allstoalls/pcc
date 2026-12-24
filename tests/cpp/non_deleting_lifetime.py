"""Explicit test-only tripwire for vtable D0 slots in non-deleting fixtures.

Stack-scope destruction and an explicit placement-new destructor invoke D1,
not the deleting D0 slot. Supply this symbol only in those named fixtures:
if their generated program actually deallocates, it must trap. This is not
a replacement for the owned allocation/deallocation runtime.
"""

from tests.cpp.platform_execution import DARWIN_TARGET, LINUX_ARM_TARGET, LINUX_TARGET

X86_D0_TRIPWIRE = (
    ".intel_syntax noprefix\n.text\n.globl _ZdlPvm\n"
    ".type _ZdlPvm,@function\n_ZdlPvm:\n  ud2\n"
    ".size _ZdlPvm, .-_ZdlPvm\n"
)
_ARM_D0_TRIPWIRE = (
    ".section __TEXT,__text,regular,pure_instructions\n"
    ".p2align 2\n.globl _ZdlPvm\n_ZdlPvm:\n  brk #0\n"
)


def d0_tripwire_objects(target):
    """Owned explicit support for the selected Linux lifetime witnesses."""
    if target == DARWIN_TARGET:
        # The original Darwin runtime/link path is unchanged.
        return ()
    from pcc.backend.elf_x86_64 import emit_relocatable
    from pcc.backend.owned_elf_link import assemble

    if target == LINUX_TARGET:
        assembly = X86_D0_TRIPWIRE
    elif target == LINUX_ARM_TARGET:
        assembly = _ARM_D0_TRIPWIRE
    else:
        raise ValueError("unsupported non-deleting lifetime test target: " + target)
    return (emit_relocatable(assemble(assembly, target)),)
