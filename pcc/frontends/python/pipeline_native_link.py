"""Clang linking and runtime C-API export/isolation policy."""

from __future__ import annotations

import os
import subprocess
import sys
from typing import Optional

from pcc.frontends.python.pipeline_modes import failed_process_detail
from pcc.driver.paths import join_strings


class NativeLinkError(RuntimeError):
    """The native link request failed its owned boundary."""


def native_extension_export_link_flags(
    needs_native_extension_exports: bool = False,
    *,
    platform: Optional[str] = None,
) -> list[str]:
    if not needs_native_extension_exports:
        return []
    selected = sys.platform if platform is None else str(platform)
    if selected == "darwin":
        return ["-Wl,-export_dynamic"]
    if selected.startswith("linux"):
        return ["-rdynamic"]
    return []


def capi_export_anchor_symbols(
    runtime_archive: str,
    *,
    archive_requires_provenance,
    archive_bundle_valid,
    host_python_command,
    require_verified_inventory: bool = False,
) -> list[str]:
    sidecar = runtime_archive + ".capi_syms"
    requires_verified_inventory = (
        require_verified_inventory or archive_requires_provenance(runtime_archive)
    )
    if requires_verified_inventory and not archive_bundle_valid(runtime_archive):
        raise NativeLinkError(
            "pcc-Python runtime archive has an invalid C-API inventory bundle: "
            + sidecar
        )
    try:
        with open(sidecar, "r") as stream:
            inventory_text = stream.read()
        anchors: list[str] = []
        seen: set[str] = set()
        for line in inventory_text.splitlines():
            symbol = line.strip()
            if symbol and symbol not in seen:
                seen.add(symbol)
                anchors.append(symbol)
        if anchors:
            if requires_verified_inventory:
                canonical_inventory = join_strings(anchors, "\n") + "\n"
                if inventory_text != canonical_inventory:
                    raise NativeLinkError(
                        "pcc-Python runtime C-API inventory is not canonical: "
                        + sidecar
                    )
                if not archive_bundle_valid(runtime_archive):
                    raise NativeLinkError(
                        "pcc-Python runtime C-API inventory changed during link: "
                        + sidecar
                    )
            return anchors
    except NativeLinkError:
        raise
    except Exception as exc:
        if requires_verified_inventory:
            raise NativeLinkError(
                "cannot read verified pcc-Python runtime C-API inventory: "
                + sidecar
            ) from exc
    if requires_verified_inventory:
        raise NativeLinkError(
            "verified pcc-Python runtime C-API inventory is empty: " + sidecar
        )
    from pcc.tools.runtime_archive_provenance import is_capi_export_symbol

    nm_code = (
        "import subprocess\n"
        "import sys\n"
        "try:\n"
        "    out = subprocess.check_output(['nm', '-g', sys.argv[1]], stderr=subprocess.STDOUT, text=True, timeout=120)\n"
        "except Exception:\n"
        "    raise SystemExit(1)\n"
        "sys.stdout.write(out)\n"
    )
    try:
        output = subprocess.check_output(
            [host_python_command(), "-c", nm_code, runtime_archive],
            text=True,
        )
    except Exception:
        return []
    anchors = []
    seen = set()
    for line in output.splitlines():
        parts = line.split()
        if len(parts) != 3 or parts[1] == "U" or not parts[1].isupper():
            continue
        symbol = parts[2]
        if not is_capi_export_symbol(symbol):
            continue
        if symbol in seen:
            continue
        seen.add(symbol)
        anchors.append(symbol)
    return anchors


def runtime_archive_link_args_for_owner(
    runtime_archive: str,
    needs_native_extension_exports: bool = False,
    *,
    owned_link: bool,
    reference_link_args,
) -> list[str]:
    """Do not resolve reference-linker anchors for an unused owned command.

    Preserve the existing callback path when no new export surface is needed.
    The owned linker receives its verified inventory through a separate typed
    argument, never through host linker flags or a symbol-list subprocess.
    """
    if owned_link and needs_native_extension_exports:
        return [runtime_archive]
    return reference_link_args(runtime_archive, needs_native_extension_exports)


def runtime_archive_link_args_for_native_extensions(
    runtime_archive: str,
    needs_native_extension_exports: bool = False,
    *,
    anchor_symbols,
    platform: Optional[str] = None,
) -> list[str]:
    if not needs_native_extension_exports:
        return [runtime_archive]
    anchors = anchor_symbols(runtime_archive)
    if not anchors:
        selected = sys.platform if platform is None else str(platform)
        if selected == "darwin":
            return ["-Wl,-u,_PyArg_ParseTuple", runtime_archive]
        if selected.startswith("linux"):
            return ["-Wl,-u,PyArg_ParseTuple", runtime_archive]
        return [runtime_archive]
    return [f"-Wl,-u,{symbol}" for symbol in anchors] + [runtime_archive]
