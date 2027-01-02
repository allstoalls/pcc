from __future__ import annotations

"""x86_64 Linux global/data emission helpers for the self backend."""

import re

from . import BackendUnavailable
from .self_backend_ir import GlobalDef, TypeDesc, _align_to
from .self_backend_literals import (
    emit_byte_data,
    fp_bitcast_initializer_bits,
    struct_literal,
    wide_int_quad_lines,
)
from .self_backend_module_symbols import PreparedModuleSymbols
from .wide_float import encode_float_bits, float_bytes
from .self_backend_parse import (
    RAW_SYMBOL_PREFIX,
    decode_global_name,
    decode_value_token,
    decode_llvm_c_string,
    is_hex_literal,
    parse_constant_gep,
    split_top_level,
    strip_typed_initializer,
)
from .x86_64_symbol_names import assembly_symbol_name

_X86_TLS_DIAGNOSTIC_PREFIX = "self-x86_64-linux ELF TLS lowering"
_SUPPORTED_TLS_MODELS = frozenset({"default", "initialexec"})
_SUPPORTED_TLS_PREFIX_WORDS = frozenset(
    {"external", "dso_local", "internal", "private", "local_unnamed_addr", "unnamed_addr", "weak_odr", "weak"}
)
_ARRAY_TYPE_RE = re.compile(r'(?:\[\d+ x )+(?:%"[^"]*"|[^"\]]+)\]+\s+')
_NAMED_TYPE_RE = re.compile(r'%(?:"[^"]*"|\S+)\s+')
_THREAD_LOCAL_PREFIX_RE = re.compile(r"\bthread_local(?:\([^()]*\))?")


def asm_symbol(name: str, module_symbols: PreparedModuleSymbols) -> str:
    if name.startswith(RAW_SYMBOL_PREFIX):
        raw = name[len(RAW_SYMBOL_PREFIX):]
        if not raw or name in module_symbols.internal_symbols:
            raise BackendUnavailable("raw assembler symbol " + repr(raw) + " is only an external reference")
        return assembly_symbol_name(raw)
    if name in module_symbols.internal_symbols:
        return f"{module_symbols.internal_prefix}{name}"
    return assembly_symbol_name(name)


def _initializer_symbol(name: str, module_symbols: PreparedModuleSymbols) -> str:
    if name in module_symbols.thread_local_symbols:
        raise BackendUnavailable("self-x86_64-linux cannot store a TLS address in a global initializer")
    return asm_symbol(name, module_symbols)


def emit_scalar_initializer(
    ty: TypeDesc,
    init: str,
    global_name: str,
    module_symbols: PreparedModuleSymbols,
) -> list[str]:
    if init in {"null", "poison", "undef", "false"}:
        init = "0"
    elif init == "true":
        init = "1"
    if ty.is_ptr:
        if init.startswith("bitcast"):
            decoded = decode_value_token(init, type_context=module_symbols.type_context)
            if decoded == init or decoded.startswith("cexpr:"):
                raise BackendUnavailable(
                    f"x86_64 self backend does not support pointer bitcast global initializer for {global_name!r}: {init!r}"
                )
            return emit_scalar_initializer(ty, decoded, global_name, module_symbols)
        if init.startswith("gep0:"):
            return [f"  .quad {_initializer_symbol(init.split(':', 1)[1], module_symbols)}"]
        if init.startswith("gepconst:"):
            base, offset_text = init.split(":", 2)[1:]
            offset = int(offset_text)
            suffix = "" if offset == 0 else f"+{offset}"
            return [f"  .quad {_initializer_symbol(base, module_symbols)}{suffix}"]
        if init.startswith("getelementptr"):
            base, offset = parse_constant_gep(init, type_context=module_symbols.type_context)
            suffix = "" if offset == 0 else f"+{offset}"
            return [f"  .quad {_initializer_symbol(base, module_symbols)}{suffix}"]
        if init.startswith("@"):
            return [f"  .quad {_initializer_symbol(decode_global_name(init), module_symbols)}"]
        if init.startswith("inttoptrconst:"):
            return [f"  .quad {int(init.split(':', 1)[1])}"]
        if init.startswith("inttoptr"):
            decoded = decode_value_token(init, type_context=module_symbols.type_context)
            if decoded.startswith("inttoptrconst:"):
                return [f"  .quad {int(decoded.split(':', 1)[1])}"]
            raise BackendUnavailable(
                f"x86_64 self backend does not support non-constant inttoptr global initializer for {global_name!r}: {init!r}"
            )
        return [f"  .quad {int(init)}"]
    if ty.is_int:
        if init.startswith("ptrtoint"):
            # An address in an integer field: the C frontend writes it for a
            # static union whose initialized member is a pointer.  Only a
            # field as wide as a pointer can hold the relocation.
            decoded = decode_value_token(init, type_context=module_symbols.type_context)
            if ty.width != 64 or not decoded.startswith("ptrtointconst:"):
                raise BackendUnavailable(
                    "x86_64 self backend does not support this ptrtoint global "
                    f"initializer for {global_name!r}: {init!r}"
                )
            return emit_scalar_initializer(
                TypeDesc("ptr"), decoded.split(":", 1)[1], global_name, module_symbols
            )
        if ty.width <= 8:
            return [f"  .byte {int(init)}"]
        if ty.width <= 16:
            return [f"  .short {int(init)}"]
        if ty.width <= 32:
            return [f"  .long {int(init)}"]
        if ty.width > 64:
            return wide_int_quad_lines(init, ty.slot_size)
        return [f"  .quad {int(init)}"]
    if ty.is_fp:
        if ty.width == 80:
            return emit_byte_data(float_bytes(init, 80))
        if is_hex_literal(init):
            bits = int(init, 16)
            if ty.width <= 32:
                fp32_bits = encode_float_bits(init, 32)
                return [f"  .long {fp32_bits}"]
            if ty.width <= 64:
                return [f"  .quad {bits}"]
        bitcast = fp_bitcast_initializer_bits(init)
        if bitcast is not None:
            width, bits = bitcast
            if width == 32 and ty.width <= 32:
                return [f"  .long {bits}"]
            if width == 64 and ty.width == 64:
                return [f"  .quad {bits}"]
        if ty.width <= 32:
            return [f"  .float {init}"]
        return [f"  .double {init}"]
    raise BackendUnavailable(
        f"self backend does not support scalar global initializer for {global_name!r}: {ty.describe()}"
    )


def emit_zero_fill(size: int) -> list[str]:
    if size <= 0:
        return []
    return [f"  .zero {size}"]


def emit_typed_initializer(
    ty: TypeDesc,
    init: str,
    global_name: str,
    module_symbols: PreparedModuleSymbols,
    byte_runs: list[tuple[int, bytes]] | None = None,
    line_offset: int = 0,
) -> list[str]:
    init = init.strip()
    if "align" in init:
        init = re.sub(r",\s*align\s+\d+$", "", init)
    if init == "zeroinitializer":
        return emit_zero_fill(ty.slot_size)
    if init in {"poison", "undef"} and (ty.is_array or ty.is_struct):
        return emit_zero_fill(ty.slot_size)
    if ty.is_array:
        assert ty.elem is not None
        if ty.elem.is_int and ty.elem.width == 8 and init.startswith('c"'):
            data = decode_llvm_c_string(init)
            if len(data) != ty.count:
                raise BackendUnavailable(
                    f"x86_64 self backend expected {ty.count} bytes in c-string initializer for {global_name!r}, got {len(data)}"
                )
            if byte_runs is not None and len(data) >= 64:
                # Offsets count only assembly entries. Adjacent literals
                # have the same insertion point and retain traversal order.
                byte_runs.append((line_offset, data))
                return []
            return emit_byte_data(data)
        # LLVM vector types (`<N x T>`) are parsed into array TypeDescs, but
        # their constant initializers use angle-bracket delimiters
        # (`<i32 1, i32 2, ...>`) rather than the square-bracket array form.
        # Normalize a top-level vector literal to the array literal form so the
        # element loop below emits each lane exactly like an array element.
        # This mirrors aggregate_literal_to_bytes() in self_backend_parse.py.
        if init.startswith("<") and init.endswith(">"):
            init = "[" + init[1:-1].strip() + "]"
        if not (init.startswith("[") and init.endswith("]")):
            raise BackendUnavailable(
                f"x86_64 self backend expected array initializer for {global_name!r}, got {init!r}"
            )
        body = init[1:-1].strip()
        items = [] if not body else split_top_level(body)
        if len(items) != ty.count:
            raise BackendUnavailable(
                f"x86_64 self backend expected {ty.count} array items for {global_name!r}, got {len(items)}"
            )
        lines: list[str] = []
        stride = _align_to(ty.elem.slot_size, ty.elem.align)
        if ty.elem.is_ptr and len(items) >= 1024:
            # Static descriptors often repeat the same typed pointer operand
            # thousands of times. Reuse only successful renderings within
            # this array's fixed type and symbol/layout context. Keep the
            # memo bounded even for arrays containing only unique operands.
            rendered_items: dict[str, list[str]] = {}
            for item in items:
                rendered = rendered_items.get(item)
                if rendered is None:
                    rendered = emit_typed_initializer(
                        ty.elem, strip_typed_initializer(item, type_context=module_symbols.type_context),
                        global_name, module_symbols,
                    )
                    if len(rendered_items) < 4096:
                        rendered_items[item] = rendered
                lines.extend(rendered)
                lines.extend(emit_zero_fill(stride - ty.elem.slot_size))
            return lines
        for item in items:
            lines.extend(emit_typed_initializer(
                ty.elem, strip_typed_initializer(item, type_context=module_symbols.type_context),
                global_name, module_symbols, byte_runs, line_offset + len(lines),
            ))
            lines.extend(emit_zero_fill(stride - ty.elem.slot_size))
        return lines
    if ty.is_struct:
        init = struct_literal(init)
        if not (init.startswith("{") and init.endswith("}")):
            raise BackendUnavailable(
                f"x86_64 self backend expected struct initializer for {global_name!r}, got {init!r}"
            )
        body = init[1:-1].strip()
        items = [] if not body else split_top_level(body)
        if len(items) != len(ty.fields):
            raise BackendUnavailable(
                f"x86_64 self backend expected {len(ty.fields)} struct fields for {global_name!r}, got {len(items)}"
            )
        lines: list[str] = []
        offset = 0
        for index, (field_ty, item) in enumerate(zip(ty.fields, items)):
            field_offset = ty.field_offset(index)
            lines.extend(emit_zero_fill(field_offset - offset))
            lines.extend(emit_typed_initializer(
                field_ty, strip_typed_initializer(item, type_context=module_symbols.type_context),
                global_name, module_symbols, byte_runs, line_offset + len(lines),
            ))
            offset = field_offset + field_ty.slot_size
        lines.extend(emit_zero_fill(ty.slot_size - offset))
        return lines
    return emit_scalar_initializer(ty, init, global_name, module_symbols)


def emit_global_initializer(global_: GlobalDef, module_symbols: PreparedModuleSymbols) -> str:
    return "\n".join(
        emit_typed_initializer(global_.type, global_.initializer, global_.name, module_symbols)
    )


def _tls_initializer_is_zero(global_: GlobalDef) -> bool:
    init = global_.initializer.strip()
    ty = global_.type
    if ty.is_struct or ty.is_array:
        # A zero aggregate has no relocations. The x86-64 TLS image can
        # reserve its ordinary ABI size without serializing any fields.
        if init == "zeroinitializer":
            return True
        # The C frontend spells {NULL} in a pointer array as an explicit
        # list of typed nulls. Reject addresses and noncanonical literals.
        if ty.is_array and ty.elem is not None and ty.elem.is_ptr:
            if init.startswith("[") and init.endswith("]"):
                items = split_top_level(init[1:-1])
                return len(items) == ty.count and all(
                    item.split() == ["ptr", "null"] for item in items
                )
        return False
    if global_.type.is_int:
        if init in {"false", "zeroinitializer"}:
            return True
        if init in {"true", "poison", "undef"}:
            return False
        try:
            return int(init) == 0
        except ValueError:
            return False
    if global_.type.is_ptr:
        if init in {"null", "zeroinitializer"}:
            return True
        if init.startswith("inttoptrconst:"):
            try:
                return int(init.split(":", 1)[1]) == 0
            except ValueError:
                return False
    return False


_ADDRESS_RE = re.compile(r"@|gep0:|gepconst:|(?:getelementptr|bitcast|inttoptr)\b")


def _constant_tls_data(ty: TypeDesc, initializer: str) -> bool:
    """The ordinary emitter can lay out these numbers, null pointers and addresses of ordinary objects.

    The static linker writes an address into the image that every thread copies.
    """
    initializer = initializer.strip()
    if ty.is_array and ty.elem is not None and ty.count:
        fields, opening, closing = [ty.elem] * ty.count, "[", "]"
    elif ty.is_struct and ty.fields:
        fields, opening, closing = ty.fields, "{", "}"
    elif ty.is_int:
        return ty.width in (1, 8, 16, 32, 64) and (
            ty.width == 1 and initializer in ("true", "false")
            or re.fullmatch(r"-?[0-9]+", initializer) is not None)
    elif ty.is_fp:
        return ty.width in (32, 64) and (
            is_hex_literal(initializer) or fp_bitcast_initializer_bits(initializer) is not None
            or re.fullmatch(r"-?[0-9]+(\.[0-9]*)?([eE][-+]?[0-9]+)?", initializer) is not None)
    else:
        return ty.is_ptr and (initializer == "null" or _ADDRESS_RE.match(initializer) is not None)
    if initializer == "zeroinitializer":
        return True
    if not initializer.startswith(opening) or not initializer.endswith(closing):
        return False
    items = split_top_level(initializer[1:-1])
    if len(items) != len(fields):
        return False
    for field, item in zip(fields, items):
        spelled = item.split()[0] if item.strip() else ""
        scalar = ("i" + str(field.width) if field.is_int else "ptr" if field.is_ptr
                  else {32: "float", 64: "double"}.get(field.width) if field.is_fp else None)
        # The definition of a named type is not known here; `field` has it.
        named = (_ARRAY_TYPE_RE if field.is_array else _NAMED_TYPE_RE).match(item.strip())
        value = item.strip()[named.end():] if named is not None else strip_typed_initializer(item)
        if scalar is not None and spelled != scalar or not _constant_tls_data(field, value):
            return False
    return True


def validate_x86_tls_global(global_: GlobalDef) -> None:
    if not global_.tls_model:
        return
    if global_.tls_model not in _SUPPORTED_TLS_MODELS:
        supported = ", ".join(sorted(_SUPPORTED_TLS_MODELS))
        raise BackendUnavailable(
            f"{_X86_TLS_DIAGNOSTIC_PREFIX} does not support model "
            f"{global_.tls_model!r} for {global_.name!r}; supported models: {supported}"
        )
    remaining_prefix = _THREAD_LOCAL_PREFIX_RE.sub(" ", global_.ir_prefix)
    unsupported_prefix = sorted(
        word
        for word in remaining_prefix.split()
        if word not in _SUPPORTED_TLS_PREFIX_WORDS
    )
    if unsupported_prefix:
        raise BackendUnavailable(
            f"{_X86_TLS_DIAGNOSTIC_PREFIX} does not support global prefix "
            f"{unsupported_prefix!r} for {global_.name!r}"
        )
    unsupported_attributes = [
        attribute
        for attribute in global_.trailing_attributes
        if not re.fullmatch(r"align\s+\d+", attribute)
    ]
    if unsupported_attributes:
        raise BackendUnavailable(
            f"{_X86_TLS_DIAGNOSTIC_PREFIX} does not support attributes "
            f"{unsupported_attributes!r} for {global_.name!r}"
        )
    align_attributes = [
        attribute
        for attribute in global_.trailing_attributes
        if re.fullmatch(r"align\s+\d+", attribute)
    ]
    if len(align_attributes) > 1:
        raise BackendUnavailable(
            f"{_X86_TLS_DIAGNOSTIC_PREFIX} found duplicate align attributes "
            f"for {global_.name!r}"
        )
    alignment = global_.alignment or global_.type.align
    if alignment <= 0 or alignment > 8 or alignment & (alignment - 1):
        raise BackendUnavailable(
            f"{_X86_TLS_DIAGNOSTIC_PREFIX} requires power-of-two alignment at "
            f"most 8 for {global_.name!r}, got {alignment}"
        )
    if global_.is_constant:
        raise BackendUnavailable(
            f"{_X86_TLS_DIAGNOSTIC_PREFIX} does not support thread-local "
            f"constants for {global_.name!r}"
        )
    if not global_.initializer:
        return
    if global_.type.is_int:
        if global_.type.width <= 0 or global_.type.width > 64:
            raise BackendUnavailable(
                f"{_X86_TLS_DIAGNOSTIC_PREFIX} supports integer widths up to "
                f"64 bits for {global_.name!r}, got {global_.type.describe()}"
            )
        try:
            if global_.initializer not in {"true", "false", "zeroinitializer"}:
                int(global_.initializer)
        except ValueError as exc:
            raise BackendUnavailable(
                f"{_X86_TLS_DIAGNOSTIC_PREFIX} requires a concrete integer "
                f"initializer for {global_.name!r}, got {global_.initializer!r}"
            ) from exc
        return
    if (global_.type.is_ptr or global_.type.is_struct or global_.type.is_array) and _tls_initializer_is_zero(global_):
        return
    if _constant_tls_data(global_.type, global_.initializer):
        return
    raise BackendUnavailable(
        f"{_X86_TLS_DIAGNOSTIC_PREFIX} supports numbers, addresses and "
        f"records of these for {global_.name!r}, got {global_.type.describe()} "
        f"initialized by {global_.initializer!r}"
    )


def validate_x86_tls_globals(globals_: list[GlobalDef]) -> None:
    for global_ in globals_:
        validate_x86_tls_global(global_)


def emit_globals(
    globals_: list[GlobalDef], module_symbols: PreparedModuleSymbols,
    byte_runs: list[tuple[int, bytes]] | None = None, *, pic: bool = False,
) -> list[str]:
    lines: list[str] = []
    from .definition_linkage import checked_external_odr_data
    for global_ in globals_:
        weak_odr = checked_external_odr_data(global_, module_symbols.target_triple)
        if pic and global_.tls_model:
            raise BackendUnavailable("Linux PIC object emission does not yet support dynamic TLS")
        pic_init = None

        if not global_.initializer:
            validate_x86_tls_global(global_)
            symbol = asm_symbol(global_.name, module_symbols)
            lines.extend([f".globl {symbol}", f".type {symbol}, @tls_object"])
            continue
        if global_.name in ("llvm.global_ctors", "llvm.global_dtors"):
            from .self_backend_aarch64_darwin_data import global_ctor_entries
            family = "fini" if global_.name == "llvm.global_dtors" else "init"
            for priority, ordinal, target in global_ctor_entries(global_):
                lines.extend([f".section .{family}_array.{priority:010d}", ".p2align 3",
                              "  .quad " + asm_symbol(target, module_symbols)])
            continue
        if not (
            global_.type.is_int
            or global_.type.is_ptr
            or global_.type.is_fp
            or global_.type.is_array
            or global_.type.is_struct
        ):
            raise BackendUnavailable(
                f"x86_64 self backend global type not translated yet for {global_.name!r}: {global_.type.describe()}"
            )
        validate_x86_tls_global(global_)
        tls_zero = bool(global_.tls_model) and _tls_initializer_is_zero(global_)
        if global_.tls_model:
            section = (
                '.section .tbss,"awT",@nobits'
                if tls_zero
                else '.section .tdata,"awT",@progbits'
            )
        else:
            # TLS and external_odr data reject their own attributes above.
            if any(attribute.startswith("section") for attribute in global_.trailing_attributes):
                raise BackendUnavailable(
                    f"x86_64 self backend does not place a section attribute yet for {global_.name!r}"
                )
            section = ".section .rodata" if global_.is_constant else ".data"
            if pic and global_.is_constant:
                pic_init = emit_global_initializer(global_, module_symbols)
                for row in pic_init.splitlines():
                    fields = row.split()
                    if len(fields) != 2 or fields[0] != ".quad":
                        continue
                    try:
                        int(fields[1], 0)
                    except ValueError:
                        # A load-time relocation may write only to initially
                        # writable data. The ELF loader can seal GNU_RELRO.
                        section = ".section .data.rel.ro"
                        break

        lines.append(section)
        alignment = (
            global_.alignment or global_.type.align
            if global_.tls_model
            # An explicit IR `align N` (C _Alignas, GNU aligned) may exceed the type's.
            else max(global_.alignment or 0, global_.type.align)
        )
        lines.append(f".p2align {max(alignment.bit_length() - 1, 0)}")
        symbol = asm_symbol(global_.name, module_symbols)
        if not global_.is_internal:
            lines.append(f".globl {symbol}")
        if weak_odr:
            lines.append(f".weak {symbol}")
        lines.append(f".type {symbol}, @object")
        lines.append(f".size {symbol}, {global_.type.slot_size}")
        lines.append(f"{symbol}:")
        if tls_zero:
            lines.extend(emit_zero_fill(global_.type.slot_size))
        elif pic_init is not None:
            lines.append(pic_init)
        elif byte_runs is not None and len(global_.initializer) >= 64:
            previous = len(byte_runs)
            initializer = emit_typed_initializer(
                global_.type, global_.initializer, global_.name, module_symbols,
                byte_runs, len(lines),
            )
            if len(byte_runs) == previous:
                lines.append("\n".join(initializer))
            else:
                lines.extend(initializer)
        else:
            lines.append(emit_global_initializer(global_, module_symbols))
        if global_.type.slot_size == 0:
            # An empty struct/union object still needs a distinct address.
            lines.append("  .zero 1")
        lines.append("")
    return lines
