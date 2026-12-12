"""Foreign Metal kernel assets (``kernel_source=foreign-msl-asset``).

A foreign kernel is Metal source written outside pcc and vendored unchanged,
with its license notice. It is admitted only as a record: where the files came
from and their SHA-256, the library they form and its compile options, and for
each entry function its function constants, binding signature and thread and
grid policy, together with a CPU oracle in the asset's own module.
``library_source`` refuses a file whose content no longer matches its record,
so an edited copy cannot run under the foreign label.

The device runtime compiles the library at run time like any other source
(``pcc_metal_device_pipeline_create_constants``); the operating system's
shader compiler is the accepted platform boundary, and the source is not pcc's.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path


KERNEL_SOURCE = "foreign-msl-asset"
ASSET_ROOT = Path(__file__).resolve().parent


class ForeignAssetError(ValueError):
    """A vendored file does not match its record, or a name is unknown."""


@dataclass(frozen=True)
class AssetFile:
    path: str
    """Path below ``ASSET_ROOT``."""
    upstream: str
    """Path in the upstream repository at the recorded commit."""
    sha256: str


@dataclass(frozen=True)
class Binding:
    index: int
    kind: str
    """``buffer`` or ``bytes``."""
    element: str
    """``f32`` or the name of the struct passed by value."""
    access: str
    """``read`` or ``write``."""


@dataclass(frozen=True)
class FunctionConstant:
    index: int
    name: str
    data_type: str
    when_undefined: object
    """The value the source uses when the constant is not defined."""


@dataclass(frozen=True)
class Entry:
    function: str
    bindings: tuple[Binding, ...]
    constants: tuple[FunctionConstant, ...]
    threads: tuple[int, int, int]
    """Threads per thread group, fixed by the source."""
    grid: str
    """The thread-group grid as a function of the problem shape."""


@dataclass(frozen=True)
class ForeignKernelAsset:
    name: str
    repository: str
    commit: str
    license: AssetFile
    license_spdx: str
    files: tuple[AssetFile, ...]
    """The library's files in the order they are joined."""
    prelude: str
    """Text pcc puts before the files; the files assume it is in scope."""
    language_version: int
    """Metal language version, ``major << 16 | minor``."""
    math_mode: str
    entries: tuple[Entry, ...]
    kernel_source: str = KERNEL_SOURCE

    def entry(self, function: str) -> Entry:
        for item in self.entries:
            if item.function == function:
                return item
        raise ForeignAssetError(f"{self.name} has no entry {function!r}")


def _checked_bytes(item: AssetFile) -> bytes:
    data = (ASSET_ROOT / item.path).read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != item.sha256:
        raise ForeignAssetError(
            f"{item.path} has SHA-256 {digest}, the record says {item.sha256}"
        )
    return data


def verify(asset: ForeignKernelAsset) -> None:
    """Check the license notice and every file against the record."""
    _checked_bytes(asset.license)
    for item in asset.files:
        _checked_bytes(item)


def library_source(asset: ForeignKernelAsset) -> str:
    """The prelude and the verified files, joined in library order."""
    verify(asset)
    return asset.prelude + "".join(
        _checked_bytes(item).decode("utf-8") for item in asset.files
    )
