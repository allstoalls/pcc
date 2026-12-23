"""Inline one SHA-256 block compression with the FEAT_SHA256 instructions.

``llvm.pcc.sha256.block(state, block, constants)`` updates eight packed
32-bit state words in place and returns 1. Only targets whose every machine
has the instructions emit the call; see ``sha256_compress_block`` in
``unsafe_lowering``.
"""

from __future__ import annotations

from . import BackendUnavailable
from .self_backend_aarch64_darwin_materialize import materialize_pointer
from .self_backend_aarch64_darwin_mem import (
    emitted_memory_instruction_line,
    emitted_movewide_instruction_line,
    emitted_sha256_vector_line,
)

SHA256_BLOCK_INTRINSIC = "llvm.pcc.sha256.block"


def emit_sha256_block_call(func, args, module_symbols) -> list[str]:
    """Compress the block; the caller commits the result left in x9.

    x9-x11 and v0-v7 are emitter scratch registers: the allocator never keeps
    a live value in them across an instruction.
    """
    if len(args) != 3 or any(not value_type.is_ptr for value_type, _ in args):
        raise BackendUnavailable("SHA-256 block compression requires three pointers")
    lines = materialize_pointer(func, args[0][1], 9, module_symbols)
    lines.extend(materialize_pointer(func, args[1][1], 10, module_symbols))
    lines.extend(materialize_pointer(func, args[2][1], 11, module_symbols))
    # v0 = abcd, v1 = efgh, v2-v5 = the sixteen-word schedule window.
    lines.append(emitted_memory_instruction_line("ldr", "q0", "x9", 0))
    lines.append(emitted_memory_instruction_line("ldr", "q1", "x9", 16))
    for index in range(4):
        lines.append(emitted_memory_instruction_line("ldr", "q" + str(2 + index), "x10", index * 16))
    for index in range(4):
        lines.append(emitted_sha256_vector_line("rev32.16b", 2 + index, 2 + index))
    for group in range(16):
        window = 2 + group % 4
        lines.append(emitted_memory_instruction_line("ldr", "q6", "x11", group * 16))
        lines.append(emitted_sha256_vector_line("add.4s", 6, 6, window))
        lines.append(emitted_sha256_vector_line("mov.16b", 7, 0))
        lines.append(emitted_sha256_vector_line("sha256h", 0, 1, 6))
        lines.append(emitted_sha256_vector_line("sha256h2", 1, 7, 6))
        if group < 12:
            lines.append(emitted_sha256_vector_line("sha256su0", window, 2 + (group + 1) % 4))
            lines.append(emitted_sha256_vector_line(
                "sha256su1", window, 2 + (group + 2) % 4, 2 + (group + 3) % 4))
    for index in range(2):
        lines.append(emitted_memory_instruction_line("ldr", "q6", "x9", index * 16))
        lines.append(emitted_sha256_vector_line("add.4s", index, index, 6))
        lines.append(emitted_memory_instruction_line("str", "q" + str(index), "x9", index * 16))
    lines.append(emitted_movewide_instruction_line("movz", "x9", 1))
    return lines
