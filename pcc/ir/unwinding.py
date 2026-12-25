"""Language-neutral return-address-mark frame walker.

The owned backend describes the marks in pcc.backend.self_backend_unwind.
The caller supplies a valid live frame record and an opaque exception, not a C++
exception header or a managed object. A landing transfers control without
returning; reaching an unmarked return address or the end of the frame
chain returns to the caller, whose language decides how to terminate or
report an unhandled exception.

This source emitter is consumed by the owned C-to-IR support-unit compiler.
It emits one weak shared entry into a unit that needs the walker; no host
unwinder, exception allocation, handler type matching or GC belongs here.
"""

# The entry point that the mark at a return address names, 1 if the exception
# passes through, or 0 if it must not.
_AARCH64_MARK = """
static unsigned long entry_point(unsigned long address) {
    const unsigned *code = (const unsigned *)(address & 0x7fffffffffffUL);  // Without a signature.
    if (code[0] == 0xd503201fU) return 1;
    if ((code[0] & 0xff00001fU) == 0xb500001fU)
        return (unsigned long)(code + ((int)(code[0] << 8) >> 13));
    if (code[0] == 0xb400005fU && (code[1] & 0xfc000000U) == 0x14000000U)
        return (unsigned long)(code + 1 + ((int)(code[1] << 6) >> 6));
    return 0;
}
"""
_X86_64_MARK = """
static unsigned long entry_point(unsigned long address) {
    const unsigned char *code = (const unsigned char *)address;
    if (code[0] != 0x85 || code[1] != 0xe4) return 0;
    if (code[2] == 0x90) return 1;
    if (code[2] == 0x74) return address + 4 + (signed char)code[3];
    if (code[2] != 0x0f || code[3] != 0x84) return 0;
    return address + 8 + (int)(code[4] | code[5] << 8 | code[6] << 16 | (unsigned)code[7] << 24);
}
"""

_FRAME_WALKER = """
__attribute__((weak)) void __pcc_unwind(void *exception, void *frame_pointer) {
    unsigned long *frame = (unsigned long *)frame_pointer;
    for (;;) {
        unsigned long entry = entry_point(frame[1]);
        frame = (unsigned long *)frame[0];
        if (!entry || !frame) break;
        if (entry != 1) __builtin_pcc_unwind(frame, entry, exception);
    }
}
"""


def available(target_triple):
    """Whether this target has the owned return-address marks and walker."""
    triple = str(target_triple).lower()
    return "windows" not in triple and triple.split("-")[0] in ("arm64", "aarch64", "x86_64", "amd64")


def source(target_triple):
    """The neutral weak entry, to be compiled by the owned frontend."""
    if not available(target_triple):
        raise ValueError("no shared exception unwinder for " + str(target_triple))
    architecture = str(target_triple).lower().split("-")[0]
    mark = _X86_64_MARK if architecture in ("x86_64", "amd64") else _AARCH64_MARK
    return mark + _FRAME_WALKER
