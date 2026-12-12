"""The owned final link runs its per-section relocation work in parallel.

A self-host link merges more than 300 MiB of __text, which the relocatable
merge splits into 32 MiB ``__TEXT,__textN`` sections (``_TEXT_CHUNK_BYTES``).
``OwnedMergedSourceView`` validates, normalizes and packs each merged
section's relocations independently of every other section, and the merge
reads each input section's relocations independently of every other input,
so both hand that work to the linker's ordered thread pool
(``macho_parallel.ordered_parallel_map``): fixed ownership, results in their
serial order, and the lowest failing item's error.  These tests shrink the
chunk limit so tiny inputs produce several text sections, force worker
threads even under a GIL-bound host, and require the serial bytes and the
serial diagnostics.
"""
from __future__ import annotations

import threading

import pytest

from pcc.backend import macho_link, macho_parallel
from pcc.backend import macho_spec as spec
from pcc.backend import native_object as native_object_module
from pcc.backend.macho_exec import link_executable
from pcc.backend.macho_obj import (
    DATA_SECTION_FLAGS,
    TEXT_SECTION_FLAGS,
    Relocation,
    Section,
    TextSymbol,
)
from pcc.backend.native_object import (
    NativeObject,
    NativeObjectError,
    OwnedMergedSourceView,
    decode_packed_native_object,
    encode_native_object,
)

_RET = bytes.fromhex("c0035fd6")
_BL = bytes.fromhex("00000094")
_WORKER_PREFIX = "pcc-macho-link-"


def _function(name: str, callee: str | None) -> NativeObject:
    relocations = ()
    undefined = []
    data = _RET
    if callee is not None:
        data = _BL + _RET
        relocations = (Relocation(
            offset=0, symbol=callee, type=spec.ARM64_RELOC_BRANCH26, pcrel=True,
        ),)
        undefined = [callee]
    return NativeObject.from_sections([Section(
        sectname="__text", segname="__TEXT", flags=TEXT_SECTION_FLAGS,
        align_log2=2, data=data, symbols=(TextSymbol(name, 0),),
        relocations=relocations,
    )], undefined=undefined)


def _pointer_table() -> NativeObject:
    """A data section with a symbol pointer and a section-target pointer."""
    return NativeObject.from_sections([
        Section(
            sectname="__data", segname="__DATA", flags=DATA_SECTION_FLAGS,
            align_log2=3, data=b"\0" * 8, symbols=(TextSymbol("_value", 0),),
        ),
        Section(
            sectname="__ptrs", segname="__DATA", flags=DATA_SECTION_FLAGS,
            align_log2=3, data=b"\0" * 16,
            relocations=(
                Relocation(0, "_f3", spec.ARM64_RELOC_UNSIGNED, False, length=3),
                Relocation(
                    8, "", spec.ARM64_RELOC_UNSIGNED, False, length=3,
                    section=("__DATA", "__data"), target_offset=0,
                ),
            ),
        ),
    ], undefined=["_f3"])


def _inputs(packed: bool) -> list:
    objects = [
        _function("_main", "_f1"),
        _function("_f1", "_f2"),
        _function("_f2", "_f3"),
        _function("_f3", None),
        _pointer_table(),
    ]
    if packed:
        return [decode_packed_native_object(encode_native_object(obj)) for obj in objects]
    return objects


def _record_worker_threads(monkeypatch, module, name: str) -> list[str]:
    seen: list[str] = []
    original = getattr(module, name)

    def recording(*args, **kwargs):
        seen.append(threading.current_thread().name)
        return original(*args, **kwargs)

    monkeypatch.setattr(module, name, recording)
    return seen


def _force_worker_threads(monkeypatch) -> None:
    """Use the configured pool even on a GIL-bound host, for these contracts."""
    monkeypatch.setenv(macho_parallel.PARALLEL_JOBS_ENV, "4")
    for module in (native_object_module, macho_link):
        monkeypatch.setattr(module, "cpu_bound_link_jobs", lambda: None)


def _link(packed: bool) -> bytes:
    return link_executable(
        _inputs(packed), _consume_inputs=True, _direct_source_view=True,
    )


@pytest.mark.parametrize("packed", [False, True], ids=["indexed", "packed"])
def test_parallel_section_work_links_the_serial_bytes(monkeypatch, packed):
    monkeypatch.setattr(macho_link, "_TEXT_CHUNK_BYTES", 1)
    monkeypatch.setenv(macho_parallel.PARALLEL_JOBS_ENV, "off")
    expected = _link(packed)

    _force_worker_threads(monkeypatch)
    validated = _record_worker_threads(
        monkeypatch, native_object_module, "_validate_source_section_relocations",
    )
    normalized = _record_worker_threads(
        monkeypatch, native_object_module, "_normalized_section_target_payload",
    )
    packed_rows = _record_worker_threads(
        monkeypatch, native_object_module, "_packed_final_link_section_rows",
    )
    read = _record_worker_threads(monkeypatch, macho_link, "_read_relocations")

    assert _link(packed) == expected
    for seen in (validated, normalized, packed_rows, read):
        assert any(name.startswith(_WORKER_PREFIX) for name in seen), seen


def test_parallel_text_chunks_keep_their_relocations(monkeypatch):
    monkeypatch.setattr(macho_link, "_TEXT_CHUNK_BYTES", 1)
    _force_worker_threads(monkeypatch)
    view = macho_link.link_relocatable_native(_inputs(True), _source_view=True)
    text = [section for section in view.sections() if section["segname_str"] == "__TEXT"]
    assert [section["sectname_str"] for section in text] == [
        "__text", "__text1", "__text2", "__text3",
    ]
    assert [section["nreloc"] for section in text] == [1, 1, 1, 0]


def _bad_text_sections() -> tuple:
    branch = spec.ARM64_RELOC_BRANCH26
    sections = []
    for index, target in enumerate(("_x", "_missing_first", "_missing_second")):
        sections.append(Section(
            sectname="__text" + (str(index) if index else ""), segname="__TEXT",
            flags=TEXT_SECTION_FLAGS, align_log2=2, data=_BL + _RET,
            symbols=(TextSymbol("_s" + str(index), 0),),
            relocations=[Relocation(offset=0, symbol=target, type=branch, pcrel=True)],
        ))
    return tuple(sections)


def test_parallel_section_validation_reports_the_lowest_failing_section(monkeypatch):
    monkeypatch.setenv(macho_parallel.PARALLEL_JOBS_ENV, "off")
    with pytest.raises(NativeObjectError) as serial:
        OwnedMergedSourceView(_bad_text_sections(), undefined=["_x"])
    assert "_missing_first" in str(serial.value)

    _force_worker_threads(monkeypatch)
    with pytest.raises(NativeObjectError) as parallel:
        OwnedMergedSourceView(_bad_text_sections(), undefined=["_x"])
    assert str(parallel.value) == str(serial.value)


def test_gil_bound_host_keeps_cpu_bound_link_work_inline(monkeypatch):
    import sys

    monkeypatch.setattr(sys, "_is_gil_enabled", lambda: True, raising=False)
    assert macho_parallel.cpu_bound_link_jobs() == 1
    monkeypatch.setattr(sys, "_is_gil_enabled", lambda: False, raising=False)
    assert macho_parallel.cpu_bound_link_jobs() is None


def _write_inputs(tmp_path, packed_objects) -> list:
    from pcc.backend.native_object import encode_native_object

    ordered = []
    for index, obj in enumerate(packed_objects):
        path = tmp_path / f"input{index}.pco"
        path.write_bytes(encode_native_object(obj))
        ordered.append(("PCO", str(path)))
    return ordered


def test_ordered_link_inputs_load_on_workers_in_manifest_order(monkeypatch, tmp_path):
    from pcc.backend import macho_internal_inputs

    ordered = _write_inputs(tmp_path, _inputs(False))
    monkeypatch.setenv(macho_parallel.PARALLEL_JOBS_ENV, "off")
    serial = [(obj.encoded, obj.sections, obj.symbols) for obj, _ms in
              macho_internal_inputs.load_ordered_link_inputs(ordered)]
    assert [encoded for encoded, _sections, _symbols in serial] == [
        open(path, "rb").read() for _kind, path in ordered
    ]

    monkeypatch.setenv(macho_parallel.PARALLEL_JOBS_ENV, "4")
    monkeypatch.setattr(macho_parallel, "cpu_bound_link_jobs", lambda: None)
    seen = _record_worker_threads(monkeypatch, native_object_module, "decode_packed_native_object")
    loaded = macho_internal_inputs.load_ordered_link_inputs(ordered)
    assert [(obj.encoded, obj.sections, obj.symbols) for obj, _ms in loaded] == serial
    assert all(type(ms) is float and ms >= 0 for _obj, ms in loaded)
    assert any(name.startswith(_WORKER_PREFIX) for name in seen), seen


def test_ordered_link_inputs_report_the_earliest_failing_input(monkeypatch, tmp_path):
    from pcc.backend import macho_internal_inputs

    ordered = _write_inputs(tmp_path, _inputs(False))
    (tmp_path / "input1.pco").write_bytes(b"not a native object")
    ordered[3] = ("PCO", str(tmp_path / "missing.pco"))
    monkeypatch.setenv(macho_parallel.PARALLEL_JOBS_ENV, "off")
    with pytest.raises(NativeObjectError) as serial:
        macho_internal_inputs.load_ordered_link_inputs(ordered)

    monkeypatch.setenv(macho_parallel.PARALLEL_JOBS_ENV, "4")
    monkeypatch.setattr(macho_parallel, "cpu_bound_link_jobs", lambda: None)
    with pytest.raises(NativeObjectError) as parallel:
        macho_internal_inputs.load_ordered_link_inputs(ordered)
    assert str(parallel.value) == str(serial.value)
