"""Keep the object of every compiled module, so an edit compiles one module.

A program that imports ``argparse``, ``json`` and ``dataclasses`` has about
thirty modules. An edit to the program changes one of them, and the codegen
workers of the others made the same objects again. The coordinator now asks
here first and starts workers only for what is missing.

An object is reused when everything its worker would read is the same:

* the compiler (its sources on CPython, its executable when compiled), the
  target and the ``PCC_`` settings;
* the module's source and its lifted AST, with the place of a library module
  in the installation left out (``codegen.library_files``);
* the modules it imports, and the exports of the modules it reads. The worker
  reports that selection: it follows from the imports and from the exports it
  covers, so equal ones select the same modules again;
* what else code generation asked the file system and the rest of the
  program (``module_inputs``).

Nothing else of the program matters, so programs share the objects of the
library modules they import. Only the entry module, which starts and ends
every other module, is compiled for one list of modules.

The files live under ``~/.cache/pcc/module-objects``, one directory per
module and settings with one file per set of exports.
``PCC_MODULE_OBJECT_CACHE_DIR`` names another directory; ``0`` or ``off``
turns the cache off. Under a memory guard, where a stage build or a
measurement has to compile everything, only a named directory is used. A
cache that cannot be read or written only costs a compile. The library modules that come compiled with an installation are
asked for after the directory (``library_objects``).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import time

from pcc.frontends.python.codegen.library_files import (
    LIBRARY, WHEEL, library_path, portable_file, portable_files,
)
from pcc.frontends.python.module_inputs import provides_module

_SCHEMA = "pcc.module-object.v2"
DIRECTORY_ENV = "PCC_MODULE_OBJECT_CACHE_DIR"
_OFF = ("0", "false", "no", "off")
_ON = ("1", "true", "yes", "on")
# The newest objects of one module and settings, one per set of exports.
_KEPT_VARIANTS = 8
_KEPT_BYTES = 512 * 1024 * 1024
# Another limit for the directory. A build of the library keeps all it makes.
BYTES_ENV = "PCC_MODULE_OBJECT_CACHE_BYTES"
_SWEEP_SECONDS = 300
_SWEPT = "swept"
_SUFFIX = ".pcm"
# Settings that ask a worker for more than its object, or that name a build
# whose owner decides what is compiled.
_REFUSED_WHEN_ON = (
    "PCC_DIRECT_INDEXED_KERNEL_VALIDATE", "PCC_TEXT_INDEXED_KERNEL_EMIT",
    "PCC_DIRECT_INDEXED_SIDECAR", "PCC_PY_FRONTEND_WORKER_TIMING",
    "PCC_PROFILE_WORKER_CPU_PC", "PCC_PROFILE_WORKER_GC",
)
_REFUSED_WHEN_SET = (
    "PCC_SELF_BACKEND_OBJECT_CACHE_IDENTITY", "PCC_DEBUG_SELF_IR_DUMP_DIR", "PCC_STAGE1_CHECKPOINT_DIR",
    "PCC_STAGE2_CHECKPOINT_DIR", "PCC_DEFER_FRONTEND_CODEGEN_PLAN",
    "PCC_PYTHON_IR_PASS_TELEMETRY_PATH", "PCC_HOIST_PROFILE_PATH",
    "PCC_CODE_PROFILE", "PCC_COMPILE_PROGRESS_FILE", "PCC_STMT_PROGRESS_FILE",
)
# Where a memory guard publishes what its processes use.
_GUARD_ENV = "PCC_WORKER_TREE_STATE_PATH"


def _setting(name: str) -> str:
    return str(os.environ.get(name, "") or "").strip()


def cache_directory() -> str:
    """The cache directory, or "" when objects are not kept."""
    chosen = _setting(DIRECTORY_ENV)
    if chosen.lower() in _OFF or _setting("PCC_SELF_BACKEND_OBJECT_CACHE").lower() in _OFF:
        return ""
    if _setting("PCC_DIRECT_INDEXED_KERNEL_EMIT").lower() not in _ON:
        return ""
    for name in _REFUSED_WHEN_ON:
        if _setting(name).lower() in _ON:
            return ""
    for name in _REFUSED_WHEN_SET:
        if _setting(name):
            return ""
    if chosen:
        return os.path.abspath(chosen)
    if _setting(_GUARD_ENV):
        return ""
    home = _setting("HOME")
    return os.path.join(home, ".cache", "pcc", "module-objects") if home else ""


def _bytes_digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _digest(text: str) -> str:
    return _bytes_digest(text.encode("utf-8", "surrogateescape"))


def _file_digest(path: str) -> str:
    """The digest of a file's bytes, or "absent"."""
    try:
        with open(path, "rb") as stream:
            return _bytes_digest(stream.read())
    except OSError:
        return "absent"


def portable_digest(path: str, root: str) -> str:
    """The digest of a file that names a library source by its place, without
    the installation's part of it."""
    if not root:
        return _file_digest(path)
    try:
        with open(path, "rb") as stream:
            return _bytes_digest(portable(stream.read(), root))
    except OSError:
        return "absent"


def portable(data: bytes, root: str) -> bytes:
    """``data``, which is JSON, with LIBRARY for the library's directory."""
    return data.replace(json.dumps(root)[1:-1].encode("utf-8"), LIBRARY.encode("ascii"))


def installed(data: bytes, root: str) -> bytes:
    """The opposite of ``portable``."""
    return data.replace(LIBRARY.encode("ascii"), json.dumps(root)[1:-1].encode("utf-8"))


def _compiler_checksum(directory: str) -> str:
    """The host compiler's sources, or "" when they cannot be named."""
    from pcc.tools.runtime_archive_provenance import program_codegen_checksum

    return program_codegen_checksum(directory)


def _shared_identity(checksum: str) -> str:
    """The compiler on CPython; its objects are what a release carries."""
    return "cpython\t" + str(sys.version_info[0]) + "." + str(sys.version_info[1]) + "\t" + checksum


def _compiler_identity(executable: str, directory: str) -> str:
    """Names the compiler the workers run, or "" when it cannot be named."""
    if sys.implementation.name == "cpython":
        checksum = _compiler_checksum(directory)
        return _shared_identity(checksum) if checksum else ""
    path = os.path.realpath(executable)
    state = os.stat(path)
    return "\t".join([
        "native", path, str(state.st_ino), str(state.st_size),
        str(state.st_mtime_ns), str(state.st_ctime_ns),
    ])


class ProgramObjects:
    """The kept objects of one program's modules."""

    def __init__(self, directory: str, common: str, src_paths, module_names,
                 sibling_inits, ast_dir: str, entry_module: str, exports, library=None,
                 library_common: str = ""):
        self._directory = directory
        self._common = common
        self._library = library
        self._library_common = library_common
        self._src_paths = src_paths
        self._roots, self._places = portable_files(src_paths)
        self._module_names = [str(name) for name in module_names]
        self._sibling_inits = [str(name) for name in sibling_inits]
        self._program = _digest("\n".join(self._module_names) + "\n\n" + "\n".join(self._sibling_inits))
        # Entry code also depends on which of the same-named sibling files
        # are the owned startup providers. Keep this separate from imported
        # module cache identity: the latter does not start the program.
        from pcc.frontends.python.codegen.module_lifecycle_lowering import owned_program_start_calls

        start_calls = owned_program_start_calls(src_paths, self._module_names)
        # The entry names the library's files for the modules that use them.
        self._entry_program = _digest("\n".join([
            self._program, json.dumps(start_calls) if start_calls else "",
            "\n".join(self._roots), "\n".join(self._places),
        ]))
        self._ast_dir = ast_dir
        self._entry_module = entry_module
        self._rows = exports[0]
        self._exports = exports[1]
        self._derived_classes = exports[2]
        self._surface = exports[3]
        self._surface_readers = exports[4]
        self._dependencies = exports[5]
        self._references: dict = {}
        self._decoded: dict = {}
        # Answers shared by the modules of this compile.
        self._answers: dict = {}
        self._variants: dict = {}
        self._stored = 0
        # Objects that a worker found by the backend's input (kernel_objects).
        self.kernel_hits = 0

    def offer_kernels(self, artifact_directory: str) -> None:
        """Let the workers look for objects by what the backend reads."""
        from pcc.frontends.python.kernel_objects import offer

        offer(artifact_directory, self._directory)

    def _library_source(self, index: int) -> str:
        """``<pcc>/json/decoder.py`` for a module of the library, else "". Its
        object refers to the file's name; the entry's object has it."""
        if not self._roots[index] or self._module_names[index] == self._entry_module:
            return ""
        return self._places[index]

    def _variants_directory(self, index: int, common: str = "") -> str:
        """The directory of this module's objects."""
        common = common or self._common
        known = self._variants.get((index, common))
        if known is not None:
            return known
        name = self._module_names[index]
        source = os.path.abspath(str(self._src_paths[index]))
        place = self._library_source(index)
        key = _digest("\n".join([
            common, name, place or source,
            "entry " + self._entry_program if name == self._entry_module else "import",
            _file_digest(source),
            portable_digest(
                os.path.join(self._ast_dir, "module_" + str(index) + ".json"),
                self._roots[index] if place else ""),
            self._own_derived_classes(name),
            "\t".join(self._dependencies.get(name, ())),
            self._surface if name in self._surface_readers else "",
        ]))
        result = os.path.join(self._directory, key[:2], key)
        self._variants[(index, common)] = result
        return result

    def _module_exports(self, module_name: str) -> dict:
        from pcc.frontends.python.pipeline_exports import indexed_row_exports

        exports = self._decoded.get(module_name)
        if exports is None:
            exports = indexed_row_exports(self._rows.get(module_name, ""))
            self._decoded[module_name] = exports
        return exports

    def _own_derived_classes(self, module_name: str) -> str:
        """The derived classes that inference looks at in this module."""
        from pcc.frontends.python.pipeline_exports import own_derived_classes

        row = self._rows.get(module_name, "")
        for class_name in self._derived_classes:
            if json.dumps(class_name) in row:
                return str(own_derived_classes(self._module_exports(module_name), self._derived_classes))
        return "{}"

    def _answer(self, kind: str, name: str) -> str:
        """The present state of one input, as an object's header records it."""
        if kind == "module":
            return self._exports.get(name, "")
        known = self._answers.get(kind + name)
        if known is None:
            if kind == "file":
                path = library_path(name)
                known = _file_digest(path) if path else ""
            elif kind == "program":
                known = "yes" if name in self._module_names else "no"
            elif kind == "inits":
                known = "yes" if name in self._sibling_inits else "no"
            elif kind == "program below":
                known = "yes" if provides_module(self._module_names, name) else "no"
            elif kind == "inits below":
                known = "yes" if provides_module(self._sibling_inits, name) else "no"
            elif kind == "object":
                owner, _colon, function_name = name.partition(":")
                known = "yes" if self._needs_object(owner, function_name) else "no"
            else:
                from pcc.frontends.python.pipeline_packages import resolve_pcc_native_extension_path

                known = "missing" if resolve_pcc_native_extension_path(name) is None else ""
            self._answers[kind + name] = known
        return known

    def _module_references(self, name: str) -> list:
        """The program's modules that a reader of a module's exports follows."""
        from pcc.frontends.python.pipeline_exports import indexed_row_references

        known = self._references.get(name)
        if known is None:
            row = self._rows.get(name, "")
            # A name in the row is a whole JSON string.
            strings = set(row.split('"'))
            known = [other for other in self._module_names if other in strings or not other.isascii()]
            if known:
                known = indexed_row_references(row, set(known))
            self._references[name] = known
        return known

    def _needs_object(self, module_name: str, function_name: str) -> bool:
        """Whether this program uses a function of one module as an object."""
        info = self._module_exports(module_name).get(function_name)
        return isinstance(info, dict) and bool(info.get("needs_object", False))

    def _matches(self, lines, program: str) -> bool:
        selected = []
        for line in lines:
            fields = line.split("\t")
            if len(fields) != 3 or fields[1] != self._answer(fields[0], fields[2]):
                return False
            if fields[0] == "module":
                selected.append(fields[2])
        if program != self._program:
            # These exports may name a module that the other program lacked.
            for name in selected:
                for other in self._module_references(name):
                    if other not in selected:
                        return False
        return True

    def read(self, index: int):
        """``(needs_libpython, needs_native, ir_bytes, object)``, or None."""
        try:
            directory = self._variants_directory(index)
            names = sorted(os.listdir(directory)) if os.path.isdir(directory) else []
            for name in names:
                if not name.endswith(_SUFFIX):
                    continue
                path = os.path.join(directory, name)
                with open(path, "rb") as stream:
                    data = stream.read()
                whole, kept = self._decoded_object(data)
                if not whole:
                    # A crash can leave a file without all of its bytes.
                    os.unlink(path)
                    continue
                if kept is not None:
                    # What was used last is removed last.
                    os.utime(path)
                    return kept
            if self._library is not None and self._library_source(index):
                directory = self._variants_directory(index, self._library_common)
                for name in self._library.names(directory):
                    kept = self._decoded_object(self._library.read(directory, name))[1]
                    if kept is not None:
                        return kept
        except (OSError, ValueError):
            pass
        return None

    def _decoded_object(self, data: bytes) -> tuple:
        """``(whether the file is whole, its object if it fits this program)``."""
        end = data.find(b"\n\n")
        if end < 0:
            return False, None
        lines = data[:end].decode("utf-8", "surrogateescape").split("\n")
        fields = lines[0].split("\t")
        if len(fields) != 7 or fields[0] != _SCHEMA:
            return False, None
        if not self._matches(lines[1:], fields[5]):
            return True, None
        contents = data[end + 2:]
        if _bytes_digest(contents) != fields[4]:
            return False, None
        return True, (fields[1] == "1", fields[2] == "1", int(fields[3]), contents)

    def store(self, index: int, artifact_directory: str, object_path: str,
              needs_libpython: bool, needs_native: bool, ir_bytes: int) -> None:
        """Keep the object a worker just made, if it reported its inputs."""
        from pcc.frontends.python.kernel_objects import refer

        temporary = ""
        try:
            reported_path = inputs_path(artifact_directory, index)
            if not os.path.isfile(reported_path):
                return
            with open(reported_path, "rb") as stream:
                reported = stream.read().decode("utf-8", "surrogateescape").split("\n")
            if not reported or reported.pop(0) != _SCHEMA:
                return
            lines = []
            for line in reported:
                fields = line.split("\t")
                if len(fields) != 3:
                    return
                kind, seen, name = fields
                if kind == "file":
                    name = portable_file(name, {})[1] or name
                answer = self._answer(kind, name)
                if not answer or (seen and seen != answer):
                    return
                lines.append(kind + "\t" + answer + "\t" + name)
            with open(object_path, "rb") as stream:
                contents = stream.read()
            if self._places[index].startswith(WHEEL + "/") and self._roots[index].encode("utf-8") in contents:
                # An extension dependency may still embed its installation.
                # It must never travel to another package site.
                return
            directory = self._variants_directory(index)
            os.makedirs(directory, exist_ok=True)
            body = "\n".join(lines)
            header = "\t".join([
                _SCHEMA, "1" if needs_libpython else "0", "1" if needs_native else "0",
                str(ir_bytes), _bytes_digest(contents), self._program, self._library_source(index),
            ])
            path = os.path.join(directory, _digest(body)[:32] + _SUFFIX)
            temporary = path + "." + str(os.getpid()) + ".tmp"
            with open(temporary, "wb") as stream:
                stream.write((header + "\n" + body + "\n\n").encode("utf-8", "surrogateescape"))
                stream.write(contents)
            os.replace(temporary, path)
            temporary = ""
            self._stored += 1
            if refer(self._directory, artifact_directory, index, path, _bytes_digest(contents)):
                self.kernel_hits += 1
            _keep_newest(directory)
        except (OSError, ValueError):
            if temporary and os.path.exists(temporary):
                os.unlink(temporary)

    def limit_size(self) -> None:
        """After storing objects, remove old ones now and then."""
        if self._stored:
            limit_size(self._directory)


def limit_size(directory: str) -> None:
    """Remove the oldest files now and then."""
    swept = os.path.join(directory, _SWEPT)
    try:
        if os.path.isfile(swept) and time.time() - os.path.getmtime(swept) < _SWEEP_SECONDS:
            return
        with open(swept, "wb"):
            pass
        os.utime(swept)
        sweep(directory, int(_setting(BYTES_ENV) or _KEPT_BYTES))
    except (OSError, ValueError):
        # Another compile is removing or adding files.
        return


def program_settings(ir_scaffold_mode: str, executable: str) -> tuple[str, str]:
    """The cache directory and a digest of the compiler and its settings; the
    directory is "" when nothing is kept."""
    directory = cache_directory()
    if not directory:
        return "", ""
    try:
        identity = _compiler_identity(executable, directory)
    except (OSError, ValueError):
        return "", ""
    if not identity:
        return "", ""
    return directory, _settings_digest(identity, ir_scaffold_mode)


def _settings_digest(identity: str, ir_scaffold_mode: str) -> str:
    from pcc.frontends.python.direct_object_cache import _keyed_settings
    from pcc.frontends.python.pipeline_targets import host_target_triple
    from pcc.frontends.python.provider_platform import provider_platform

    fields = [_SCHEMA, identity, host_target_triple(), provider_platform(), ir_scaffold_mode, "settings"]
    fields.extend(_keyed_settings())
    return _digest("\n".join(fields))


def open_program(src_paths, module_names, exports_path: str, ast_dir: str, *,
                 entry_module: str, sibling_inits, ir_scaffold_mode: str, executable: str):
    """The kept objects of this program, or None when objects are not kept."""
    directory, settings = program_settings(str(ir_scaffold_mode), executable)
    if not directory:
        return None
    from pcc.frontends.python.pipeline_exports import indexed_export_rows

    try:
        exports = indexed_export_rows(exports_path, _digest)
    except (OSError, ValueError):
        return None
    if exports is None:
        return None
    library, library_common = open_shared(directory, str(ir_scaffold_mode), executable)
    return ProgramObjects(
        directory, settings, src_paths, module_names,
        sibling_inits, ast_dir, str(entry_module), exports, library, library_common,
    )


def open_shared(directory: str, ir_scaffold_mode: str, executable: str) -> tuple:
    """The compiled library of the installation and the settings digest its
    names have, or ``(None, "")``."""
    from pcc.frontends.python.library_objects import library_path as shared_path, open_library
    from pcc.frontends.python.pipeline_targets import host_target_triple

    try:
        target = host_target_triple()
        if not shared_path(target):
            return None, ""
        if sys.implementation.name == "cpython":
            library = open_library(target, _compiler_checksum(directory))
        else:
            library = open_library(target, "", _executable_digest(executable, directory))
        if library is None:
            return None, ""
        return library, _settings_digest(_shared_identity(library.compiler), ir_scaffold_mode)
    except (OSError, ValueError):
        return None, ""


def _executable_digest(executable: str, directory: str) -> str:
    """The digest of a compiled pcc, which the directory remembers by the
    file's inode, size and times."""
    state = _digest(_compiler_identity(executable, directory))
    record = os.path.join(directory, "executable.txt")
    try:
        with open(record, encoding="ascii") as stream:
            fields = stream.read().split()
        if len(fields) == 3 and fields[0] == state and fields[2] == "end":
            return fields[1]
    except (OSError, ValueError):
        pass
    found = shutil.which(executable) or executable
    digest = _file_digest(os.path.realpath(found))
    try:
        os.makedirs(directory, exist_ok=True)
        with open(record, "w", encoding="ascii") as stream:
            stream.write(state + " " + digest + " end\n")
    except OSError:
        pass
    return digest


def _keep_newest(directory: str) -> None:
    rows = []
    for name in os.listdir(directory):
        path = os.path.join(directory, name)
        rows.append((os.stat(path).st_mtime_ns, path))
    if len(rows) > _KEPT_VARIANTS and not _setting(BYTES_ENV):
        rows.sort()
        for _used, path in rows[:-_KEPT_VARIANTS]:
            os.unlink(path)


def sweep(directory: str, kept_bytes: int) -> None:
    """Remove the objects unused for longest while there are too many bytes."""
    rows = []
    total = 0
    for shard in os.listdir(directory):
        shard_path = os.path.join(directory, shard)
        if not os.path.isdir(shard_path):
            continue
        for key in os.listdir(shard_path):
            key_path = os.path.join(shard_path, key)
            for name in os.listdir(key_path):
                path = os.path.join(key_path, name)
                state = os.stat(path)
                total += state.st_size
                rows.append((state.st_mtime_ns, state.st_size, path))
    if total <= kept_bytes:
        return
    rows.sort()
    # Leave room, so that the next sweep need not remove files again.
    for _used, size, path in rows:
        if total <= kept_bytes * 3 // 4:
            break
        os.unlink(path)
        total -= size
        parent = os.path.dirname(path)
        if not os.listdir(parent):
            os.rmdir(parent)


def inputs_path(artifact_directory: str, index: int) -> str:
    """Where the worker of module ``index`` reports what it read."""
    return os.path.join(artifact_directory, "module_" + str(index) + ".inputs")


def write_worker_inputs(path: str, native_exports) -> None:
    """Report what this process compiled its one module from."""
    from pcc.frontends.python.module_inputs import noted_inputs, program_questions

    missing, files, complete = noted_inputs()
    if not complete:
        return
    lines = [_SCHEMA]
    for name in native_exports:
        lines.append("module\t\t" + str(name))
    for name in missing:
        lines.append("extension\t\t" + name)
    for name in files:
        lines.append("file\t\t" + name)
    for kind, name, found in program_questions():
        lines.append(kind + "\t" + ("yes" if found else "no") + "\t" + name)
    with open(path, "wb") as stream:
        stream.write("\n".join(lines).encode("utf-8", "surrogateescape"))
