"""SHA-256 block compression: FEAT_SHA256 on Apple arm64, portable elsewhere."""
from __future__ import annotations

import ast
import hashlib
from pathlib import Path

import pytest

from pcc.backend.arm64_encode import assemble_text
from pcc.backend.arm64_instruction import (
    EncodeError, SHA256_VECTOR_OPERATIONS, encode_sha256_vector, sha256_vector_operands,
)
from pcc.backend.owned_object_emit import emit_owned_object
from pcc.backend.self_backend_dispatch import emit_self_asm
from pcc.frontends.python.pipeline import compile_python

RUNTIME = Path(__file__).resolve().parents[2] / "pcc/runtime/py/freestanding_digest.py"
SOURCE = '''from pcc import i64
from pcc.extern import c_abi_export, c_ptr
from pcc.unsafe import sha256_compress_block
__pcc_freestanding__ = True
@c_abi_export("compress")
def compress(state: c_ptr, block: c_ptr, constants: c_ptr) -> i64:
    return sha256_compress_block(state, block, constants)
'''


@pytest.mark.parametrize("operation,operands,text,word", [
    # Words from Apple's assembler for the same text.
    ("sha256h", (0, 1, 6), "sha256h q0, q1, v6.4s", 0x5E064020),
    ("sha256h2", (1, 7, 6), "sha256h2 q1, q7, v6.4s", 0x5E0650E1),
    ("sha256su0", (2, 3), "sha256su0 v2.4s, v3.4s", 0x5E282862),
    ("sha256su1", (2, 4, 5), "sha256su1 v2.4s, v4.4s, v5.4s", 0x5E056082),
    ("add.4s", (6, 6, 2), "add v6.4s, v6.4s, v2.4s", 0x4EA284C6),
    ("mov.16b", (7, 0), "mov v7.16b, v0.16b", 0x4EA01C07),
    ("rev32.16b", (31, 30), "rev32 v31.16b, v30.16b", 0x6E200BDF),
])
def test_encodings(operation, operands, text, word):
    from pcc.backend import self_backend_aarch64_darwin_mem as mem

    assert encode_sha256_vector(operation, *operands) == word
    assert assemble_text("  " + text + "\n").code == word.to_bytes(4, "little")
    assert mem.emitted_sha256_vector_line(operation, *operands) == "  " + text
    mem.begin_direct_instruction_capture(capture_semantics=True)
    try:
        assert mem.emitted_sha256_vector_line(operation, *operands) == mem.DIRECT_INSTRUCTION_PLACEHOLDER
        assert mem.borrow_direct_instruction_records().get4_unchecked(0).first == word
        assert mem.borrow_direct_instruction_semantics().require_header(0).first > 0
    finally:
        mem.end_direct_instruction_capture()


def test_encoder_rejects_other_shapes():
    for operation, (_, takes_right) in SHA256_VECTOR_OPERATIONS.items():
        with pytest.raises(EncodeError):
            encode_sha256_vector(operation, 0, 1, -1 if takes_right else 2)
        with pytest.raises(EncodeError):
            encode_sha256_vector(operation, 32, 1, 2 if takes_right else -1)
        assert len(sha256_vector_operands(operation, 0, 1, 2 if takes_right else -1)) == 2 + takes_right
    for text in ("add v0.2d, v1.2d, v2.2d", "mov v0.8b, v1.8b", "sha256h v0.4s, q1, v2.4s"):
        with pytest.raises(EncodeError):
            assemble_text("  " + text + "\n")


@pytest.mark.parametrize("target,hardware", [
    ("arm64-apple-darwin", True), ("aarch64-unknown-linux-gnu", False),
    ("x86_64-unknown-linux-gnu", False), ("x86_64-pc-windows-msvc", False),
])
def test_only_apple_arm64_emits_the_instructions(tmp_path, target, hardware):
    source, output = tmp_path / "compress.py", tmp_path / "compress.ll"
    source.write_text(SOURCE)
    compile_python(str(source), str(output), emit_llvm_only=True,
                   python_library=True, backend="self", target_triple=target)
    text = output.read_text()
    assert ("@llvm.pcc.sha256.block(" in text) == hardware
    assembly = emit_self_asm(text, target)
    assert "llvm.pcc.sha256" not in assembly
    counts = [assembly.count("  " + name + " ") for name in ("sha256h", "sha256h2", "sha256su0", "sha256su1")]
    assert counts == ([16, 16, 12, 12] if hardware else [0, 0, 0, 0])
    assert emit_owned_object(text, target)


class _Memory:
    """The runtime's raw operations over one flat byte array."""

    def __init__(self):
        self.data = bytearray(64)
        self.globals = {}

    def alloc(self, size):
        start = len(self.data)
        self.data.extend(b"\xa5" * size)
        return start

    def load(self, address, offset, size):
        return int.from_bytes(self.data[address + offset:address + offset + size], "little", signed=True)

    def store(self, address, offset, value, size):
        start = address + offset
        self.data[start:start + size] = (value & ((1 << size * 8) - 1)).to_bytes(size, "little")

    def table(self, name, *values):
        self.globals[name] = self.alloc(len(values) * 4)
        for index, value in enumerate(values):
            self.store(self.globals[name], index * 4, value, 4)

    def copy(self, target, source, size):
        self.data[target:target + size] = self.data[source:source + size]

    def fill(self, target, value, size):
        self.data[target:target + size] = bytes([value]) * size


def test_portable_compression_matches_hashlib_on_every_padding_shape():
    memory = _Memory()
    wanted = {"_rotr32", "sha256_transform", "digest_size", "init", "compress", "update", "final"}
    body = [node for node in ast.parse(RUNTIME.read_text()).body
            if (isinstance(node, ast.FunctionDef) and node.name in wanted)
            or (isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
                and node.value.func.id == "define_global_i32_array")]
    assert len(body) == 9
    namespace = {
        "i64": int, "c_ptr": int, "CONTEXT": 216,
        "c_abi_export": lambda *names: lambda function: function,
        "c_abi_typed_export": lambda *names: lambda function: function,
        "define_global_i32_array": memory.table, "global_addr": memory.globals.__getitem__,
        "stack_alloc": memory.alloc, "ptr_add": lambda base, offset: base + offset,
        "memcpy": memory.copy, "memset": memory.fill,
        "sha256_compress_block": lambda state, block, constants: 0,
        "logical_shift_left_i64": lambda value, bits: value << bits,
        "logical_shift_right_i64": lambda value, bits: (value & (1 << 64) - 1) >> bits,
    }
    for size in (1, 4, 8):
        namespace[f"load_i{size * 8}"] = lambda base, offset, size=size: memory.load(base, offset, size)
        namespace[f"store_i{size * 8}"] = lambda base, offset, value, size=size: memory.store(base, offset, value, size)
    exec(compile(ast.Module(body, []), str(RUNTIME), "exec"), namespace)
    for length in (0, 1, 55, 56, 63, 64, 65, 119, 120, 128, 200):
        payload = bytes((index * 131 + 7) & 255 for index in range(length))
        source, context, digest = memory.alloc(length), memory.alloc(216), memory.alloc(32)
        memory.data[source:source + length] = payload
        namespace["init"](context, 4)
        namespace["update"](context, source, length // 3)
        namespace["update"](context, source + length // 3, length - length // 3)
        namespace["final"](context, digest)
        assert bytes(memory.data[digest:digest + 32]) == hashlib.sha256(payload).digest(), length
