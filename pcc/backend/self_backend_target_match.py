from __future__ import annotations

"""Pure target-triple matchers for the self backend."""


def _target_components(triple: str) -> list[str]:
    components = triple.lower().split("-")
    if len(components) < 2 or len(components) > 4:
        return []
    for component in components:
        if not component:
            return []
        for char in component:
            if char not in "abcdefghijklmnopqrstuvwxyz0123456789_.":
                return []
    return components


def _matches_versioned_os(component: str, name: str) -> bool:
    if component == name:
        return True
    if not component.startswith(name):
        return False
    version = component[len(name) :]
    for part in version.split("."):
        if not part:
            return False
        for char in part:
            if char not in "0123456789":
                return False
    return True


def is_aarch64_darwin_triple(triple: str) -> bool:
    components = _target_components(triple)
    if len(components) < 3:
        return False
    return (
        (components[0] == "arm64" or components[0] == "aarch64")
        and components[1] == "apple"
        and (
            _matches_versioned_os(components[2], "darwin")
            or _matches_versioned_os(components[2], "macosx")
        )
    )


def is_x86_64_linux_triple(triple: str) -> bool:
    components = _target_components(triple)
    if not components:
        return False
    if components[0] != "x86_64" and components[0] != "amd64":
        return False
    return _linux_components(components)


def _linux_components(components: list[str]) -> bool:
    # Keep unambiguous compact arch-OS and arch-OS-ABI aliases. In the
    # canonical arch-vendor-OS[-ABI] form only the OS field selects Linux;
    # GNU is an ABI/environment label also used by Windows and other OSes.
    if len(components) == 2:
        return _matches_versioned_os(components[1], "linux")
    if len(components) == 3 and components[2] in ("gnu", "musl"):
        return _matches_versioned_os(components[1], "linux")
    return _matches_versioned_os(components[2], "linux")


def is_aarch64_linux_triple(triple: str) -> bool:
    # The selector asks for the ABI on each call and external symbol. The
    # canonical targets need neither a split nor a second synthetic triple.
    if type(triple) is str:
        if triple == "arm64-apple-darwin" or triple == "aarch64-apple-darwin":
            return False
        if triple == "aarch64-unknown-linux-gnu" or triple == "aarch64-linux-gnu":
            return True
    parts = _target_components(triple)
    if not parts or parts[0] not in ("aarch64", "arm64"):
        return False
    return _linux_components(parts)


def is_x86_64_windows_triple(triple: str) -> bool:
    parts = _target_components(triple)
    if len(parts) < 3 or parts[0] not in ("x86_64", "amd64"):
        return False
    return parts[2] in ("windows", "win32") and (
        len(parts) == 3 or parts[3] in ("msvc", "gnu")
    )


def is_wasm64_triple(triple: str) -> bool:
    """The browser target: 64-bit linear memory and a JavaScript host."""
    parts = _target_components(triple)
    return len(parts) >= 2 and parts[0] == "wasm64" and all(part == "unknown" for part in parts[1:])


def require_self_backend_target(triple: str) -> None:
    """Refuse a triple that ``resolve_self_backend_target`` has no emitter
    for, without importing the emitters."""
    if (is_x86_64_windows_triple(triple) or is_aarch64_linux_triple(triple)
            or is_aarch64_darwin_triple(triple) or is_x86_64_linux_triple(triple)
            or is_wasm64_triple(triple)):
        return
    from . import BackendUnavailable

    raise BackendUnavailable("self backend has no emitter for target triple " + repr(triple))


def target_os_name(triple: str) -> str:
    """Interpret the OS field without mistaking a vendor/environment for it."""
    parts = _target_components(triple)
    if not parts:
        return "unknown"
    compact_linux = len(parts) == 3 and parts[2] in ("gnu", "musl") and parts[1].startswith("linux")
    os_part = parts[1] if len(parts) == 2 or compact_linux else parts[2]
    if os_part in ("windows", "win32"):
        return "win32"
    if _matches_versioned_os(os_part, "darwin") or _matches_versioned_os(os_part, "macosx"):
        return "darwin"
    if _matches_versioned_os(os_part, "linux"):
        return "linux"
    if _matches_versioned_os(os_part, "freebsd"):
        return "freebsd"
    if is_wasm64_triple(triple):
        # The JavaScript host serves Linux system calls with x86-64 numbers
        # (pcc/runtime/wasm64/host.mjs), so the Linux runtime runs on it.
        return "linux"
    return "unknown"


def aarch64_has_rcpc(triple: str) -> bool:
    """Whether the target's cores implement FEAT_LRCPC (LDAPR).

    Every Apple arm64 core pcc targets (M1 and later) does, and LLVM selects
    LDAPR for an acquire load there. Linux AArch64 promises only the base
    architecture (it gets no LSE either), so it keeps LDAR.
    """
    parts = _target_components(triple)
    if not parts or parts[0] not in ("aarch64", "arm64"):
        return False
    return target_os_name(triple) == "darwin"
