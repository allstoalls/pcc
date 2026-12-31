"""Compiled runtime modules that all checkouts on this machine share.

A new worktree has no ``build_owned`` directory, so its first runtime build
compiled every module, although another checkout had compiled the same sources
with the same compiler. The step records (``runtime_step_records``) name
everything a step reads and no longer say where the checkout is. Their inputs
are therefore the key here, and equal inputs give the same outputs anywhere.

``<directory>/<2 digits>/<key>/<step>`` holds one step of one module: a line of
JSON with the inputs and the size and digest of each output, then the outputs.
A reader compares the inputs and the digests, so a damaged file is removed and
costs a compile. Only a build whose sources held still adds files.

The files live under ``~/.cache/pcc/runtime-steps``.
``PCC_RUNTIME_STEP_CACHE_DIR`` names another directory; ``0`` or ``off`` turns
sharing off. Under a memory guard, where a stage build or a measurement has to
compile everything, only a named directory is used.
``scripts/build_runtime_archive.py`` names it, PCC Tune turns it off.
"""

import hashlib
import json
import os

SCHEMA = "pcc.runtime-step-store.v1"
DIRECTORY_ENV = "PCC_RUNTIME_STEP_CACHE_DIR"
_OFF = ("0", "false", "no", "off")
# Where a memory guard publishes what its processes use.
_GUARD_ENV = "PCC_WORKER_TREE_STATE_PATH"
# A complete build is about 300 MB. The least recently used files go first.
_KEPT_BYTES = 6 * 1024 * 1024 * 1024


def _setting(name: str) -> str:
    return str(os.environ.get(name, "") or "").strip()


def default_directory() -> str:
    home = _setting("HOME")
    return os.path.join(home, ".cache", "pcc", "runtime-steps") if home else ""


def store_directory() -> str:
    """The shared directory, or "" when steps are not shared."""
    chosen = _setting(DIRECTORY_ENV)
    if chosen:
        return "" if chosen.lower() in _OFF else os.path.abspath(chosen)
    return "" if _setting(_GUARD_ENV) else default_directory()


def open_store():
    """The store the environment selects, or None."""
    directory = store_directory()
    return StepStore(directory) if directory else None


class StepStore:
    """Outputs of finished steps by their inputs."""

    def __init__(self, directory: str):
        self.directory = directory
        self.added = 0

    def _path(self, step: str, inputs: str) -> str:
        key = hashlib.sha256(inputs.encode("utf-8")).hexdigest()
        return os.path.join(self.directory, key[:2], key, step)

    def take(self, step: str, inputs: str) -> dict:
        """The outputs of a step with these inputs by file suffix, or {}."""
        path = self._path(step, inputs)
        try:
            with open(path, "rb") as stream:
                data = stream.read()
        except OSError:
            return {}
        outputs = _outputs(data, inputs)
        try:
            if outputs:
                # What was used last is removed last.
                os.utime(path)
            else:
                os.unlink(path)
        except OSError:
            pass
        return outputs

    def keep(self, step: str, inputs: str, outputs: dict) -> None:
        """Add a finished step. A store that cannot be written costs a compile."""
        path = self._path(step, inputs)
        if os.path.exists(path):
            return
        rows = [[suffix, len(outputs[suffix]), hashlib.sha256(outputs[suffix]).hexdigest()]
                for suffix in sorted(outputs)]
        header = json.dumps({"schema": SCHEMA, "inputs": inputs, "outputs": rows}, sort_keys=True)
        temporary = path + "." + str(os.getpid()) + ".tmp"
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(temporary, "wb") as stream:
                stream.write(header.encode("utf-8") + b"\n")
                for row in rows:
                    stream.write(outputs[row[0]])
            os.replace(temporary, path)
            self.added += 1
        except OSError:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def sweep(self) -> None:
        """Keep the directory within its size after a build that added to it."""
        if not self.added:
            return
        from pcc.frontends.python.module_object_cache import sweep

        try:
            sweep(self.directory, _KEPT_BYTES)
        except OSError:
            # Another build is adding or removing files.
            return


def _outputs(data: bytes, inputs: str) -> dict:
    """The outputs in a file of the store, or {} when it is not whole."""
    end = data.find(b"\n")
    if end < 0:
        return {}
    try:
        header = json.loads(data[:end].decode("utf-8"))
        if header["schema"] != SCHEMA or header["inputs"] != inputs:
            return {}
        outputs = {}
        at = end + 1
        for suffix, size, digest in header["outputs"]:
            contents = data[at:at + size]
            if hashlib.sha256(contents).hexdigest() != digest:
                return {}
            outputs[suffix] = contents
            at += size
    except (ValueError, KeyError, TypeError):
        return {}
    return outputs if at == len(data) else {}
