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
  is inside.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from pcc.backend.self_backend_cache_identity import (
    MACHO_LINK_SOURCE_PATHS,
    self_backend_emitter_source_identity,
)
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
# check a loop's certificate, and that proof imports none of them.
_COLLECTOR_THEOREMS = (
    "pcc/proof/collector_", "pcc/proof/memory.py", "pcc/proof/extract", "pcc/proof/world_", "pcc/proof/order", "pcc/proof/rules_",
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


def bootstrap_object_cache_identity(root: str | Path | None = None) -> str:
    """Self-backend object cache namespace: emitter source identity."""

    return self_backend_emitter_source_identity(
        repo_root() if root is None else root
    )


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
