"""Request hashing, source traversal and executable reuse for both PCC drivers.

This module belongs to the native self-compile closure. Keep its imports
independent of the Python frontend so a cache hit can start the program
without initializing the compiler.
"""

import os
import sys

from pcc.driver.paths import expanded_site_roots
from pcc.package.schema import NATIVE_EXTENSION_SUFFIXES


_PY_RUN_CACHE_VERSION = "pcc-py-run-cache-v54"
SCRIPT_RECEIPT = ".pcc-script-v1"


def script_image_is_published(path: str) -> bool:
    """Check the signed image's file identity without reading its contents."""
    import stat

    marker = os.path.join(os.path.dirname(path), SCRIPT_RECEIPT)
    try:
        image = os.lstat(path)
        receipt = os.lstat(marker)
        if (not stat.S_ISREG(image.st_mode) or image.st_nlink != 1 or image.st_size == 0
                or not stat.S_ISREG(receipt.st_mode) or receipt.st_nlink != 1
                or receipt.st_size > 1024 or not os.access(path, os.X_OK)):
            return False
        expected = os.path.basename(path) + "\n" + _file_identity(image)
        with open(marker, "rb") as stream:
            return stream.read(1025) == expected.encode("utf-8")
    except OSError:
        return False


class ScriptRunCache:
    """One script launch, from the cache lookup through exec.

    A directory is stable across replacement of the executable it contains.
    On POSIX lock that directory, close it on exec, and never inherit it in
    the launched program. A waiter rechecks the directory and the image
    *after* acquisition. Windows keeps its existing atomic publication and
    is excluded from directory-lock eviction.
    """

    def __init__(self, path):
        self.path = path
        self.hit = False
        self.pending = ""
        self._fd = -1

    def __enter__(self):
        if not self.path:
            return self
        directory = os.path.dirname(self.path)
        try:
            if not os.path.isdir(directory):
                os.makedirs(directory, mode=0o700, exist_ok=True)
            if sys.platform != "win32":
                import fcntl

                self._fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW)
                fcntl.flock(self._fd, fcntl.LOCK_EX)
                held = os.fstat(self._fd)
                current = os.lstat(directory)
                if held.st_ino != current.st_ino or held.st_dev != current.st_dev:
                    raise OSError("script cache entry changed during acquisition")
            managed = self._fd >= 0 and not os.environ.get("PCC_PY_RUN_CACHE_DIR")
            if os.path.lexists(self.path):
                if managed:
                    self.hit = script_image_is_published(self.path)
                else:
                    # Explicit roots have a one-file layout and no eviction receipt.
                    self.hit = (not os.path.islink(self.path) and os.path.isfile(self.path)
                                and os.stat(self.path).st_size > 0)
                if not self.hit:
                    raise OSError("unverified script cache entry")
                if managed:
                    import time

                    # Refresh the directory, never the signed image. Avoid
                    # writing metadata on each invocation of a hot script.
                    if time.time() - held.st_mtime >= 3600:
                        try:
                            os.utime(self._fd, None)
                        except (OSError, TypeError, NotImplementedError):
                            pass
            else:
                if managed and os.path.lexists(os.path.join(directory, SCRIPT_RECEIPT)):
                    raise OSError("incomplete script cache entry")
                staging = os.path.join(directory, ".tmp." + str(os.getpid()))
                os.mkdir(staging, 0o700)
                self.pending = os.path.join(staging, os.path.basename(self.path))
        except (ImportError, OSError):
            self._release()
            self.path = None
        except BaseException:
            self._release()
            raise
        return self

    def _release(self):
        if self._fd >= 0:
            os.close(self._fd)
            self._fd = -1

    def _discard(self):
        if self.pending:
            try:
                os.unlink(self.pending)
            except OSError:
                pass
            try:
                os.rmdir(os.path.dirname(self.pending))
            except OSError:
                pass
            self.pending = ""

    def publish(self):
        """On failure let the caller run the private image as a child."""
        try:
            os.replace(self.pending, self.path)
        except OSError:
            self._release()
            return False
        self._discard()
        if self._fd >= 0 and not os.environ.get("PCC_PY_RUN_CACHE_DIR"):
            marker = os.path.join(os.path.dirname(self.path), SCRIPT_RECEIPT)
            try:
                with open(marker, "x", encoding="utf-8") as stream:
                    stream.write(os.path.basename(self.path) + "\n" + _run_file_identity(self.path))
            except OSError:
                # Future launches and eviction both ignore an incomplete pair.
                pass
            # This entry is the newest one, and its directory is locked.
            from pcc.tools.compiler_cache_retention import limit_cache

            limit_cache("py-run-cache", os.path.dirname(os.path.dirname(self.path)))
        return True

    def __exit__(self, exc_type, exc_value, traceback):
        self._discard()
        self._release()


def publish_program_output(destination, image, *, executable):
    """Publish a complete image without rewriting a mapped executable in place."""
    import tempfile

    with tempfile.TemporaryDirectory(dir=os.path.dirname(os.path.abspath(destination))) as work:
        temporary = os.path.join(work, "output")
        with open(temporary, "wb") as stream:
            stream.write(image)
        if executable:
            os.chmod(temporary, 0o755)
        os.replace(temporary, destination)


def _is_object_link_input(argument):
    argument = str(argument)
    return (not argument.startswith(("-", "@"))
            and argument.lower().endswith((".o", ".obj")))


def _iter_py_sources_under(root: str):
    """Only Python inputs belong in a source-only build receipt."""
    return [path for path in _script_inputs_under(root, None) if path.endswith(".py")]


def _script_inputs_under(root: str, cycles):
    """Visit distinct package spellings and stop only at an active ancestor.

    A directory link can point outside the root or provide a second name
    for another package. Both names participate in import resolution. A
    back edge contributes its spelling and target to the script key even
    though walking its subtree again cannot discover any source.
    """
    root = os.path.abspath(root)
    if root.endswith(".py") and os.path.isfile(root):
        return [root]
    out = []
    ancestors = {}
    stack = [(root, "")]
    while stack:
        current, leaving = stack.pop()
        if leaving:
            del ancestors[leaving]
            continue
        try:
            state = os.stat(current)
            if state.st_ino:
                identity = str(state.st_dev) + ":" + str(state.st_ino)
            else:
                identity = "path:" + os.path.normcase(os.path.realpath(current))
            if identity in ancestors:
                if cycles is not None:
                    cycles.append(current + "\0" + ancestors[identity])
                continue
            ancestors[identity] = current
            stack.append(("", identity))
            with os.scandir(current) as entries:
                for entry in entries:
                    name = entry.name
                    # Names such as build and dist can be packages, even
                    # without __init__.py. Only prune hidden tool directories
                    # here. An explicit search root is always visited.
                    if name in (
                        ".git", ".hg", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".venv",
                    ):
                        continue
                    try:
                        directory = entry.is_dir()
                    except OSError:
                        directory = False
                    if directory:
                        stack.append((entry.path, ""))
                    # An installed package marker activates the ABI check.
                    # It must also run when a new, incompatible extension
                    # appears after a script was compiled and cached.
                    elif (
                        name.endswith(".py") or name == "pcc-package.json"
                        or name.lower().endswith(NATIVE_EXTENSION_SUFFIXES)
                    ):
                        out.append(entry.path)
        except OSError:
            continue
    out.sort()
    return out


def _run_file_identity(path: str) -> str:
    # One stat. Replacing a file can preserve the size and both write times.
    # The device/inode then change. An in-place rewrite also changes the
    # status time on POSIX, even if a build tool restores the original mtime.
    try:
        state = os.stat(path)
    except OSError:
        return "missing"
    return _file_identity(state)


def _file_identity(state) -> str:
    return (str(state.st_dev) + ":" + str(state.st_ino) + ":" + str(state.st_size)
            + ":" + str(state.st_mtime_ns) + ":" + str(state.st_ctime_ns))


def run_cache_identity(
    script, roots, compiler, runtime, python_library, ir_scaffold, backend,
    module_name="", gpu_backend=None, target_triple=None, link_args=(),
) -> str:
    """Hash the full request and the ordered, deduplicated input closure."""
    import hashlib

    if gpu_backend is None:
        gpu_backend = os.environ.get("PCC_GPU_BACKEND", "")
    # argv strings cannot contain a NUL. Encode the entire text once, including
    # non-ASCII module and linker names. A second per-character loop is costly
    # for native scripts and dropped all but the low byte of a character.
    request = (_PY_RUN_CACHE_VERSION, os.path.abspath(script), str(bool(python_library)),
               str(ir_scaffold or ""), str(backend or ""), sys.platform, module_name,
               str(gpu_backend or ""), str(target_triple or ""))
    digest = hashlib.sha256(("\0".join(request) + "\0").encode("utf-8"))
    for argument in link_args:
        digest.update(("link-arg\0" + str(argument) + "\0").encode("utf-8"))
        if _is_object_link_input(argument):
            # Object inputs can change while keeping both size and mtime.
            # A separate digest gives the binary argument a fixed boundary.
            digest.update((os.path.abspath(argument) + "\0").encode("utf-8"))
            try:
                content = hashlib.sha256()
                with open(argument, "rb") as stream:
                    chunk = stream.read(65536)
                    while chunk:
                        content.update(chunk)
                        chunk = stream.read(65536)
                digest.update(b"object\0" + content.digest())
            except OSError:
                digest.update(b"missing\0")
    # A run hit skips compilation entirely. Keep explicit pass selection and
    # debug info on the executable key even though passes run after the
    # frontend IR cache. The bootstrap and full drivers use this same key.
    link = str(os.environ.get("PCC_SELF_LINK", "") or "").strip().lower() or "pcc"
    passes = str(os.environ.get("PCC_PYTHON_IR_PASSES", "") or "").strip()
    debug = bool(str(os.environ.get("PCC_PY_DEBUG_INFO", "") or "").strip())
    digest.update((link + "\0" + passes + "\0" + str(debug) + "\0").encode("utf-8"))
    for path in (compiler, runtime):
        if path:
            path = os.path.abspath(path)
            digest.update((path + "\0" + _run_file_identity(path)).encode("utf-8"))
        digest.update(b"\0")
    seen = set()
    for root in expanded_site_roots(roots):
        digest.update(("root\0" + os.path.abspath(root) + "\0").encode("utf-8"))
        cycles = []
        sources = _script_inputs_under(root, cycles)
        for edge in sorted(cycles):
            digest.update(("cycle\0" + edge + "\0").encode("utf-8"))
        for path in sources:
            if path in seen:
                continue
            seen.add(path)
            digest.update(("file\0" + path + "\0" + _run_file_identity(path) + "\0").encode("utf-8"))
    return digest.hexdigest()
