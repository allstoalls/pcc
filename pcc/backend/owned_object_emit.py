"""Owned IR-to-object boundary shared by runtime builds and the host tool.

Keep the reference emitter and its llvmlite parser out of the native
compiler's dependency closure. This module accepts already prepared IR and
uses only pcc's assembler, object writers and self backend.
"""

from __future__ import annotations

import re


def assemble_position_independent(ir_text: str, target: str):
    """Assemble one prepared unit whose code may load at any address."""
    from .owned_elf_link import assemble
    from .self_backend_target_match import is_x86_64_linux_triple

    if is_x86_64_linux_triple(target):
        from .self_backend_x86_64_linux import _emit_x86_64_module
        return assemble(_emit_x86_64_module(ir_text, pic=True), target)
    from .self_backend_dispatch import emit_self_asm
    return assemble(emit_self_asm(ir_text, target), target)


def assemble_pic_object(ir_text: str, target: str):
    """A relocatable -fPIC object must still allow public symbol interposition."""
    from .self_backend_target_match import is_aarch64_linux_triple

    if is_aarch64_linux_triple(target):
        from .arm64_elf_driver import assemble_pic_file
        from .self_backend_aarch64_linux import emit_aarch64_linux_pic_asm
        return assemble_pic_file(emit_aarch64_linux_pic_asm(ir_text))
    from .x86_64_pic import validate_pic_relocations

    obj = assemble_position_independent(ir_text, target)
    validate_pic_relocations(obj)
    return obj


def _contains_module_asm(ir_text: str) -> bool:
    for line in ir_text.splitlines():
        if line.lstrip().startswith('module asm "'):
            return True
    return False


def emit_owned_object(ir_text: str, triple: str, *, x86_runtime_module: str = "") -> bytes:
    from .self_backend_parse import parse_self_backend_module
    from .target_objects import emit_indexed_assembly, encode_assembly_object
    from .self_backend_dispatch import emit_self_asm, self_backend_target_identity
    from .self_backend_target_passes import resolve_self_target_pass_names, resolve_self_target_pass_transport
    from .self_backend_target_match import ios_deployment_version, is_aarch64_apple_triple, is_wasm64_triple

    if _contains_module_asm(ir_text):
        raise ValueError("module-level assembly is unsupported by the pcc object emitter")

    target_line = 'target triple = "' + triple + '"'
    declared = re.search(r'^\s*target\s+triple\s*=\s*"([^"\n]*)"', ir_text, re.MULTILINE)
    if declared and declared.group(1) not in ("", "unknown-unknown-unknown"):
        if (self_backend_target_identity(declared.group(1)) != self_backend_target_identity(triple)
                or ios_deployment_version(declared.group(1)) != ios_deployment_version(triple)):
            raise ValueError("target triple mismatch: module declares " + declared.group(1) + ", requested " + triple)
    if declared:
        ir_text = re.sub(r'^\s*target\s+triple\s*=\s*"[^"\n]*"', target_line, ir_text, count=1, flags=re.MULTILINE)
    else:
        ir_text = target_line + "\n" + ir_text
    if is_wasm64_triple(triple):
        from .wasm64_object import emit_wasm64_object

        return emit_wasm64_object(parse_self_backend_module(ir_text), ir_text)
    transport_kind = resolve_self_target_pass_transport()
    passes = resolve_self_target_pass_names(transport=transport_kind)
    if transport_kind == "text" and passes:
        # Explicit text passes retain their established dispatch and order.
        assembly = emit_self_asm(ir_text, triple, x86_runtime_module=x86_runtime_module)
        if is_aarch64_apple_triple(triple):
            from .arm64_asm_driver import assemble_file
            from .native_object import NativeObject

            sections, undefined = assemble_file(assembly)
            return NativeObject.from_sections(sections, undefined=undefined).to_macho(target_triple=triple)
        return encode_assembly_object(assembly, triple)
    module = parse_self_backend_module(ir_text)
    # Keep instruction records through assembly/object encoding. This avoids
    # rendering and reparsing an assembly file for every runtime member.
    if is_aarch64_apple_triple(triple):
        from .self_backend_aarch64_darwin import emit_aarch64_darwin_indexed_transport
        from .native_object import NativeObject

        transport = emit_aarch64_darwin_indexed_transport(module, optimize=True, structured_instructions=True)
        try:
            sections, undefined = transport.assemble_sections()
            return NativeObject.from_sections(sections, undefined=undefined).to_macho(target_triple=triple)
        finally:
            if transport.encoded_line_records is not None:
                transport.encoded_line_records.close()
    from .self_backend_target_match import is_x86_64_linux_triple

    if is_x86_64_linux_triple(triple):
        # Reuse the indexed frontend's packed metadata route. Runtime members
        # need the same precise roots, but no intermediate assembly rendering
        # and reparsing of every stack-map field. Final label offsets are still
        # resolved by the owned assembler before the plans are consumed.
        stack_map_plans = []
        assembly = emit_indexed_assembly(
            module, stack_map_plans_out=stack_map_plans, x86_runtime_module=x86_runtime_module,
        )
        return encode_assembly_object(
            assembly, triple, stack_map_plans=stack_map_plans,
            consume_stack_map_plans=True,
        )
    assembly = emit_indexed_assembly(module, x86_runtime_module=x86_runtime_module)
    return encode_assembly_object(assembly, triple)
