"""Which runtime modules an owned runtime build has to compile again.

A runtime build has two steps for each module: source to optimized IR, and
optimized IR to object. A finished step leaves a record beside its outputs
with everything the step read and the hashes of what it wrote. The next
build into the same directory compares the record with the inputs it would
use now, and runs the step only when something differs.

IR step inputs: the module's source and its name (``__file__`` is in the
IR), the files the module imports at compile time, the compiler sources that
can reach the step, the program that runs them, the target, the passes, the
build configuration and the ``PCC_*`` environment.

The name of a module of the compiler's own runtime is its place in the source
tree. Nothing else in the inputs says where the checkout is, so checkouts
share their finished steps (``runtime_step_store``). A runtime elsewhere, such
as a test's copy, keeps its path as the name and shares nothing.

Object step inputs: the optimized IR, the two facts about the other modules
that the step uses (the image-local names this module declares, the small
functions it can import), the compiler sources that can reach that step, and
the same surroundings.

A rebuild is always safe and a wrong reuse never is, so every doubt counts
as a difference: a missing or malformed record, an output whose bytes
changed, an environment name nobody reviewed. A step's record is removed
before its outputs are, and written only after the workers have finished and
every input file is still the one that was hashed. An interrupted or failed
build therefore leaves modules without a record, never a record for old
bytes.
"""

import hashlib
import json
import os
import sys

from pcc.driver.source_closure import SourceTree, runtime_module_imports
from pcc.frontends.python.runtime_object_step import (
    declared_image_local_globals,
    defers_outlining,
    imports_cross_module_definitions,
    read_ir,
)

SCHEMA = "pcc.runtime-step.v2"
_RECORD_SUFFIX = ".step.json"
# Files of each step, by module name. The first is the step's result.
_OUTPUTS = {"ir": (".opt.ll",), "object": (".o", ".ll")}

# Environment that cannot change a runtime module's IR or object. Every other
# PCC_* name is an input. Three groups: who may build and how many workers
# run (pytest-xdist sets the outer width); where results are looked up (the
# lookups have keys of their own); and the program-build output modes that the
# IR step clears (owned_runtime_build).
_IGNORED_ENVIRONMENT = frozenset({
    "PCC_NO_AUTO_PCC1", "PCC_RUNTIME_BUILD_JOBS", "PCC_PY_FRONTEND_JOBS", "PCC_SELF_BACKEND_JOBS",
    "PCC_OUTER_PARALLELISM",
    "PCC_RUNTIME_ARCHIVE", "PCC_THREADED_RUNTIME_ARCHIVE", "PCC_RUNTIME_DIR",
    "PCC_PY_FRONTEND_IR_CACHE", "PCC_PY_FRONTEND_IR_CACHE_DIR", "PCC_PY_FRONTEND_IR_CACHE_IDENTITY",
    "PCC_SELF_BACKEND_OBJECT_CACHE", "PCC_SELF_BACKEND_OBJECT_CACHE_DIR",
    "PCC_SELF_BACKEND_OBJECT_CACHE_IDENTITY", "PCC_RUNTIME_STEP_CACHE_DIR",
})
_IGNORED_ENVIRONMENT_PREFIXES = (
    "PCC_TEST_", "PCC_WORKER_", "PCC_COMPILER_CACHE_",
    "PCC_STAGE1_CHECKPOINT_", "PCC_STAGE2_CHECKPOINT_",
)


def _file_sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        while True:
            block = stream.read(1048576)
            if not block:
                return digest.hexdigest()
            digest.update(block)


def _file_bytes(path: str) -> bytes:
    with open(path, "rb") as stream:
        return stream.read()


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True)


def step_environment(output_modes=()) -> dict:
    """The environment a step may depend on."""
    names = {}
    for name in sorted(os.environ):
        if name == "PYTHONOPTIMIZE":
            names[name] = os.environ[name]
        if not name.startswith("PCC_") or name in _IGNORED_ENVIRONMENT or name in output_modes:
            continue
        if name.startswith(_IGNORED_ENVIRONMENT_PREFIXES):
            continue
        names[name] = os.environ[name]
    return names


def step_program(worker_prefix: list[str]) -> dict:
    """What executes the compiler sources: this Python, or a native pcc."""
    if len(worker_prefix) > 1:
        return {"implementation": sys.implementation.name, "version": sys.version}
    return {"implementation": "pcc", "sha256": _file_sha256(worker_prefix[0])}


def discard_step_records(output_dir: str) -> None:
    """Forget every finished step in ``output_dir``."""
    for name in os.listdir(output_dir):
        if name.endswith(_RECORD_SUFFIX):
            os.remove(os.path.join(output_dir, name))


def _runs_other_sources(compiler_root: str, worker_prefix: list[str]) -> bool:
    """Whether host workers run a compiler that ``compiler_root`` is not.

    PCC_SOURCE_ROOT can name another checkout. A key made from its sources
    says nothing about the package this process and its workers run.
    """
    if len(worker_prefix) == 1:
        return False
    package = os.path.realpath(os.path.join(compiler_root, "pcc"))
    running = os.path.realpath(__file__)
    for _level in range(3):
        running = os.path.dirname(running)
    return running != package


class RuntimeSteps:
    """The step records of one archive's build directory."""

    def __init__(self, runtime_dir: str, names: list[str], target: str, output_dir: str,
                 passes: str, config: dict, compiler_root: str, worker_prefix: list[str],
                 output_modes=(), store=None):
        from pcc.driver.bootstrap_cache_identity import runtime_compiler_files

        self.names = names
        self.output_dir = output_dir
        self.runtime_dir = runtime_dir
        self.compiler_root = compiler_root
        self.compiler = SourceTree(compiler_root)
        self.sources = SourceTree(compiler_root, runtime_dir)
        program = step_program(worker_prefix)
        native = program["implementation"] == "pcc"
        self.covered = {step: runtime_compiler_files(self.compiler, step, native) for step in _OUTPUTS}
        self.common = {
            "schema": SCHEMA, "target": target, "config": config, "program": program,
            "environment": step_environment(output_modes),
        }
        self.identities = {step: self.compiler.framed_sha256(self.covered[step]) for step in _OUTPUTS}
        self.reuse = not _runs_other_sources(compiler_root, worker_prefix)
        self.own_runtime = (os.path.realpath(runtime_dir)
                            == os.path.realpath(os.path.join(compiler_root, "pcc", "runtime")))
        self.store = store if self.reuse and self.own_runtime else None
        self.passes = passes
        self.facts: dict = {}
        self.inputs: dict = {"ir": {}, "object": {}}
        for name in names:
            self._add_module(name)

    def _add_module(self, name: str) -> None:
        relative = "pcc/runtime/py/" + name + ".py"
        if not self.sources.has_file(relative):
            raise ValueError("runtime module has no source: " + self.sources.file_path(relative))
        source = os.path.join(self.runtime_dir, "py", name + ".py")
        imports = runtime_module_imports(self.sources, name, self.covered["ir"])
        importing = imports_cross_module_definitions(name, self.sources.read(relative).decode("utf-8"))
        self.facts[name] = {
            "inputs": [os.path.abspath(source)] + [os.path.abspath(self.sources.file_path(path)) for path in imports],
            "imports_definitions": importing,
            "defers_outlining": defers_outlining(importing, self.common["target"], self.passes),
        }
        inputs = dict(self.common)
        inputs.update({
            "step": "ir", "module": name, "compiler": self.identities["ir"], "passes": self.passes,
            "source": relative if self.own_runtime else os.path.abspath(source),
            "source_sha256": self.sources.sha256(relative),
            "imports": {path: self.sources.sha256(path) for path in imports},
        })
        if self.common["config"].get("gc_stress_every", 0):
            # The instrumented source is compiled from the output directory.
            inputs["output_dir"] = os.path.abspath(self.output_dir)
        self.inputs["ir"][name] = inputs

    def path(self, name: str, suffix: str) -> str:
        return os.path.join(self.output_dir, name + suffix)

    def _record_path(self, step: str, name: str) -> str:
        return self.path(name, "." + step + _RECORD_SUFFIX)

    def _is_current(self, step: str, name: str) -> bool:
        try:
            with open(self._record_path(step, name), encoding="utf-8") as stream:
                record = json.loads(stream.read())
            if type(record) is not dict or _canonical(record.get("inputs")) != _canonical(self.inputs[step][name]):
                return False
            outputs = record.get("outputs")
            for suffix in _OUTPUTS[step]:
                if outputs[suffix] != _file_sha256(self.path(name, suffix)):
                    return False
        except (OSError, ValueError, KeyError, TypeError):
            return False
        return True

    def stale(self, step: str) -> list[str]:
        """Modules whose ``step`` must run here. Their old results are removed."""
        names = [name for name in self.names if not self.reuse or not self._is_current(step, name)]
        for name in names:
            self.discard(step, name)
        if self.store is None:
            return names
        return [name for name in names if not self._take_shared(step, name)]

    def _take_shared(self, step: str, name: str) -> bool:
        """Copy a step that another checkout finished with the same inputs."""
        outputs = self.store.take(step, _canonical(self.inputs[step][name]))
        if sorted(outputs) != sorted(_OUTPUTS[step]):
            return False
        for suffix in _OUTPUTS[step]:
            with open(self.path(name, suffix), "wb") as stream:
                stream.write(outputs[suffix])
        self._write_record(step, name, outputs)
        return True

    def _write_record(self, step: str, name: str, outputs: dict) -> None:
        record = {
            "inputs": self.inputs[step][name],
            "outputs": {suffix: hashlib.sha256(outputs[suffix]).hexdigest() for suffix in _OUTPUTS[step]},
        }
        path = self._record_path(step, name)
        with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as stream:
            stream.write(_canonical(record))
        os.replace(path + ".tmp", path)

    def discard(self, step: str, name: str) -> None:
        for path in [self._record_path(step, name)] + [self.path(name, suffix) for suffix in _OUTPUTS[step]]:
            if os.path.exists(path):
                os.remove(path)

    def finish(self, step: str, names: list[str]) -> None:
        """Record finished steps, once their inputs are known to have held still."""
        changed = self.compiler.changed_files() + self.sources.changed_files()
        if changed:
            raise ValueError("sources changed during the runtime build, run it again: " + ", ".join(sorted(set(changed))))
        if not self.reuse:
            return
        for name in names:
            outputs = {suffix: _file_bytes(self.path(name, suffix)) for suffix in _OUTPUTS[step]}
            self._write_record(step, name, outputs)
            if self.store is not None:
                self.store.keep(step, _canonical(self.inputs[step][name]), outputs)

    def set_archive_facts(self, ir_texts: dict, image_local, inline_table) -> None:
        """Derive the object inputs from every module's optimized IR."""
        from pcc.frontends.python.runtime_cross_module_inline import imported_definitions

        for name in self.names:
            text = ir_texts[name]
            facts = self.facts[name]
            imported = []
            if inline_table and facts["imports_definitions"]:
                imported = [[target, inline_table[target]] for target in imported_definitions(text, inline_table, name)]
            inputs = dict(self.common)
            inputs.update({
                "step": "object", "module": name, "compiler": self.identities["object"],
                "ir_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                "imports_definitions": facts["imports_definitions"],
                "defers_outlining": facts["defers_outlining"],
                "imported": hashlib.sha256(_canonical(imported).encode("utf-8")).hexdigest(),
                "image_local": sorted(declared_image_local_globals(text, imported, image_local)),
            })
            self.inputs["object"][name] = inputs

    def ir_text(self, name: str) -> str:
        return read_ir(self.path(name, ".opt.ll"))

    def worker_facts(self, step: str) -> dict:
        """What a worker manifest says about the compiler and the modules."""
        covered = self.covered[step] if self.reuse else []
        return {"compiler_root": self.compiler_root, "covered": covered, "modules": self.facts}
