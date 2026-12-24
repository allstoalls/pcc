"""Libc import ratchet: pcc1 must not grow new libc/libSystem imports.

The LIBC track replaces pcc's own libc closure with pcc-Python
implementations (translation references pinned in the baseline JSON:
musl primary, llvm-libc for the overlay model and math, apple-libc for
Darwin semantics). This gate is the ratchet: the stage1 binary's undefined
symbols must stay a subset of the recorded baseline. Shrinking is progress
and is recorded by deliberately regenerating the baseline with the smaller
set; growth fails here and must be argued, not slipped in.
"""
from __future__ import annotations

import json
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from pcc1_gate import find_current_pcc1, repo_root
from scripts.verify_nolibpython import undefined_symbols

REPO = repo_root()
BASELINE = REPO / "tests" / "libc_import_baseline.json"

_PLATFORM_REASON = (
    None
    if sys.platform == "darwin"
    else "baseline is recorded for darwin-arm64 mach-o imports"
)


@pytest.mark.pcc_gate(unavailable=_PLATFORM_REASON)
@pytest.mark.pcc_gate(probe="pcc1")
def test_pcc1_libc_imports_stay_within_baseline():
    pcc1 = find_current_pcc1(REPO)
    if pcc1 is None:
        pytest.fail(
            "no fresh pcc1 even after auto-provisioning; "
            "run scripts/bootstrap.py --stage 1 and read its output"
        )
    out = subprocess.run(
        ["nm", "-u", str(pcc1)], capture_output=True, text=True, timeout=60
    )
    assert out.returncode == 0, out.stderr
    imports = {
        line.strip()[1:] if line.strip().startswith("_") else line.strip()
        for line in out.stdout.splitlines()
        if line.strip()
    }
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    allowed = set(baseline["symbols"])
    new = sorted(imports - allowed)
    assert not new, (
        "pcc1 grew NEW libc imports not present in the ratchet baseline "
        f"({BASELINE.name}):\n  " + "\n  ".join(new) + "\n"
        "Either implement them in pcc-Python (LIBC track) or argue the "
        "addition and regenerate the baseline deliberately."
    )
    if len(imports) < len(allowed):
        sys.stderr.write(
            f"[libc-ratchet] imports shrank: {len(imports)} < baseline "
            f"{len(allowed)} — tighten {BASELINE.name}\n"
        )


BASELINE_THREADS = REPO / "tests" / "libc_import_baseline_threads.json"
# Outside the build/bootstrap-* glob so find_current_pcc1 never
# selects the threads binary for the threads-off ratchet.
_THREADS_PCC1 = REPO / "build" / "libc-ratchet-threads" / "pcc1"


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=_PLATFORM_REASON)
def test_threads_pcc1_libc_imports_stay_within_baseline():
    """PCC_WITH_THREADS=1 variant of the ratchet (LIBC-P1-IMPORT-RATCHET).

    Builds (or reuses, when fresher than every pcc source) a threads-on
    stage1 pcc1 and holds its undefined symbols to the recorded baseline:
    the threads build may only add the six pthread condvar/mutex symbols
    over the threads-off set.
    """
    from pcc1_gate import pcc1_freshness_cutoff

    if (
        not _THREADS_PCC1.is_file()
        or _THREADS_PCC1.stat().st_mtime < pcc1_freshness_cutoff(REPO)
    ):
        import os
        import shutil
        import tempfile

        # Isolate the threads build behind a private runtime-dir copy:
        # PCC_WITH_THREADS=1 rebuilds runtime archives, and doing that in
        # the shared pcc/runtime tree taints every later threads-off
        # binary (this bit the threads-off ratchet on 2026-08-01).
        with tempfile.TemporaryDirectory(prefix="pcc-threads-runtime-") as tmp:
            runtime_copy = Path(tmp) / "py_runtime"
            source_runtime = REPO / "pcc" / "runtime"
            runtime_copy.mkdir()
            # vendor/ carries the musl sources pcc compiles in place of
            # libSystem imports; omitting it silently re-imports them.
            for entry in ("src", "py", "include", "Makefile", "vendor"):
                source_entry = source_runtime / entry
                if source_entry.is_dir():
                    shutil.copytree(source_entry, runtime_copy / entry)
                elif source_entry.is_file():
                    shutil.copy2(source_entry, runtime_copy / entry)
            build = subprocess.run(
                [sys.executable, str(REPO / "scripts" / "bootstrap.py"), "--stage", "1"],
                capture_output=True,
                text=True,
                timeout=880,
                cwd=str(REPO),
                env={
                    **{k: v for k, v in os.environ.items() if k != "LC_ALL"},
                    "PCC_WITH_THREADS": "1",
                    "PCC_RUNTIME_DIR": str(runtime_copy),
                    "PCC_BOOTSTRAP_OUT_DIR": str(_THREADS_PCC1.parent),
                },
            )
            assert build.returncode == 0, (
                build.stdout[-1500:] + build.stderr[-1500:]
            )
    out = subprocess.run(
        ["nm", "-u", str(_THREADS_PCC1)], capture_output=True, text=True, timeout=60
    )
    assert out.returncode == 0, out.stderr
    imports = {
        line.strip()[1:] if line.strip().startswith("_") else line.strip()
        for line in out.stdout.splitlines()
        if line.strip()
    }
    baseline = json.loads(BASELINE_THREADS.read_text(encoding="utf-8"))
    allowed = set(baseline["symbols"])
    new = sorted(imports - allowed)
    assert not new, (
        "threads-on pcc1 grew NEW libc imports beyond "
        f"{BASELINE_THREADS.name}:\n  " + "\n  ".join(new)
    )
    threads_off = json.loads(BASELINE.read_text(encoding="utf-8"))
    pthread_delta = sorted(allowed - set(threads_off["symbols"]))
    assert all(s.startswith("pthread_") for s in pthread_delta), pthread_delta


BASELINE_LINUX = REPO / "tests" / "libc_import_baseline_linux.json"


def _elf_dynamic_imports(data: bytes) -> set[str]:
    """Undefined symbols of an ELF image; a static image has none.

    The owned linker writes no section headers, so the program headers say
    whether the image has an interpreter or a dynamic table at all.
    """
    assert data[:6] == b"\x7fELF\x02\x01", "pcc1 is not a little-endian ELF64 image"
    table = struct.unpack_from("<Q", data, 32)[0]
    size, count = struct.unpack_from("<HH", data, 54)
    kinds = {struct.unpack_from("<I", data, table + index * size)[0] for index in range(count)}
    assert 1 in kinds, "pcc1 has no loadable segment"
    if not kinds & {2, 3}:  # PT_DYNAMIC, PT_INTERP
        return set()
    symbols = undefined_symbols(data)
    assert symbols, "a dynamic pcc1 must list its undefined symbols"
    return set(symbols)


def test_elf_dynamic_imports_reads_program_headers():
    def image(*kinds):
        header = bytearray(64)
        header[:6] = b"\x7fELF\x02\x01"
        struct.pack_into("<Q", header, 32, 64)
        struct.pack_into("<HH", header, 54, 56, len(kinds))
        return bytes(header) + b"".join(struct.pack("<I52x", kind) for kind in kinds)

    assert _elf_dynamic_imports(image(1, 1, 7)) == set()
    with pytest.raises(ValueError, match="dynamic section"):
        _elf_dynamic_imports(image(1, 2, 3))
    with pytest.raises(AssertionError, match="loadable"):
        _elf_dynamic_imports(image(7))


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux",))
@pytest.mark.pcc_gate(probe="pcc1")
def test_linux_pcc1_libc_imports_stay_within_baseline():
    """Linux twin of the darwin ratchet (LIBC-P1-IMPORT-RATCHET).

    The owned linker makes pcc1 a static executable, so its baseline is empty.
    """
    pcc1 = find_current_pcc1(REPO)
    assert pcc1 is not None, "no fresh pcc1; run scripts/bootstrap.py --stage 1"
    imports = _elf_dynamic_imports(Path(pcc1).read_bytes())
    baseline = json.loads(BASELINE_LINUX.read_text(encoding="utf-8"))
    allowed = set(baseline["symbols"])
    new = sorted(imports - allowed)
    assert not new, (
        "linux pcc1 grew NEW libc imports beyond "
        f"{BASELINE_LINUX.name}:\n  " + "\n  ".join(new)
    )
    if len(imports) < len(allowed):
        sys.stderr.write(
            f"[libc-ratchet-linux] imports shrank: {len(imports)} < baseline "
            f"{len(allowed)} — tighten {BASELINE_LINUX.name}\n"
        )


def test_linux_baseline_is_platform_labeled_and_distinct_from_darwin():
    """The two baselines must not be confused for each other."""
    linux = json.loads(BASELINE_LINUX.read_text(encoding="utf-8"))
    darwin = json.loads(BASELINE.read_text(encoding="utf-8"))
    assert linux["platform"] == "linux"
    assert darwin["platform"] == "darwin-arm64"
    # A static Linux image imports nothing; Mach-O always reaches libSystem.
    assert linux["symbols"] == [] and linux["count"] == 0
    assert {"__chkstk_darwin", "_tlv_bootstrap"} <= set(darwin["symbols"])
