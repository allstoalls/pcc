"""Host-side identities for the bootstrap content-addressed compiler caches.

The frontend IR cache (``PCC_PY_FRONTEND_IR_CACHE_IDENTITY``) and the
self-backend object cache (``PCC_SELF_BACKEND_OBJECT_CACHE_IDENTITY``) only
activate when the invoking host supplies an identity namespace, because a
compiled stage binary cannot cheaply hash its own implementation sources.
Both ``scripts/bootstrap.py`` and the pytest bootstrap helper derive their
namespaces here so equivalent invocations share one cache.

Two questions have two answers here:

* ``bootstrap_source_sha256`` hashes the broad set that is recorded with a
  bootstrap stage: a stage compiles the compiler's sources as a program.
* ``frontend_ir_source_sha256`` and ``runtime_compiler_sha256`` hash the
  sources that can change what the compiler makes of a Python module: the
  modules it can load for that (``source_closure``). A C++ or Rust frontend
  edit is outside, a module that a code generator imports inside a function
  is inside. ``program_compiler_sha256`` is that question for a program's
  modules, whose own sources the cache keys bind.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import sys
import time
from pathlib import Path

from pcc.backend.self_backend_cache_identity import (
    MACHO_LINK_SOURCE_PATHS,
    self_backend_emitter_source_identity,
)
from pcc.driver import source_closure
from pcc.frontends.python.pipeline_targets import host_target_triple
from pcc.driver.source_closure import SourceTree, import_closure, loaded_modules

_SOURCE_SUFFIXES = (".py", ".c", ".h", ".sh")


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


# Subtrees left out of the broad set, because other keys bind them.  The
# per-module cache key already binds the module's own sources, its transitive
# imports, the compiler binary's sha256, the target and the options; this
# identity is only the surrounding namespace.  Hashing all 999 bootstrap
# sources into it meant an edit to a GUI window, a runtime C file, or a
# reporting tool invalidated every cached frontend IR module and forced a fully
# cold stage — which is what made ordinary development pay cold-build cost.
#
# `pcc/backend/self_backend_cache_identity.py` already draws this line for the
# object cache, and its docstring states the same reason.  Keep the two in
# agreement: something excluded here must still be bound by whichever key
# actually depends on it (runtime sources by the runtime archive and the link,
# backend sources by the object-cache identity).
_FRONTEND_IRRELEVANT_PREFIXES = (
    "pcc/gui",           # desktop app; never imported by the compiler pipeline
    "pcc/runtime",    # runtime C + pcc-Python ports: bound by the archive
                         # provenance and the link, not by frontend IR shape
    "pcc/dist",          # distributed oracles
    "pcc/gpu_gc",        # GPU GC oracles
    "pcc/kernel_ir",     # GPU kernel IR thread
    "pcc/tools",
    # The C toolchain.  `pcc/frontends/c/codegen` is the C code generator and
    # `pcc/frontends/c/evaluator` the C driver/evaluator; `pcc/frontends/python` imports
    # neither (verified: zero references), so neither can change the IR a
    # *Python* module compiles to.  If one of them changes, its own module's
    # per-module cache key changes and that module recompiles -- which is the
    # correct scope.  Before this line, editing the C driver invalidated every
    # cached frontend IR module and forced a fully cold stage.
    #
    # `pcc/frontends/c/parse` is deliberately NOT here: `parse/py_lift.py` and
    # `parse/py_parse.py` are the Python front door, not the C parser.
    "pcc/frontends/c/codegen",
    "pcc/frontends/c/evaluator",
)

# The Mach-O object/link surface consumes IR; it cannot change the IR a module
# compiles to.  `macho_linker_source_identity` already binds exactly these
# files for the link action, which is the key that does depend on them, so
# counting them here only forced a cold frontend after every assembler,
# object-writer or linker edit -- 170 runtime objects and every cached
# frontend IR module, measured at ~9.5 minutes per edit.  Reuse that tuple
# rather than restating it, so the two lists cannot drift apart.
_FRONTEND_IRRELEVANT_FILES = frozenset(MACHO_LINK_SOURCE_PATHS)


# Theorems about the runtime's collector and its threads, the models that they
# use and the translators that read its source. The compiler loads ``pcc.proof`` to
# check a loop's certificate, and that proof imports none of them. The second
# kernel in ``pcc.proof.paths`` is on its own as well.
_COLLECTOR_THEOREMS = (
    "pcc/proof/collector_", "pcc/proof/memory.py", "pcc/proof/extract", "pcc/proof/world_", "pcc/proof/order", "pcc/proof/rules_",
    "pcc/proof/paths/",
)


def _is_frontend_relevant(relative: str) -> bool:
    if relative in _FRONTEND_IRRELEVANT_FILES or relative.startswith(_COLLECTOR_THEOREMS):
        return False
    for prefix in _FRONTEND_IRRELEVANT_PREFIXES:
        if relative == prefix or relative.startswith(prefix + "/"):
            return False
    return True


def bootstrap_source_files(root: str | Path | None = None) -> tuple[Path, ...]:
    """The broad source set recorded with a bootstrap stage."""

    base = repo_root() if root is None else Path(root).resolve()
    roots = (base / "pcc", base / "scripts" / "bootstrap.py")
    files: list[Path] = []
    for entry in roots:
        if entry.is_file():
            files.append(entry)
            continue
        files.extend(
            path
            for path in entry.rglob("*")
            if path.is_file()
            and path.suffix in _SOURCE_SUFFIXES
            and _is_frontend_relevant(
                str(path.relative_to(base)).replace(os.sep, "/")
            )
        )
    return tuple(sorted(files, key=lambda path: str(path.relative_to(base))))


def bootstrap_source_sha256(root: str | Path | None = None) -> str:
    """Hash of the broad source set recorded with a bootstrap stage."""

    base = repo_root() if root is None else Path(root).resolve()
    digest = hashlib.sha256()
    for path in bootstrap_source_files(base):
        relative = str(path.relative_to(base)).encode("utf-8")
        digest.update(len(relative).to_bytes(8, "big"))
        digest.update(relative)
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


_PYTHON_FRONTEND = "pcc.frontends.python."
_COMMAND_LINE = "pcc.driver.cli_bootstrap"
_ENTRY = "pcc.__main__"
_RUNTIME_MAKEFILE = "pcc/runtime/Makefile"

# What the two steps of a runtime build call (owned_runtime_build).
_RUNTIME_ROOTS = (
    _PYTHON_FRONTEND + "owned_runtime_build",
    _PYTHON_FRONTEND + "pipeline",
    "pcc.ir.optimization.driver",
)
_RUNTIME_OBJECT_ROOTS = (_PYTHON_FRONTEND + "runtime_object_step",)
# The Makefile's route to the same objects.
_RUNTIME_ARCHIVE_ROOTS = _RUNTIME_ROOTS + _RUNTIME_OBJECT_ROOTS + ("pcc.tools.ir_to_obj",)

# Modules the frontend imports for programs that a runtime module is not.
# Every build worker compares what it loaded with the closure
# (runtime_build_guard), so a runtime module that starts to need one of these
# fails its build instead of producing an object its identity does not cover.
RUNTIME_OUTSIDE = (
    # The preloaded host worker re-enters the command line for a program build.
    _COMMAND_LINE,
    # Certificates for bounded integer loops of typed programs.
    "pcc.proof",
    # @gpu functions.
    "pcc.kernel_ir",
    "pcc.gpu_runtime",
    # The table of the compiler's own IR-builder classes, for self-hosting.
    "pcc.frontends.c.codegen.c_codegen",
    # What compiles of programs keep for the next compile. A runtime build has
    # records of its own (runtime_step_records).
    _PYTHON_FRONTEND + "compile_cache",
    _PYTHON_FRONTEND + "direct_object_cache",
    _PYTHON_FRONTEND + "kernel_objects",
    _PYTHON_FRONTEND + "module_export_cache",
    _PYTHON_FRONTEND + "module_object_cache",
    _PYTHON_FRONTEND + "source_answers",
    "pcc.tools.compiler_cache_retention",
)


def _command_line_modules(tree: SourceTree) -> tuple[list[str], list[str]]:
    """What a ``pcc --python-library --emit-llvm`` command runs besides its
    compiler: modules to follow, and files that count as text.

    The command line only turns arguments into options, which every cache key
    binds, so its other commands (packages, C, Rust, ...) are not followed.
    What it loads at start and its Python frontend entries are.
    """
    roots = set()
    for module in (_ENTRY, _COMMAND_LINE):
        loaded, deferred = loaded_modules(tree, module)
        roots.update(loaded)
        for name in deferred:
            if name.startswith(_PYTHON_FRONTEND):
                roots.add(name)
    roots.discard(_COMMAND_LINE)
    return sorted(roots), [tree.module_path(_ENTRY), tree.module_path(_COMMAND_LINE)]


def frontend_ir_source_files(tree: SourceTree) -> list[str]:
    """Sources that can change the IR of a Python module.

    All of ``pcc/stdlib`` is included: the frontend reads providers for facts
    about modules that the compiled module does not import.
    """
    roots, texts = _command_line_modules(tree)
    files = set(import_closure(tree, [_PYTHON_FRONTEND + "pipeline"] + roots, (_COMMAND_LINE,)))
    files.update(texts)
    for path in tree.every_module():
        if path.startswith("pcc/stdlib/"):
            files.add(path)
    if tree.has_file("scripts/bootstrap.py"):
        files.add("scripts/bootstrap.py")
    return sorted(files)


def frontend_ir_source_sha256(root: str | Path | None = None) -> str:
    """Frontend IR cache namespace: hash of the sources that shape the IR."""

    tree = SourceTree(repo_root() if root is None else Path(root).resolve())
    return tree.framed_sha256(frontend_ir_source_files(tree))


def runtime_compiler_files(tree: SourceTree, step: str = "", native: bool = False) -> list[str]:
    """Sources that can change a runtime module's IR or object.

    ``step`` "ir" and "object" name the steps of ``owned_runtime_build``; ""
    is everything behind an archive member, whichever route built it. The
    Makefile's rules run the command line. ``native`` adds the
    standard-library providers that a pcc-compiled compiler runs.
    """
    if step:
        roots = _RUNTIME_ROOTS if step == "ir" else _RUNTIME_OBJECT_ROOTS
        return import_closure(tree, roots, RUNTIME_OUTSIDE, native)
    # The module inventory, the pass list and the Makefile's own rules. The
    # steps take the first two as explicit inputs.
    if not tree.has_file(_RUNTIME_MAKEFILE):
        raise FileNotFoundError("compiler source tree has no " + _RUNTIME_MAKEFILE)
    commands, texts = _command_line_modules(tree)
    files = set(import_closure(tree, list(_RUNTIME_ARCHIVE_ROOTS) + commands, RUNTIME_OUTSIDE, native))
    files.update(texts)
    return sorted(files) + [_RUNTIME_MAKEFILE]


def runtime_compiler_sha256(root: str | Path | None = None) -> str:
    """Identity of the compiler behind a runtime archive member.

    It covers what pcc0 and pcc1 run, so both give one value for one tree.
    """

    tree = SourceTree(repo_root() if root is None else Path(root).resolve())
    return tree.framed_sha256(runtime_compiler_files(tree, "", True))


def program_compiler_files(tree: SourceTree) -> list[str]:
    """Sources that can change what the host compiler makes of a program's
    module: IR, object and what the compiles keep of them.

    Besides the archive's set it has the certificates of typed loops and the
    ``@gpu`` lowering. It leaves out the library's own modules, except those
    that the compiler imports: a kept object names the sources it was made
    from.
    """
    commands, texts = _command_line_modules(tree)
    files = set(import_closure(tree, list(_RUNTIME_ARCHIVE_ROOTS) + commands, (_COMMAND_LINE,)))
    files.update(texts)
    return sorted(files)


def program_compiler_sha256(root: str | Path | None = None) -> str:
    """Identity of the host compiler behind a program's kept objects."""
    tree = SourceTree(repo_root() if root is None else Path(root).resolve())
    return tree.framed_sha256(program_compiler_files(tree))


_IDENTITY_RECORD_SCHEMA = "pcc.runtime-compiler-identity.v1"
_IDENTITY_RECORD_DIRECTORY = "pcc/runtime/build_owned"
# A file written while its timestamp still equals an earlier write's would keep
# its state. Only trust states that were already this old when they were read.
_SETTLED_NS = 2_000_000_000


def _scanner_files() -> list[str]:
    """The files that decide what the scan answers for given sources."""
    if sys.implementation.name == "cpython":
        return [str(Path(__file__).resolve()), str(Path(source_closure.__file__).resolve())]
    launched = str(sys.executable or "")
    if launched and not os.path.dirname(launched):
        launched = str(shutil.which(launched) or "")
    return [launched] if launched else []


def _state_text(state) -> str:
    return ",".join([str(value) for value in state])


def _identity_record_header() -> str:
    files = _scanner_files()
    if not files:
        return ""
    fields = [_IDENTITY_RECORD_SCHEMA, sys.implementation.name]
    for path in files:
        fields.append(path)
        fields.append(_state_text(source_closure._file_state(path)))
    return "\t".join(fields)


def _recorded_identity(tree: SourceTree, path: str, header: str) -> str:
    """The recorded identity while nothing it was computed from changed."""
    with open(path, encoding="utf-8") as stream:
        lines = stream.read().split("\n")
    if len(lines) < 4 or lines[0] != header or lines[-1] != "end":
        return ""
    value = lines[1]
    if len(value) != 64 or value.strip("0123456789abcdef"):
        return ""
    for line in lines[2:-1]:
        kind, state, relative = line.split("\t")
        if kind not in ("d", "f"):
            return ""
        fields = tuple([int(field) for field in state.split(",")]) if state else ()
        if not tree.still_observes(kind, relative, fields):
            return ""
    return value


def _record_identity(tree: SourceTree, path: str, header: str, value: str, started: int) -> None:
    lines = [header, value]
    for kind, relative, state in tree.observed():
        if state and max(state[2], state[3]) > started - _SETTLED_NS:
            return
        lines.append(kind + "\t" + _state_text(state) + "\t" + relative)
    lines.append("end")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = path + "." + str(os.getpid()) + ".tmp"
    with open(temporary, "w", encoding="utf-8") as stream:
        stream.write("\n".join(lines))
    os.replace(temporary, path)


def current_runtime_compiler_sha256(root: str | Path | None = None, record_directory: str = "") -> str:
    """``runtime_compiler_sha256`` without reading unchanged sources again.

    Every compile in a checkout asks whether the runtime archive is still this
    compiler's. The answer depends on some 520 files and the directories that
    name them, so it is recorded beside the archives with the inode, size and
    write and change times of each. An edit, a new or removed module, another
    compiler or an unreadable record computes it again. Without the archive
    directory, as in an installed tree, the record goes into
    ``record_directory``, a cache of the user; "" writes nothing.
    """
    return _current_identity(root, record_directory, "compiler-identity-", _runtime_identity_files)


def current_program_compiler_sha256(root: str | Path | None = None, record_directory: str = "") -> str:
    """``program_compiler_sha256``, recorded like the runtime's identity."""
    return _current_identity(root, record_directory, "program-compiler-identity-", program_compiler_files)


def _runtime_identity_files(tree: SourceTree) -> list[str]:
    return runtime_compiler_files(tree, "", True)


def _current_identity(root, record_directory: str, prefix: str, files_of) -> str:
    directory = Path(repo_root() if root is None else root).resolve()
    record = os.path.join(str(directory), *_IDENTITY_RECORD_DIRECTORY.split("/"))
    name = prefix + sys.implementation.name
    if not os.path.isdir(record):
        if not record_directory:
            tree = SourceTree(directory)
            return tree.framed_sha256(files_of(tree))
        record = record_directory
        # Several trees may share it.
        name += "-" + hashlib.sha256(str(directory).encode("utf-8", "surrogateescape")).hexdigest()[:16]
    record = os.path.join(record, name + ".txt")
    header = ""
    try:
        header = _identity_record_header()
        known = _recorded_identity(SourceTree(directory), record, header) if header else ""
        if known:
            return known
    except (OSError, ValueError):
        pass
    started = int(time.time()) * 1_000_000_000
    tree = SourceTree(directory)
    value = tree.framed_sha256(files_of(tree))
    if header:
        try:
            _record_identity(tree, record, header, value, started)
        except OSError:
            pass
    return value


# What a codegen worker calls to turn an indexed module into a Darwin arm64
# object (pipeline_frontend_worker_execution), and the codec behind its key.
_DARWIN_ARM64_EMITTER_ROOTS = (
    "pcc.backend.self_backend_aarch64_darwin",
    "pcc.backend.native_object",
    "pcc.backend.self_backend_indexed_codec",
)


def darwin_arm64_emitter_files(tree: SourceTree) -> list[str]:
    """Sources that can change the object of an indexed Darwin arm64 module."""
    return import_closure(tree, _DARWIN_ARM64_EMITTER_ROOTS)


def current_darwin_arm64_emitter_sha256(root: str | Path | None = None, record_directory: str = "") -> str:
    """The digest of ``darwin_arm64_emitter_files``, recorded like the others."""
    return _current_identity(root, record_directory, "darwin-arm64-emitter-identity-", darwin_arm64_emitter_files)


def bootstrap_object_cache_identity(root: str | Path | None = None, host: str = "") -> str:
    """Self-backend object cache namespace: the sources behind an object.

    Only a Darwin arm64 host reuses worker objects by this identity
    (direct_object_cache), so there it covers what that emitter can load: an
    edit of the x86-64, ELF or PE backend leaves those objects valid. The
    cache of the IR text route hashes every emitter into its own keys.
    """
    base = repo_root() if root is None else Path(root).resolve()
    if (host or host_target_triple()) != "arm64-apple-darwin":
        return self_backend_emitter_source_identity(base)
    tree = SourceTree(base)
    return tree.framed_sha256(darwin_arm64_emitter_files(tree))


def main() -> int:
    """Print the two cache namespaces, one per line, for shell consumption.

    Line 1: ``PCC_PY_FRONTEND_IR_CACHE_IDENTITY`` value.
    Line 2: ``PCC_SELF_BACKEND_OBJECT_CACHE_IDENTITY`` value.
    """

    print(frontend_ir_source_sha256())
    print(bootstrap_object_cache_identity())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
