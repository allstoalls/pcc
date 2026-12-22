"""Host check that a runtime build worker used only what its key covers.

The compiler identity of a build step is read from the import statements
(``pcc.driver.source_closure``). This guard observes the other side: the
modules a worker loaded and the source files it opened. Anything outside the
identity fails the build, because the object could then depend on a file
whose edits would not rebuild it.
"""

import os
import sys

_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR


class LoadGuard:
    """Files under the compiler package and the runtime tree, by real path."""

    def __init__(self, root: str, runtime_dir: str, output_dir: str, covered, module_inputs: dict):
        self.trees = tuple(os.path.realpath(path) + os.sep
                           for path in (os.path.join(root, "pcc"), runtime_dir))
        self.output = os.path.realpath(output_dir) + os.sep
        self.covered = {os.path.realpath(os.path.join(root, path)) for path in covered}
        self.module_inputs = module_inputs
        self.opened: set = set()
        if os.path.realpath(__file__) not in self.covered:
            raise ValueError("runtime build worker runs another compiler than " + root)
        sys.addaudithook(self._event)

    def _event(self, event: str, arguments: tuple) -> None:
        if event != "open" or type(arguments[0]) is not str:
            return
        path, mode, flags = arguments
        writes = any(letter in mode for letter in "wax+") if mode else bool((flags or 0) & _WRITE_FLAGS)
        if not writes:
            self.opened.add(path)

    def _source(self, path: str) -> str:
        """The real path of a file this guard judges, or ""."""
        path = os.path.realpath(path)
        if not path.startswith(self.trees) or path.startswith(self.output) or os.sep + "__pycache__" + os.sep in path:
            return ""
        return path

    def check(self, name: str) -> None:
        """Compare everything loaded and opened up to module ``name``."""
        used = {self._source(path) for path in list(self.opened)}
        for module in list(sys.modules.values()):
            path = getattr(module, "__file__", None)
            if path:
                used.add(self._source(path))
        used.discard("")
        self.opened.clear()
        extra = used - self.covered - {os.path.realpath(path) for path in self.module_inputs[name]}
        if extra:
            raise ValueError(
                "runtime module " + name + " used compiler files outside its build identity: "
                + ", ".join(sorted(extra)) + " (see RUNTIME_OUTSIDE in pcc/driver/bootstrap_cache_identity.py)"
            )


def guard_from_manifest(manifest: dict):
    """The guard a worker manifest asks for, or None without an identity."""
    covered = manifest.get("covered")
    if not covered:
        return None
    return LoadGuard(manifest["compiler_root"], manifest["runtime_dir"], manifest["output_dir"], covered,
                     {name: facts["inputs"] for name, facts in manifest["modules"].items()})
