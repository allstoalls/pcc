"""Linux x86-64 C floating environment: x87 status and SSE MXCSR."""
from . import BackendUnavailable


def emit(func, dest, ret_type, callee, args, *, windows):
    from .self_backend_x86_64_linux import _materialize_value, _store_reg_to_slot

    operation = callee.removeprefix("llvm.pcc.x86.fenv.")
    if operation == "round":
        if windows or args or not ret_type.is_int or ret_type.width != 64:
            raise BackendUnavailable("malformed Linux x87 rounding-mode read")
        if dest is None or dest not in func.value_slots:
            return []
        lines = ["  sub rsp, 16", "  fnstcw WORD PTR [rsp]", "  movzx eax, WORD PTR [rsp]",
                 "  add rsp, 16", "  shr eax, 10", "  and eax, 3"]
        lines.extend(_store_reg_to_slot("rax", func.value_slots[dest].offset, ret_type))
        return lines
    if operation == "hold":
        if windows or args or not ret_type.is_int or ret_type.width != 64:
            raise BackendUnavailable("malformed Linux x86-64 MXCSR hold")
        # 0x1f80 masks every exception, rounds to nearest and keeps subnormals.
        lines = ["  sub rsp, 16", "  stmxcsr DWORD PTR [rsp]", "  mov eax, DWORD PTR [rsp]",
                 "  mov DWORD PTR [rsp], 8064", "  ldmxcsr DWORD PTR [rsp]", "  add rsp, 16"]
        if dest is not None and dest in func.value_slots:
            lines.extend(_store_reg_to_slot("rax", func.value_slots[dest].offset, ret_type))
        return lines
    if (windows or operation not in ("test", "clear", "raise", "restore")
            or len(args) != 1 or not args[0][0].is_int or args[0][0].width != 64
            or not ret_type.is_int or ret_type.width != 64):
        raise BackendUnavailable("malformed Linux x86-64 fenv intrinsic")
    ty, value = args[0]
    lines = _materialize_value(func, value, ty, "r10")
    if operation == "restore":
        lines.extend(["  sub rsp, 16", "  mov DWORD PTR [rsp], r10d", "  ldmxcsr DWORD PTR [rsp]",
                      "  add rsp, 16", "  xor eax, eax"])
        if dest is not None and dest in func.value_slots:
            lines.extend(_store_reg_to_slot("rax", func.value_slots[dest].offset, ret_type))
        return lines
    # 0x3d excludes the x86 input-denormal flag, which is not a C exception.
    lines.extend(["  and r10d, 61", "  sub rsp, 32"])
    if operation == "test":
        lines.extend(["  fnstsw ax", "  movzx eax, ax",
                      "  stmxcsr DWORD PTR [rsp]", "  or eax, DWORD PTR [rsp]",
                      "  and eax, r10d"])
    else:
        # FNSTENV stores the old control word and temporarily masks x87
        # traps. FLDENV restores it, as well as TOP, tags and pointers.
        # The status word lives at byte 4 in the 28-byte environment.
        lines.extend(["  fnstenv [rsp]", "  movzx eax, WORD PTR [rsp + 4]"])
        if operation == "clear":
            lines.extend(["  xor r10d, -1", "  and eax, r10d",
                          "  stmxcsr DWORD PTR [rsp + 28]",
                          "  and DWORD PTR [rsp + 28], r10d",
                          "  ldmxcsr DWORD PTR [rsp + 28]"])
        else:
            lines.append("  or eax, r10d")
        lines.extend(["  mov WORD PTR [rsp + 4], ax", "  fldenv [rsp]"])
        if operation == "raise":
            # Deliver an unmasked pending exception just as an x87 operation
            # would. Raising is not just a change to the visible flag bits.
            lines.append("  fwait")
        lines.append("  xor eax, eax")
    lines.append("  add rsp, 32")
    if dest is not None and dest in func.value_slots:
        lines.extend(_store_reg_to_slot("rax", func.value_slots[dest].offset, ret_type))
    return lines
