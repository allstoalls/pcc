"""Ordered internal linker inputs shared by native and reference drivers."""

import os
import time

SCHEMA = "pcc.macho-internal-inputs.v1"


def read_internal_input_manifest(path: str) -> list[tuple[str, str]]:
    try:
        with open(path, "r", encoding="utf-8") as stream:
            lines = stream.read().splitlines()
    except OSError as exc:
        raise ValueError("cannot read internal-input manifest: " + str(exc)) from exc
    if len(lines) < 2 or lines[0] != SCHEMA:
        raise ValueError("invalid internal-input manifest schema")
    try:
        expected = int(lines[1])
    except ValueError as exc:
        raise ValueError("invalid internal-input manifest count") from exc
    if expected < 1 or len(lines) != expected + 2:
        raise ValueError("internal-input manifest count mismatch")
    inputs = []
    for record in lines[2:]:
        kind, separator, raw_path = record.partition("\t")
        if separator != "\t" or kind not in ("ASM", "PCO") or not raw_path:
            raise ValueError("invalid internal-input manifest record")
        if "\t" in raw_path or "\n" in raw_path or "\r" in raw_path:
            raise ValueError("invalid internal-input manifest path")
        inputs.append((kind, raw_path))
    return inputs


def load_ordered_link_inputs(ordered: list[tuple[str, str]]) -> list:
    """Assemble each ASM input and decode each PCO input, in manifest order.

    Each input is read and decoded on its own, so the loads run on the
    ordered link pool, in parallel where native threads run so
    (``macho_parallel.cpu_bound_link_jobs``).  The result holds one
    ``(object, milliseconds)`` pair per input in manifest order; a failure is
    the earliest failing input's own error, as in a serial loop.
    """
    from .macho_parallel import cpu_bound_link_jobs, ordered_parallel_map

    total_bytes = 0
    for _kind, path in ordered:
        if os.path.isfile(path):
            total_bytes += os.path.getsize(path)
    return ordered_parallel_map(
        list(ordered), _load_link_input, total_bytes=total_bytes,
        jobs=cpu_bound_link_jobs(),
    )


def _load_link_input(item) -> tuple:
    kind, path = item
    started = time.monotonic()
    if kind == "ASM":
        from pcc.backend.arm64_asm_driver import assemble_file
        from pcc.backend.native_object import NativeObject

        with open(path, "r", encoding="utf-8") as stream:
            sections, undefined = assemble_file(stream.read())
        loaded = NativeObject.from_sections(sections, undefined=undefined)
    else:
        from pcc.backend.native_object import decode_packed_native_object

        with open(path, "rb") as stream:
            loaded = decode_packed_native_object(stream.read())
    return loaded, (time.monotonic() - started) * 1000.0
