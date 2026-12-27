"""pcc.unsafe.syscall6 (LIBC-P1-PRIMITIVES, syscall half).

The intrinsic is the musl ``arch/x86_64/syscall_arch.h`` ``__syscall6``
ABI as one fixed inline-asm shape: ``rax``=nr, args in
``rdi/rsi/rdx/r10/r8/r9``, ``rcx/r11/memory`` clobbered, raw return in
``rax``; Linux AArch64 lowers it to ``svc #0``. Darwin raw syscalls are
unsupported by policy (macOS code keeps named libSystem externs).

Covers on the host:
- the exact inline-asm IR shape the llvm_capi builder emits;
- the x86_64-linux self-backend lowering (register loads + ``syscall``);
- the aarch64 self backend failing closed on the parsed kind;
- the parser failing closed on any other inline-asm shape;
- the frontend platform policy for ``pcc.unsafe.syscall6`` calls.

Real-machine execution is proven by the docker differential in
``tests/integration/test_self_backend_x86_64_linux.py``.
"""
from __future__ import annotations

import re
import sys
import textwrap

import pytest


X86_64_LINUX_TRIPLE = "x86_64-unknown-linux-gnu"
MSG = b"pcc syscall6 ok\n"


def _build_syscall6_module(triple: str = X86_64_LINUX_TRIPLE) -> str:
    from pcc.ir import ir

    mod = ir.Module(name="syscall6_smoke")
    mod.triple = triple
    i8 = ir.IntType(8)
    i32 = ir.IntType(32)
    i64 = ir.IntType(64)
    arr_ty = ir.ArrayType(i8, len(MSG))
    gv = ir.GlobalVariable(mod, arr_ty, name="pcc_syscall6_msg")
    gv.initializer = ir.Constant(arr_ty, bytearray(MSG))
    gv.global_constant = True
    fn = ir.Function(mod, ir.FunctionType(i32, []), name="main")
    builder = ir.IRBuilder(fn.append_basic_block("entry"))
    ptr = builder.ptrtoint(gv, i64, name="msgaddr")
    zero = ir.Constant(i64, 0)
    ret = builder.syscall6(
        ir.Constant(i64, 1),  # SYS_write
        ir.Constant(i64, 1),  # stdout
        ptr,
        ir.Constant(i64, len(MSG)),
        zero,
        zero,
        zero,
        name="written",
    )
    builder.ret(builder.trunc(ret, i32, name="code"))
    return str(mod)


def test_syscall6_builder_emits_the_pinned_inline_asm_shape():
    ir_text = _build_syscall6_module()
    assert (
        'call i64 asm sideeffect "syscall", '
        '"={rax},{rax},{rdi},{rsi},{rdx},{r10},{r8},{r9},'
        '~{rcx},~{r11},~{memory}"'
    ) in ir_text
    assert "(i64 1, i64 1, i64 %msgaddr" in ir_text


def test_syscall6_lowers_to_x86_64_linux_syscall_sequence(monkeypatch):
    # The typed route's order of the same loads: test_x86_typed_mir.py.
    monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR", "0")
    from pcc.backend.self_backend_dispatch import emit_self_asm

    asm = emit_self_asm(_build_syscall6_module())
    assert "  syscall" in asm
    body = asm[: asm.index("  syscall")]
    # musl ABI register loads, each present before the syscall itself.
    for needle in (
        "mov rax, 1",
        "mov rdi, 1",
        "mov rdx, 16",
        "mov r10, 0",
        "mov r8, 0",
        "mov r9, 0",
    ):
        assert needle in body, f"missing {needle!r} before syscall:\n{asm}"
    # rsi carries the message address: loaded directly, from the register
    # its lea produced, or from the stack slot that holds it.
    rsi = re.search(r"^  (?:mov|lea) rsi, (.+)$", body, re.M)
    assert rsi is not None, f"missing rsi load before syscall:\n{asm}"
    source = rsi.group(1)
    assert (
        "pcc_syscall6_msg[rip]" in source
        or source.startswith("QWORD PTR [")
        or re.search(r"^  lea " + re.escape(source) + r", pcc_syscall6_msg\[rip\]$", body, re.M)
    ), f"rsi does not carry the message address:\n{asm}"
    # The raw return value is consumed from rax before anything else
    # writes it: a spill to the destination slot or the i32 truncation.
    after = [
        line.strip() for line in asm[asm.index("  syscall") :].splitlines()[1:]
        if line.strip() and not line.strip().endswith(":")
    ]
    assert re.search(r", (rax|eax)$", after[0]), f"syscall result not read from rax:\n{asm}"


def test_syscall6_fails_closed_on_the_aarch64_self_backend():
    from pcc.backend import BackendUnavailable
    from pcc.backend.self_backend_dispatch import emit_self_asm

    with pytest.raises(BackendUnavailable, match="syscall6"):
        emit_self_asm(_build_syscall6_module(triple="arm64-apple-darwin"))


def test_other_inline_asm_shapes_fail_closed_in_the_parser():
    from pcc.backend import BackendUnavailable
    from pcc.backend.self_backend_dispatch import emit_self_asm

    ir_text = _build_syscall6_module().replace(
        '"syscall", "={rax},{rax},{rdi},{rsi},{rdx},{r10},{r8},{r9},'
        '~{rcx},~{r11},~{memory}"',
        '"rdtsc", "={rax}"',
    ).replace("(i64 1, i64 1, i64 %msgaddr.1, i64 16, i64 0, i64 0, i64 0)", "()")
    with pytest.raises(BackendUnavailable, match="inline asm shape"):
        emit_self_asm(ir_text)


@pytest.mark.parametrize(
    "triple, instruction",
    [
        ("x86_64-unknown-linux-gnu", "syscall"),
        ("aarch64-unknown-linux-gnu", "svc #0"),
        ("arm64-apple-darwin", None),
    ],
)
def test_syscall6_frontend_policy_matches_the_target(tmp_path, triple, instruction):
    """Linux x86_64 and AArch64 lower the intrinsic; Darwin rejects it."""
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "syscall6_policy.py"
    out = tmp_path / "syscall6_policy.ll"
    src.write_text(
        textwrap.dedent(
            """
            from pcc.unsafe import malloc, syscall6

            def main() -> None:
                p = malloc(8)
                print(syscall6(1, 1, p, 0, 0, 0, 0))

            if __name__ == "__main__":
                main()
            """
        ).lstrip(),
        encoding="utf-8",
    )
    if instruction is not None:
        compile_python(
            str(src), str(out), emit_llvm_only=True, target_triple=triple,
        )
        assert f'asm sideeffect "{instruction}"' in out.read_text(encoding="utf-8")
    else:
        with pytest.raises(
            NotImplementedError,
            match="requires Linux x86_64 or AArch64; Darwin raw syscalls are unsupported",
        ):
            compile_python(
                str(src), str(out), emit_llvm_only=True, target_triple=triple,
            )
