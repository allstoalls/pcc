"""The configuration of a target (Reference: conditional compilation, set configuration options)."""
from __future__ import annotations

# The release that the sources of the standard library belong to: its number, commit and date.
LIBRARY_VERSION = "1.93.0", "254b59607d4417e9dffbc307138ae5c86280fe4c", "2026-01-19"


def configuration(triple, features=(), debug=False, panic="unwind", extra=()):
    """The active options as (name, value or None).

    `pcc` is always one of them, as `miri` is when that runs a program: a crate that counts on something that only holds
    with another compiler or library can ask for it.
    """
    machine, _, system = triple.partition("-")
    if machine == "arm64":
        machine = "aarch64"
    darwin = "darwin" in system or "apple" in system
    options = {
        ("target_arch", machine), ("target_pointer_width", "64"), ("target_endian", "little"),
        ("target_vendor", "apple" if darwin else "unknown"), ("target_os", "macos" if darwin else "linux"),
        ("target_env", "" if darwin else "gnu"), ("target_abi", ""), ("target_family", "unix"), ("unix", None),
        ("panic", panic), ("pcc", None), ("target_thread_local", None), ("target_has_reliable_f16", None),
    }
    for width in ("8", "16", "32", "64", "ptr", *(("128",) if machine == "aarch64" else ())):
        options |= {("target_has_atomic", width), ("target_has_atomic_load_store", width),
                    ("target_has_atomic_equal_alignment", width)}
    options |= {("target_has_atomic", None), ("target_has_atomic_load_store", None)}
    if machine == "aarch64":
        options.add(("target_feature", "lse"))  # Not `neon`: the code generator has no vector registers.
    if debug:
        options |= {("debug_assertions", None), ("overflow_checks", None), ("ub_checks", None)}
    options |= {("feature", f) for f in features}
    options |= set(extra)
    return options
