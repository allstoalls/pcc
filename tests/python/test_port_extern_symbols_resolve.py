"""Every runtime-port ``extern("py_*"/"pcc_*")`` must resolve at link time.

Regression for docs/investigations/capi-port-extern-static-inline-py-type-of.md:
commit 93cfbca5 made six py_capi_*_runtime port modules bind
``extern("py_type_of", ...)`` — but ``py_type_of`` is a ``static inline`` in
py_internal.h with no linkable symbol, so the port-tier app link died with
undefined ``_py_type_of`` far away from the cause (and only on a full
archive rebuild; incremental stamps hid it).

This test statically closes the class: collect every ``extern("<name>")``
binding in the pcc/runtime/py modules the archive contains whose name starts
with ``py_`` or ``pcc_`` (runtime-owned namespaces), and assert each name is
an exported text symbol in that archive. Modules of another platform (the
Windows and Linux ports) and of another configuration
(freestanding_gc_pressure, which binds a symbol the program provides) are
checked by the archive that contains them.
"""
from __future__ import annotations

import platform
import re
import subprocess
import sys
from pathlib import Path

from pcc.backend import linux_thread_intrinsics

REPO = Path(__file__).absolute().parents[2]
PORT_DIR = REPO / "pcc" / "runtime" / "py"

_EXTERN_RE = re.compile(r'extern\(\s*"((?:py_|pcc_)[A-Za-z0-9_]+)"')


# A member header: "<archive>(py_obj.o):" from Darwin nm, "py_obj.o:" from GNU nm.
_MEMBER_RE = re.compile(r"(?:^|\()([A-Za-z0-9_]+)\.o\)?:$")


def _archive_members_and_symbols(archive: Path) -> tuple[set[str], set[str]]:
    out = subprocess.run(
        ["nm", "-g", str(archive)],
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    ).stdout
    members = set()
    syms = set()
    for line in out.splitlines():
        member = _MEMBER_RE.search(line.strip())
        if member is not None:
            members.add(member.group(1))
            continue
        parts = line.split()
        # "<addr> T _name" — exported text/data symbols only.
        if len(parts) == 3 and parts[1] in ("T", "D", "S", "B"):
            syms.add(parts[2].lstrip("_"))
    return members, syms


def test_port_extern_names_resolve_in_runtime_archive(pcc_runtime_archive):
    members, defined = _archive_members_and_symbols(Path(pcc_runtime_archive))
    assert {"py_obj", "py_gc_backend", "freestanding_gc_state"} <= members, (
        "archive member listing drift: " + ", ".join(sorted(members)[:10])
    )
    externed: dict[str, list[str]] = {}
    for src in sorted(PORT_DIR.glob("*.py")):
        if src.stem not in members:
            continue
        for name in _EXTERN_RE.findall(src.read_text()):
            externed.setdefault(name, []).append(src.name)
    assert externed, "no extern() bindings found — regex or layout drift"
    if sys.platform == "linux":
        # The link adds these machine boundaries, which no compiled module has.
        helpers = linux_thread_intrinsics.assembly(platform.machine() in ("aarch64", "arm64"))
        defined |= set(re.findall(r"^\.globl (\w+)$", helpers, re.MULTILINE))

    missing = {
        name: files for name, files in externed.items() if name not in defined
    }
    assert not missing, (
        "port modules extern() runtime symbols with no exported definition "
        "(static inline? typo? module not archived?):\n"
        + "\n".join(f"  {n}  <- {', '.join(fs)}" for n, fs in sorted(missing.items()))
    )
