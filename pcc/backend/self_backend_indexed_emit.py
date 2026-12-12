from __future__ import annotations

"""Fresh-process publication of one packed indexed module as a native object."""

import os
import sys

from pcc.extern import c_int64, extern
from pcc.unsafe import darwin_current_rss_bytes
from pcc.frontends.python.worker_resource_plan import publish_worker_resource

from .native_object import encode_native_object_from_sections
from .self_backend_indexed_codec import decode_indexed_module_file
from .self_backend_target_match import (is_aarch64_darwin_triple, is_aarch64_linux_triple,
    is_x86_64_linux_triple, is_x86_64_windows_triple)


_pcc_os_heap_in_use_bytes: "extern" = extern(
    "pcc_os_heap_in_use_bytes", (), c_int64
)
_pcc_os_heap_capacity_bytes: "extern" = extern(
    "pcc_os_heap_capacity_bytes", (), c_int64
)


def _debug_phase(phase: str) -> None:
    publish_worker_resource("complete" if phase == "publish-complete" else phase)
    if str(os.environ.get("PCC_DEBUG_INDEXED_EMIT", "") or "").strip():
        rss_bytes = -1
        heap_in_use_bytes = -1
        heap_capacity_bytes = -1
        try:
            rss_bytes = darwin_current_rss_bytes()
            heap_in_use_bytes = _pcc_os_heap_in_use_bytes()
            heap_capacity_bytes = _pcc_os_heap_capacity_bytes()
        except NotImplementedError:
            # CPython is the source-level oracle; these counters are native
            # runtime diagnostics and deliberately have no host emulation.
            pass
        sys.stderr.write(
            "pcc indexed emit phase="
            + phase
            + " rss_bytes="
            + str(rss_bytes)
            + " heap_in_use_bytes="
            + str(heap_in_use_bytes)
            + " heap_capacity_bytes="
            + str(heap_capacity_bytes)
            + "\n"
        )


def emit_indexed_module_file(
    sidecar_path: str,
    output_path: str,
    artifact_kind: str,
    optimize: bool = False,
    *,
    phase_timing=None,
    handoff_request: str = "",
) -> None:
    """Decode one frozen pre-stackprep module and atomically publish its PCO."""

    if artifact_kind not in ("ASM", "PCO"):
        raise ValueError("indexed module artifact kind must be ASM or PCO")
    _debug_phase("decode-start")
    input_receipt_context = None
    input_receipt_passes = []
    input_receipt_capture = None
    if str(os.environ.get("PCC_DEBUG_SELF_IR_DUMP_DIR", "") or "").strip():
        from .indexed_input_receipts import sidecar_context

        input_receipt_context, input_receipt_passes = sidecar_context(sidecar_path)
    observe_decode = (phase_timing is not None
                      and getattr(phase_timing, "route", "") == "indexed-deferred-sidecar")
    decode_started = phase_timing.start() if observe_decode else 0
    module = decode_indexed_module_file(sidecar_path)
    if observe_decode:
        try:
            phase_timing.target = module.triple
            decode_ended = phase_timing.start()
            clock_ok = decode_started > 0 and decode_ended >= decode_started and not phase_timing.failed
            sys.stderr.write(
                "pcc indexed deferred decode artifact=" + phase_timing.module_name
                + " target=" + module.triple + " clock_ok=" + str(int(clock_ok))
                + " duration_ns=" + str(decode_ended - decode_started if clock_ok else 0)
                + "\n"
            )
        except Exception:
            pass
    if handoff_request:
        from pcc.frontends.python.pipeline_indexed_handoff import validate_handoff_module

        validate_handoff_module(handoff_request, module)
    _debug_phase("decode-complete")
    if input_receipt_context is not None:
        from .indexed_input_receipts import begin_capture

        # This decoded object is the emitter input, not the earlier frontend
        # object. The same sidecar identity is rechecked after decoding.
        checked_context, checked_passes = sidecar_context(sidecar_path)
        if checked_context == input_receipt_context and checked_passes == input_receipt_passes:
            input_receipt_capture = begin_capture(module, input_receipt_context, input_receipt_passes)
        else:
            from .indexed_input_receipts import invalidate_capture

            invalidate_capture()
    if is_aarch64_linux_triple(module.triple) or is_x86_64_linux_triple(module.triple) or is_x86_64_windows_triple(module.triple):
        assembly = ""
        payload = b""
        packed_stack_maps = artifact_kind == "PCO" and (
            is_x86_64_linux_triple(module.triple)
            or is_x86_64_windows_triple(module.triple)
        )
        phase_started = phase_timing.start() if phase_timing is not None else 0
        if packed_stack_maps:
            # Match the ordinary frontend's direct section route for both
            # x86 object formats. The decoded PIDX is the same emitter input;
            # there is no reason to join and reparse module-wide assembly.
            from .target_objects import emit_x86_64_streamed_module

            stream = emit_x86_64_streamed_module(module, phase_timing=phase_timing)
            if phase_timing is not None:
                phase_timing.add(2, phase_started)
            payload = stream.encode_object(phase_timing)
        elif is_aarch64_linux_triple(module.triple):
            from .self_backend_aarch64_darwin import emit_aarch64_darwin_indexed_module

            assembly = emit_aarch64_darwin_indexed_module(
                module, optimize=optimize, phase_timing=phase_timing,
            )
        else:
            from .self_backend_x86_64_linux import _emit_x86_64_module
            assembly = _emit_x86_64_module(
                "", module=module, windows=is_x86_64_windows_triple(module.triple),
                phase_timing=phase_timing,
            )
        if not packed_stack_maps:
            if phase_timing is not None:
                phase_timing.add(2, phase_started)
            if artifact_kind == "ASM":
                payload = assembly.encode("utf-8")
            else:
                from .target_objects import encode_assembly_object
                payload = encode_assembly_object(
                    assembly, module.triple, phase_timing=phase_timing,
                )
        temporary = output_path + ".tmp"
        try:
            phase_started = phase_timing.start() if phase_timing is not None else 0
            with open(temporary, "wb") as stream:
                stream.write(payload)
            os.replace(temporary, output_path)
            if phase_timing is not None:
                phase_timing.add(11, phase_started)
            if input_receipt_capture is not None:
                from .indexed_input_receipts import finish_capture

                finish_capture(input_receipt_capture, output_path, artifact_kind)
            _debug_phase("publish-complete")
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        return
    if (
        module.triple != "unknown-unknown-unknown"
        and not is_aarch64_darwin_triple(module.triple)
    ):
        raise ValueError(
            "indexed module emitter does not support target " + module.triple
        )
    _debug_phase("target-complete")
    temporary = output_path + ".tmp"
    if artifact_kind == "ASM":
        from .self_backend_aarch64_darwin import emit_aarch64_darwin_indexed_module

        phase_started = phase_timing.start() if phase_timing is not None else 0
        assembly = emit_aarch64_darwin_indexed_module(
            module,
            optimize=optimize,
            phase_timing=phase_timing,
        )
        if phase_timing is not None:
            phase_timing.add(2, phase_started)
        _debug_phase("assembly-complete")
        try:
            phase_started = phase_timing.start() if phase_timing is not None else 0
            with open(temporary, "w", encoding="utf-8") as stream:
                stream.write(assembly)
            os.replace(temporary, output_path)
            if phase_timing is not None:
                phase_timing.add(11, phase_started)
            if input_receipt_capture is not None:
                from .indexed_input_receipts import finish_capture

                finish_capture(input_receipt_capture, output_path, artifact_kind)
            _debug_phase("publish-complete")
        except Exception:
            try:
                os.unlink(temporary)
            except OSError:
                pass
            raise
        return
    phase_started = phase_timing.start() if phase_timing is not None else 0
    from .self_backend_aarch64_darwin import emit_aarch64_darwin_indexed_transport

    transport = emit_aarch64_darwin_indexed_transport(
        module,
        optimize=optimize,
        structured_instructions=True,
        phase_timing=phase_timing,
    )
    if phase_timing is not None:
        phase_timing.add(2, phase_started)
    _debug_phase("transport-complete")
    phase_started = phase_timing.start() if phase_timing is not None else 0
    sections, undefined = transport.assemble_sections()
    if phase_timing is not None:
        phase_timing.add(9, phase_started)
    _debug_phase("assemble-complete")
    if transport.encoded_line_records is not None:
        transport.encoded_line_records.close()
    phase_started = phase_timing.start() if phase_timing is not None else 0
    encoded = encode_native_object_from_sections(
        sections,
        undefined=undefined,
    )
    if phase_timing is not None:
        phase_timing.add(10, phase_started)
    _debug_phase("encode-complete")
    try:
        phase_started = phase_timing.start() if phase_timing is not None else 0
        with open(temporary, "wb") as stream:
            stream.write(encoded)
        os.replace(temporary, output_path)
        if phase_timing is not None:
            phase_timing.add(11, phase_started)
        if input_receipt_capture is not None:
            from .indexed_input_receipts import finish_capture

            finish_capture(input_receipt_capture, output_path, artifact_kind)
        _debug_phase("publish-complete")
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


__all__ = ["emit_indexed_module_file"]
