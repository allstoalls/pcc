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

import functools
import re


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


# WebAssembly shows no frames, but the engine unwinds them: a landing is the
# catch clause of its call (pcc.backend.wasm64_select). An exception that no
# frame may catch reaches the language's __pcc_unwind_ended, which takes the
# place of the walker's return. Functions of other languages have no marks
# there, so an exception passes through them.
# The entry itself is IR (pcc.backend.wasm64_program), so only its type is here.
_WASM64_WALKER = "void __pcc_unwind(void *exception, void *frame_pointer);\n"


def _architecture(target_triple):
    return str(target_triple).lower().split("-")[0]


def available(target_triple):
    """Whether this target has the owned marks and an unwinder for them."""
    return _architecture(target_triple) in ("arm64", "aarch64", "x86_64", "amd64", "wasm64")


def words(text, target_triple):
    """C text whose `long` is a word of 64 bits, for a target: on Windows, that is `long long`."""
    if "windows" not in str(target_triple).lower():
        return text
    return re.sub(r"\blong\b(?!\s+long\b)(?<!long long)", "long long", text).replace("UL)", "ULL)")


def source(target_triple):
    """The neutral weak entry, or its declaration, for the owned frontend."""
    if not available(target_triple):
        raise ValueError("no shared exception unwinder for " + str(target_triple))
    architecture = _architecture(target_triple)
    if architecture == "wasm64":
        return _WASM64_WALKER
    mark = _X86_64_MARK if architecture in ("x86_64", "amd64") else _AARCH64_MARK
    return words(mark + _FRAME_WALKER, target_triple)


@functools.lru_cache(maxsize=None)
def support_object(target_triple):
    """Owned object of the neutral walker, from the same source as C++."""
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.c.evaluator.c_evaluator import compile_support_unit

    unit = compile_support_unit("__pcc_unwind.c", source(target_triple), target_triple)
    return emit_owned_object(unit[1], target_triple)


def add_support_object(program_object, target_triple):
    """Merge the one weak walker into a complete owned relocatable object."""
    from pcc.backend.self_backend_target_match import (
        is_aarch64_darwin_triple, is_wasm64_triple, is_x86_64_windows_triple,
    )

    if is_wasm64_triple(target_triple):
        return program_object  # The linker of a wasm64 program supplies the entry.
    walker = support_object(target_triple)
    if is_aarch64_darwin_triple(target_triple):
        from pcc.backend.macho_link import link_relocatable

        return link_relocatable([program_object, walker])
    if is_x86_64_windows_triple(target_triple):
        from pcc.backend.coff_x86_64 import emit_object, parse_object
        from pcc.backend.relocatable_merge import merge_coff_objects

        return emit_object(merge_coff_objects([parse_object(program_object), parse_object(walker)]))
    from pcc.backend.elf_x86_64 import emit_relocatable, parse_relocatable
    from pcc.backend.relocatable_merge import merge_elf_objects

    return emit_relocatable(merge_elf_objects([parse_relocatable(program_object), parse_relocatable(walker)]))
