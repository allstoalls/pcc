"""Find a kept object by what the backend made it from.

``module_object_cache`` finds the object of a module before its worker starts,
by the compiler and by everything the worker would read. An edit of the
compiler therefore finds none of them, and every module goes through the
frontend again. Most modules still give the backend what they gave it before.
A worker asks here when code generation has finished, and takes the object
that the same emitter made from the same kernel (``direct_object_cache``
describes the key). About three quarters of a worker's time is the backend's.

An object is not kept twice: a reference, one small file under the key, names
the file of ``module_object_cache`` that has it, with the digest of the object.
A reference to a file that is gone or has another object costs one run of the
backend. References live in the directory of the objects and leave it with
them, the unused ones first.

The coordinator offers this to its workers with a file in their artifact
directory. It does so only on CPython on arm64 macOS: the sources of a compiled
pcc's backend cannot be told from the rest of it, and the emitter's identity
exists for that target alone.
"""

from __future__ import annotations

import os

_SCHEMA = "pcc.kernel-object.v1"
_TARGET = "arm64-apple-darwin"
_OFFER = "kept-kernels.txt"
_REFERENCE = "object.pcr"


def offer(artifact_directory: str, directory: str) -> None:
    """Let the workers of this compile look in ``directory``."""
    import sys as execution_runtime

    from pcc.frontends.python.pipeline_targets import host_target_triple

    if execution_runtime.implementation.name != "cpython" or host_target_triple() != _TARGET:
        return
    from pcc.driver.bootstrap_cache_identity import current_darwin_arm64_emitter_sha256

    try:
        identity = current_darwin_arm64_emitter_sha256(None, directory)
        version = execution_runtime.version_info
        with open(os.path.join(artifact_directory, _OFFER), "w", encoding="utf-8",
                  errors="surrogateescape") as stream:
            stream.write("\n".join([
                _SCHEMA, directory, "cpython " + str(version[0]) + "." + str(version[1]) + " " + identity,
            ]))
    except (OSError, ValueError):
        # Without an offer every module is emitted.
        return


def find(module, target: str, artifact_directory: str, index: int):
    """The object kept for what this worker is about to emit, or None.

    Leaves the key for the coordinator, which keeps the object afterwards.
    """
    from pcc.frontends.python.direct_object_cache import kernel_digest

    try:
        with open(os.path.join(artifact_directory, _OFFER), encoding="utf-8",
                  errors="surrogateescape") as stream:
            schema, directory, identity = stream.read().split("\n")
    except (OSError, ValueError):
        return None
    if schema != _SCHEMA:
        return None
    try:
        key = kernel_digest(identity, module, target, artifact_directory, index)
        contents = _read(directory, key)
        with open(_note_path(artifact_directory, index), "w", encoding="ascii") as stream:
            stream.write(key + ("\tkept" if contents is not None else "\tmade"))
    except (OSError, ValueError):
        # The codec has limits that the emitter has not.
        return None
    return contents


def _read(directory: str, key: str):
    from pcc.frontends.python.module_object_cache import _bytes_digest

    path = _reference_path(directory, key)
    try:
        with open(path, encoding="ascii") as stream:
            schema, name, digest = stream.read().split("\t")
        if schema != _SCHEMA:
            return None
        with open(os.path.join(directory, name), "rb") as stream:
            data = stream.read()
        contents = data[data.find(b"\n\n") + 2:]
        if _bytes_digest(contents) != digest:
            return None
        os.utime(path)
        return contents
    except (OSError, ValueError):
        return None


def refer(directory: str, artifact_directory: str, index: int, path: str, digest: str) -> bool:
    """Name the file ``path`` of ``directory`` as the one with the object that
    the worker of module ``index`` left. Whether the worker had found it here."""
    try:
        with open(_note_path(artifact_directory, index), encoding="ascii") as stream:
            key, origin = stream.read().split("\t")
    except (OSError, ValueError):
        return False
    reference = _reference_path(directory, key)
    temporary = reference + "." + str(os.getpid()) + ".tmp"
    os.makedirs(os.path.dirname(reference), exist_ok=True)
    with open(temporary, "w", encoding="ascii") as stream:
        stream.write("\t".join([_SCHEMA, path[len(directory) + 1:], digest]))
    os.replace(temporary, reference)
    return origin == "kept"


def _note_path(artifact_directory: str, index: int) -> str:
    return os.path.join(artifact_directory, "module_" + str(index) + ".kernel")


def _reference_path(directory: str, key: str) -> str:
    return os.path.join(directory, key[:2], key, _REFERENCE)
