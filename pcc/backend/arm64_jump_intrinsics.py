"""AAPCS64 non-local jumps. Save the caller's SP and LR without a frame.

Both PCC buffer layouts have room for the 176-byte register area. x18 is
platform reserved. Only the low 64 bits of v8-v15 are callee-saved. The
Linux signal mask starts after this area. Darwin _setjmp never saves it.
"""

SAVE = """  stp x19, x20, [x0]
  stp x21, x22, [x0, #16]
  stp x23, x24, [x0, #32]
  stp x25, x26, [x0, #48]
  stp x27, x28, [x0, #64]
  stp x29, x30, [x0, #80]
  mov x2, sp
  str x2, [x0, #104]
  str d8, [x0, #112]
  str d9, [x0, #120]
  str d10, [x0, #128]
  str d11, [x0, #136]
  str d12, [x0, #144]
  str d13, [x0, #152]
  str d14, [x0, #160]
  str d15, [x0, #168]
"""

RESTORE = """  ldp x19, x20, [x9]
  ldp x21, x22, [x9, #16]
  ldp x23, x24, [x9, #32]
  ldp x25, x26, [x9, #48]
  ldp x27, x28, [x9, #64]
  ldp x29, x30, [x9, #80]
  ldr d8, [x9, #112]
  ldr d9, [x9, #120]
  ldr d10, [x9, #128]
  ldr d11, [x9, #136]
  ldr d12, [x9, #144]
  ldr d13, [x9, #152]
  ldr d14, [x9, #160]
  ldr d15, [x9, #168]
  ldr x2, [x9, #104]
  mov sp, x2
  mov w0, w10
  ret
"""


def darwin_jump_object(pending):
    """Supply only missing leaf definitions, after user objects and archives."""
    from .arm64_asm_driver import assemble_file
    from .native_object import NativeObject

    source = ".section __TEXT,__text,regular,pure_instructions\n"
    if "__setjmp" in pending:
        source += ".globl __setjmp\n__setjmp:\n" + SAVE + "  mov w0, #0\n  ret\n"
    if "__longjmp" in pending:
        source += """.globl __longjmp
__longjmp:
  mov x9, x0
  mov w10, w1
  cbnz w10, L_pcc_longjmp_restore
  mov w10, #1
L_pcc_longjmp_restore:
""" + RESTORE
    sections, undefined = assemble_file(source)
    return NativeObject.from_sections(sections, undefined=undefined)
