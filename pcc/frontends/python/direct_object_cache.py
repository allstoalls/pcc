"""Reuse a codegen worker's native object when its emitter input is unchanged.

A Stage1 codegen worker spends about 90% of its time in the self backend,
after the frontend has captured the module's indexed kernel. The backend's
output is a function of that kernel, the emitter sources, the target and the
PCC_ settings, so an object emitted once for the same four can be reused:
after an edit, most modules' kernels are unchanged and only the frontend
reruns for them.

Compiles of programs, which name no emitter identity, ask kernel_objects with
the same digest: it finds the object among those that module_object_cache keeps.

The cache is active only in CPython workers (native pcc workers are not yet
qualified for it) and where the bootstrap names the emitter identity
(PCC_SELF_BACKEND_OBJECT_CACHE_IDENTITY, pcc/backend/self_backend_cache_
identity.py) and PCC_SELF_BACKEND_OBJECT_CACHE is not off. The kernel is keyed
by its own codec bytes (encode_indexed_module_file, the cross-process handoff
format) and the names it leaves out. Settings that only steer
scheduling, paths, timing or cache bookkeeping are left out of the key, and so
are those that only the frontend reads: what they change is in the kernel. A
setting that names its default is the same as none. The variables of the test
suite, which no compiler module reads, are left out too: one differs between
two pytest workers and would keep each from the other's objects. Any other
PCC_ variable is in the key, so an unknown setting can only cost a miss.

pcc/tools/compiler_cache_retention.py holds the directory to its size. A hit
records that the object was used, and the coordinator asks for maintenance
after its workers have finished.
"""

from __future__ import annotations

import hashlib
import os

_SCHEMA = b"pcc.direct-object-cache.v1\0"
_IDENTITY_ENV = "PCC_SELF_BACKEND_OBJECT_CACHE_IDENTITY"
_ENABLED_ENV = "PCC_SELF_BACKEND_OBJECT_CACHE"
_DIR_ENV = "PCC_SELF_BACKEND_OBJECT_CACHE_DIR"
_OFF = ("0", "false", "no", "off", "disable", "disabled")
# Settings that cannot change the emitted bytes.
_UNKEYED_PREFIXES = (
    "PCC_WORKER_", "PCC_BOOTSTRAP_", "PCC_STAGE1_CHECKPOINT_",
    "PCC_SELF_BACKEND_OBJECT_CACHE", "PCC_PY_FRONTEND_IR_CACHE",
    "PCC_MODULE_OBJECT_CACHE",
    # scripts/pcc_perf.py's sampler and measurement home.
    "PCC_COMPILE_PROFILE_", "PCC_PERF_HOME",
    # The size and age limits of the caches.
    "PCC_COMPILER_CACHE_", "PCC_CACHE_TOTAL_",
    # How the test suite routes a compile, its CI jobs and its references.
    "PCC_TEST_COMPILER", "PCC_CI_", "PCC_MARKER_", "PCC_RESEARCH_", "PCC_CPP_", "PCC_CLANG_C_REFERENCE",
)
_UNKEYED = frozenset((
    "PCC_PY_FRONTEND_JOBS", "PCC_SELF_BACKEND_JOBS", "PCC_MACHO_LINK_JOBS",
    "PCC_PY_FRONTEND_WORKER_TIMING", "PCC_NO_AUTO_PCC1", "PCC_PACKAGE_SITE",
    "PCC_LOG", "PCC_LIBRARY_OBJECTS",
    # Host command paths and their diagnostic log do not select the
    # frontend worker. Its compiler identity is already in the key.
    "PCC_HOST_PYTHON", "PCC_HOST_PCC", "PCC_COMPAT_PYTHON", "PCC_FORBIDDEN_HOST_LOG",
    # What it changes is in the syntax tree of a module and so in the kernel.
    # module_export_cache, which keeps the trees, has it in its own key.
    "PCC_PROGRAM_READS_ANNOTATIONS", "PCC_PROGRAM_HAS_ENUM", "PCC_LAZY_MODULES",
    "PCC_ANNOTATIONS",
    # Whether a missing pcc1 is built before the tests.
    "PCC_TEST_NO_NATIVE_PROVISIONING",
    # The archive that the finished objects are linked with.
    "PCC_RUNTIME_ARCHIVE", "PCC_THREADED_RUNTIME_ARCHIVE",
    # Where the linker keeps what programs share.
    "PCC_LIBRARY_LINK_CACHE_DIR", "PCC_RUNTIME_LINK_CACHE_DIR",
    # Where checkouts share the modules of the runtime.
    "PCC_RUNTIME_STEP_CACHE_DIR",
    # The tools of a runtime build. A routed test compile names a false one.
    "PCC_RUNTIME_BUILD", "PCC_RUNTIME_CC", "PCC_RUNTIME_HIGH",
    # A failed worker prints its traceback as well.
    "PCC_DEBUG_WORKER_RERAISE",
    # Only tests read these.
    "PCC_ACQUIRE_TEST_PCC1", "PCC_BUILD_BACKEND", "PCC_CURRENT_PCC1", "PCC_DS4_ROOT",
    "PCC_GO_REFERENCE_CACHE", "PCC_JAVA_REFERENCE", "PCC_PCC1_THREADED_GC_STRESS_RUNS",
    "PCC_PLATFORM_TEST_COMPILER", "PCC_PPROXY_SOURCE", "PCC_PYTEST_AUTO_CLEAN", "PCC_REQUIRE_CURRENT_PCC1",
    "PCC_RUN_CPYTHON_REFERENCE", "PCC_SHARED_MANAGED_OBJECT",
))
# A setting with this value is read as if it were not set.
_DEFAULTS = {
    "PCC_IR_TO_OBJ_EMITTER": "pcc", "PCC_REFCOUNT_KIND": "atomic", "PCC_SELF_LINK": "pcc",
    "PCC_SELF_OBJ": "pcc", "PCC_WITH_THREADS": "1",
}
# Settings that the frontend reads and the backend does not. They can change the
# kernel, which is in the key of an object here. A cache that is asked before
# code generation (module_object_cache) has to keep them in its key.
_CARRIED_BY_KERNEL = frozenset(("PCC_SELF_LINK",))


def _keyed_settings(carried=frozenset()) -> list:
    """The settings that can change the output, without those in ``carried``."""
    rows = []
    for name in sorted(os.environ):
        if not name.startswith("PCC_") or name in _UNKEYED or name in carried:
            continue
        if any(name.startswith(prefix) for prefix in _UNKEYED_PREFIXES):
            continue
        value = str(os.environ.get(name, ""))
        if value and value == _DEFAULTS.get(name, ""):
            continue
        rows.append(name + "=" + value)
    return rows


def _identity() -> str:
    return str(os.environ.get(_IDENTITY_ENV, "") or "").strip()


def _directory() -> str:
    """The configured cache directory, or "" when the cache is off."""
    import sys as execution_runtime

    if execution_runtime.implementation.name != "cpython":
        # Host Stage1 workers only, until native workers are qualified.
        return ""
    enabled = str(os.environ.get(_ENABLED_ENV, "") or "").strip().lower()
    if not _identity() or enabled in _OFF:
        return ""
    directory = str(os.environ.get(_DIR_ENV, "") or "").strip()
    return os.path.expanduser(directory) if directory else ""


def cache_path(module, target: str, work_dir: str, index: int) -> str:
    """The cache file for MODULE's object, or "" when the cache is off."""
    directory = _directory()
    if not directory:
        return ""
    key = kernel_digest(_identity(), module, target, work_dir, index)
    return os.path.join(directory, "direct", key[:2], key + ".pco")


def kernel_digest(identity: str, module, target: str, work_dir: str, index: int) -> str:
    """Names the object that the emitter ``identity`` makes of MODULE."""
    from pcc.backend.self_backend_indexed_codec import encode_indexed_module_file

    encoded_path = os.path.join(work_dir, "module_" + str(index) + ".cache-key.pidx")
    try:
        encode_indexed_module_file(encoded_path, module)
        digest = hashlib.sha256()
        digest.update(_SCHEMA)
        digest.update(identity.encode("utf-8") + b"\0")
        digest.update(str(target).encode("utf-8") + b"\0")
        for row in _keyed_settings(_CARRIED_BY_KERNEL):
            digest.update(row.encode("utf-8") + b"\0")
        # The codec leaves these to the reader, who then addresses them through
        # the GOT. Only a module parsed from text has any.
        for name in sorted(module.local_external_symbols):
            digest.update(b"local external " + name.encode("utf-8", "surrogateescape") + b"\0")
        with open(encoded_path, "rb") as stream:
            while True:
                chunk = stream.read(1 << 20)
                if not chunk:
                    break
                digest.update(chunk)
    finally:
        if os.path.exists(encoded_path):
            os.unlink(encoded_path)
    return digest.hexdigest()


def read(path: str):
    """The cached object bytes, or None. A hit counts as a use of the object."""
    if not path:
        return None
    try:
        with open(path, "rb") as stream:
            data = stream.read()
    except OSError:
        return None
    from pcc.tools.compiler_cache_retention import record_successful_access

    record_successful_access(path)
    return data


def store(path: str, data: bytes) -> None:
    """Publish DATA at PATH atomically; a failed store only costs a miss."""
    if not path:
        return
    temporary = path + ".tmp." + str(os.getpid())
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(temporary, "wb") as stream:
            stream.write(data)
        os.replace(temporary, path)
    except OSError:
        if os.path.exists(temporary):
            os.unlink(temporary)


def maintain() -> None:
    """Hold the cache to its size limit; most calls find that it is not due."""
    directory = _directory()
    if not directory:
        return
    from pcc.tools.compiler_cache_retention import maintain_cache

    try:
        maintain_cache(directory, automatic=True)
    except (OSError, ValueError):
        # Another compile is changing the directory. The next one tries again.
        return
