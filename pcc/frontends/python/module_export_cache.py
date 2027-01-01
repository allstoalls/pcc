"""Keep what the export workers learn from every module's source.

An export worker parses a module and writes its lifted AST, its exports and
its import edges. For a program with thirty library modules that was most of
the processor time of a second compile, although only one source had changed.

The result follows from the compiler, the ``PCC_`` settings, the module's
name, path and source, and from which of the names in its AST are modules of
the program. A star import also reads the sources of the modules it names,
and a module whose definitions others assign has a result of its own for
these names (``replace_definitions``). The place of a library module in the
installation is left out of its key and of its files. A summary of the calls that may park follows from the same AST
and the exports that all summaries read. Both live beside the objects of
``module_object_cache``, which owns the directory, its switch and its size.
"""

from __future__ import annotations

import json
import os

from pcc.frontends.python.codegen.library_files import LIBRARY, portable_files
from pcc.frontends.python.module_object_cache import (
    _bytes_digest, _digest, _file_digest, _keep_newest, installed, limit_size, open_shared, portable,
    program_settings,
)
from pcc.frontends.python.program_annotations import annotations_are_hints, program_question

_SCHEMA = "pcc.module-exports.v2"
_SUFFIX = ".pcx"
# A larger program shares its records only with itself: comparing the names of
# all its modules for each of them costs more than it can save. A program that
# imports asyncio has about 260.
_COMPARED_NAMES = 1024


class ProgramExports:
    """The kept export and summary results of one program's modules."""

    def __init__(self, directory: str, common: str, src_paths, module_names, ast_dir: str,
                 library=None, library_common: str = ""):
        self._directory = directory
        self._common = common
        self._library = library
        self._library_common = library_common
        self._src_paths = src_paths
        self._roots, self._places = portable_files(src_paths)
        self._names = [str(name) for name in module_names]
        self._known = set(self._names)
        self._program = _digest("\n".join(sorted(self._names)))
        self._ast_dir = ast_dir
        self._keys: dict = {}
        self._replaced: dict = {}
        # What the star imports of a module read: ``[[name, digest], ...]``.
        self._stars: dict = {}
        self._stored = 0

    def _module_directory(self, index: int, kind: str, common: str = "") -> str:
        common = common or self._common
        key = self._keys.get((index, common))
        if key is None:
            path = str(self._src_paths[index])
            place = self._places[index]
            key = _digest("\n".join([
                common, self._names[index], place or path, place or os.path.abspath(path), _file_digest(path),
                # A program of one module may choose its functions' ABI itself.
                "alone" if len(self._names) == 1 else "",
                # Its functions keep their annotations, or its enums stay
                # classes, for a reader in another module. A library module
                # does not ask (program_annotations).
                "" if place.startswith(LIBRARY + "/") else program_question(),
                "hints" if annotations_are_hints(self._names[index], path) else "",
                self._replaced.get(index, ""),
            ]))
            self._keys[(index, common)] = key
        key = _digest(kind + "\n" + key)
        return os.path.join(self._directory, key[:2], key)

    def replace_definitions(self, index: int, names) -> None:
        """From now on the module is the one whose definitions ``names`` are
        variables, because other modules assign them."""
        self._replaced[index] = "\t".join(sorted(names))
        self._keys.pop((index, self._common), None)
        self._keys.pop((index, self._library_common), None)
        self._stars.pop(index, None)

    def _star_digest(self, module_name: str) -> str:
        if module_name not in self._known:
            return "outside"
        return _file_digest(str(self._src_paths[self._names.index(module_name)]))

    def _same_stars(self, stars) -> bool:
        for name, digest in stars:
            if self._star_digest(name) != digest:
                return False
        return True

    def _summary_name(self, index: int, exports_digest: str) -> str:
        stars = self._stars.get(index)
        if stars:
            exports_digest = _digest(exports_digest + "\n" + json.dumps(stars))
        return exports_digest[:32] + _SUFFIX

    def _same_answers(self, names, ast_text: bytes) -> bool:
        """Whether this program has the modules that a worker of the program
        with ``names`` could have asked for: each has its last name in the AST."""
        recorded = set(names)
        for name in list(recorded - self._known) + list(self._known - recorded):
            if not name.isascii() or name[name.rfind(".") + 1:].encode("utf-8") in ast_text:
                return False
        return True

    def _read(self, path: str) -> tuple:
        """``(names, stars, parts)`` of a whole record, else ``(None, [], [])``."""
        with open(path, "rb") as stream:
            record = self._decoded(stream.read())
        if record is None:
            # A crash can leave a file without all of its bytes.
            os.unlink(path)
            return None, [], []
        return record

    def _decoded(self, data: bytes):
        end = data.find(b"\n")
        try:
            header = json.loads(data[:end].decode("utf-8")) if end > 0 else None
            if (isinstance(header, list) and len(header) == 6 and header[0] == _SCHEMA
                    and header[1] == _bytes_digest(data[end + 1:])):
                parts = []
                start = end + 1
                for size in header[2]:
                    parts.append(data[start:start + size])
                    start += size
                return header[3], header[4], parts
        except ValueError:
            pass
        return None

    def _write(self, index: int, directory: str, name: str, names, stars, paths) -> None:
        temporary = ""
        try:
            root = self._roots[index]
            parts = []
            for path in paths:
                with open(path, "rb") as stream:
                    part = stream.read()
                if root and LIBRARY.encode("ascii") in part:
                    # A user literal that already contains the relocation
                    # marker would change on restore.
                    return
                parts.append(portable(part, root) if root else part)
            contents = b"".join(parts)
            header = [
                _SCHEMA, _bytes_digest(contents), [len(part) for part in parts], names, stars, self._places[index],
            ]
            os.makedirs(directory, exist_ok=True)
            path = os.path.join(directory, name)
            temporary = path + "." + str(os.getpid()) + ".tmp"
            with open(temporary, "wb") as stream:
                stream.write(json.dumps(header).encode("utf-8") + b"\n")
                stream.write(contents)
            os.replace(temporary, path)
            temporary = ""
            self._stored += 1
            _keep_newest(directory)
        except (OSError, ValueError):
            if temporary and os.path.exists(temporary):
                os.unlink(temporary)

    def _ast_path(self, index: int) -> str:
        return os.path.join(self._ast_dir, "module_" + str(index) + ".json")

    def restore(self, index: int, exports_path: str, edges_path: str) -> bool:
        """Write the files an export worker of this module would write."""
        try:
            directory = self._module_directory(index, "exports")
            present = sorted(os.listdir(directory)) if os.path.isdir(directory) else []
            exact = self._program[:32] + _SUFFIX
            others = [name for name in present if name.endswith(_SUFFIX) and name != exact]
            for name in [exact] + others:
                path = os.path.join(directory, name)
                if name == exact:
                    if not os.path.isfile(path):
                        continue
                elif len(self._names) > _COMPARED_NAMES:
                    break
                if not self._restored(index, self._read(path), name == exact, exports_path, edges_path):
                    continue
                # What was used last is removed last.
                os.utime(path)
                return True
            if self._shared(index):
                directory = self._module_directory(index, "exports", self._library_common)
                for name in self._library.names(directory):
                    record = self._decoded(self._library.read(directory, name))
                    if record is not None and self._restored(index, record, name == exact, exports_path, edges_path):
                        return True
        except OSError:
            pass
        return False

    def _shared(self, index: int) -> bool:
        """Whether the installation may bring this module's results."""
        return self._library is not None and self._roots[index] != ""

    def _restored(self, index: int, record, exact: bool, exports_path: str, edges_path: str) -> bool:
        """Write a record's files if it answers for this program."""
        names, stars, parts = record
        if len(parts) != 3 or (not exact and (not names or not self._same_answers(names, parts[2]))):
            return False
        if not self._same_stars(stars):
            return False
        self._stars[index] = stars
        root = self._roots[index]
        for target, part in zip((exports_path, edges_path, self._ast_path(index)), parts):
            with open(target, "wb") as stream:
                stream.write(installed(part, root) if root else part)
        return True

    def store(self, index: int, exports_path: str, edges_path: str) -> None:
        """Keep the files that a worker of this one module wrote."""
        from pcc.frontends.python.pipeline_closed_world import _read_star_sources_wire

        names = sorted(self._names) if len(self._names) <= _COMPARED_NAMES else []
        try:
            stars = [[name, self._star_digest(name)] for name in _read_star_sources_wire(edges_path)]
        except (OSError, ValueError):
            return
        self._stars[index] = stars
        self._write(
            index, self._module_directory(index, "exports"), self._program[:32] + _SUFFIX, names, stars,
            [exports_path, edges_path, self._ast_path(index)],
        )

    def restore_summary(self, index: int, exports_digest: str, summary_path: str) -> bool:
        """Write the summary a worker would make with these exports."""
        try:
            name = self._summary_name(index, exports_digest)
            path = os.path.join(self._module_directory(index, "summary"), name)
            found = os.path.isfile(path)
            record = None
            if found:
                record = self._read(path)
            elif self._shared(index):
                directory = self._module_directory(index, "summary", self._library_common)
                record = self._decoded(self._library.read(directory, name))
            if record is None or len(record[2]) != 1:
                return False
            root = self._roots[index]
            with open(summary_path, "wb") as stream:
                stream.write(installed(record[2][0], root) if root else record[2][0])
            if found:
                os.utime(path)
            return True
        except OSError:
            return False

    def store_summary(self, index: int, exports_digest: str, summary_path: str) -> None:
        self._write(
            index, self._module_directory(index, "summary"), self._summary_name(index, exports_digest), [], [],
            [summary_path],
        )

    def limit_size(self) -> None:
        if self._stored:
            limit_size(self._directory)


def open_program(src_paths, module_names, ast_dir: str, *, ir_scaffold_mode: str, executable: str):
    """The kept results of this program, or None when nothing is kept."""
    directory, settings = program_settings(str(ir_scaffold_mode), executable)
    if not directory or not ast_dir:
        return None
    library, library_settings = open_shared(directory, str(ir_scaffold_mode), executable)
    return ProgramExports(
        directory, _digest(_SCHEMA + "\n" + settings), src_paths, module_names, ast_dir,
        library, _digest(_SCHEMA + "\n" + library_settings),
    )
