"""The metadata of installed distributions, read from ``sys.path``.

The interface and the answers follow CPython 3.15's ``importlib.metadata``.
It reads the ``.dist-info`` and ``.egg-info`` directories of the folders on
``sys.path``. Not supported: metadata inside zip archives, finders on
``sys.meta_path``, and ``files`` of an egg without a ``RECORD``.
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import sys
import types

__all__ = [
    "Distribution", "PackageNotFoundError", "PackagePath", "PathDistribution", "distribution", "distributions",
    "entry_points", "files", "metadata", "requires", "version",
]


class PackageNotFoundError(ModuleNotFoundError):
    """The package was not found."""

    def __str__(self):
        return "No package metadata was found for " + str(self.args[0])

    @property
    def name(self):
        return self.args[0]


class MetadataNotFound(FileNotFoundError):
    """No metadata file is present in the distribution."""


def _normalized(name):
    """PEP 503 normalization plus dashes as underscores."""
    value = name.lower().replace("-", "_").replace(".", "_")
    while "__" in value:
        value = value.replace("__", "_")
    return value


class PackageMetadata:
    """The header fields of a METADATA file; names ignore case."""

    def __init__(self, text):
        self._fields = []
        lines = text.splitlines()
        position = 0
        while position < len(lines) and lines[position]:
            line = lines[position]
            position += 1
            if line[0] in " \t":
                if self._fields:
                    field, value = self._fields[-1]
                    self._fields[-1] = (field, value + "\n" + line)
                continue
            field, colon, value = line.partition(":")
            if not colon:
                position -= 1
                break
            self._fields.append((field, value.strip(" \t")))
        body = "\n".join(lines[position + 1:])
        if body:
            self._fields.append(("Description", body + "\n" if text.endswith("\n") else body))

    def __len__(self):
        return len(self._fields)

    def __iter__(self):
        return iter([field for field, _ in self._fields])

    def __contains__(self, name):
        return self.get_all(name) is not None

    def __getitem__(self, name):
        found = self.get_all(name)
        if found is None:
            raise KeyError(name)
        return found[0]

    def get(self, name, failobj=None):
        found = self.get_all(name)
        return failobj if found is None else found[0]

    def get_all(self, name, failobj=None):
        wanted = name.lower()
        found = [value for field, value in self._fields if field.lower() == wanted]
        return found or failobj

    def keys(self):
        return [field for field, _ in self._fields]

    def values(self):
        return [value for _, value in self._fields]

    def items(self):
        return list(self._fields)


_ENTRY_POINT = re.compile(r"(?P<module>[\w.]+)\s*(:\s*(?P<attr>[\w.]+)\s*)?((?P<extras>\[.*\])\s*)?$")


class EntryPoint:
    """An entry point: ``name = value`` in a group of entry_points.txt."""

    def __init__(self, name, value, group, dist=None):
        found = _ENTRY_POINT.match(value)
        if found is None:
            raise ValueError(
                "Invalid object reference. See https://packaging.python.org"
                "/en/latest/specifications/entry-points/#data-model", value,
            )
        self.name = name
        self.value = value
        self.group = group
        self.dist = dist
        self.module = found.group("module")
        self.attr = found.group("attr")
        self.extras = re.findall(r"\w+", found.group("extras") or "")

    def load(self):
        """The module, or the object in it, that the value names."""
        from importlib import import_module

        found = import_module(self.module)
        for part in (self.attr or "").split("."):
            if part:
                found = getattr(found, part)
        return found

    def matches(self, **params):
        for field in params:
            if getattr(self, field) != params[field]:
                return False
        return True

    def _key(self):
        return self.name, self.value, self.group

    def __lt__(self, other):
        return self._key() < other._key()

    def __eq__(self, other):
        return isinstance(other, EntryPoint) and self._key() == other._key()

    def __hash__(self):
        return hash(self._key())

    def __repr__(self):
        return f"EntryPoint(name={self.name!r}, value={self.value!r}, group={self.group!r})"


class EntryPoints(tuple):
    """A collection of entry points; an item is found by name."""

    def __getitem__(self, name):
        for point in self:
            if point.name == name:
                return point
        raise KeyError(name)

    def __repr__(self):
        return "EntryPoints(" + repr(tuple(self)) + ")"

    def select(self, **params):
        return EntryPoints([point for point in self if point.matches(**params)])

    @property
    def names(self):
        return {point.name for point in self}

    @property
    def groups(self):
        return {point.group for point in self}


def _sections(text):
    """``(section, line)`` for each line that is no comment."""
    section = None
    pairs = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line.strip("[]")
        else:
            pairs.append((section, line))
    return pairs


def _egg_requirement(section, name):
    """An egg's requires.txt line in the form METADATA uses."""
    extra, _, markers = (section or "").partition(":")
    if extra and markers:
        markers = "(" + markers + ")"
    conditions = [markers] if markers else []
    if extra:
        conditions.append('extra == "' + extra + '"')
    space = " " if "@" in name else ""
    return name + space + ("; " + " and ".join(conditions) if conditions else "")


class FileHash:
    def __init__(self, spec):
        self.mode, _, self.value = spec.partition("=")

    def __repr__(self):
        return f"<FileHash mode: {self.mode} value: {self.value}>"


class PackagePath(pathlib.PurePosixPath):
    """A file of a distribution, relative to the folder it is installed in."""

    def read_text(self, encoding="utf-8"):
        return self.locate().read_text(encoding=encoding)

    def read_binary(self):
        return self.locate().read_bytes()

    def locate(self):
        return self.dist.locate_file(self)


def _record_rows(text):
    """The fields of RECORD, a csv file with '"' around names that need it."""
    rows = []
    for line in text.splitlines():
        fields = []
        field = ""
        quoted = False
        position = 0
        while position < len(line):
            char = line[position]
            if char == '"':
                if quoted and line[position + 1:position + 2] == '"':
                    field += char
                    position += 1
                else:
                    quoted = not quoted
            elif char == "," and not quoted:
                fields.append(field)
                field = ""
            else:
                field += char
            position += 1
        fields.append(field)
        if fields[0]:
            rows.append(fields + ["", ""])
    return rows


def _namespace(value):
    """JSON objects as attributes."""
    if isinstance(value, dict):
        return types.SimpleNamespace(**{key: _namespace(item) for key, item in value.items()})
    if isinstance(value, list):
        return [_namespace(item) for item in value]
    return value


class Distribution:
    """A Python distribution package. A subclass gives read_text() and
    locate_file()."""

    def read_text(self, filename):
        raise NotImplementedError("read_text")

    def locate_file(self, path):
        raise NotImplementedError("locate_file")

    @classmethod
    def from_name(cls, name):
        if not name:
            raise ValueError("A distribution name is required.")
        found = None
        for candidate in cls.discover(name=name):
            if candidate._metadata_text():
                return candidate
            if found is None:
                found = candidate
        if found is None:
            raise PackageNotFoundError(name)
        return found

    @classmethod
    def discover(cls, *, name=None, path=None):
        return iter(_search(name, sys.path if path is None else path))

    @staticmethod
    def at(path):
        return PathDistribution(pathlib.Path(path))

    def _metadata_text(self):
        # An egg that is one file is its own PKG-INFO.
        return self.read_text("METADATA") or self.read_text("PKG-INFO") or self.read_text("")

    @property
    def metadata(self):
        text = self._metadata_text()
        if not text:
            raise MetadataNotFound("No package metadata was found.")
        return PackageMetadata(text)

    @property
    def name(self):
        return self.metadata["Name"]

    @property
    def version(self):
        return self.metadata["Version"]

    @property
    def entry_points(self):
        found = []
        for group, line in _sections(self.read_text("entry_points.txt") or ""):
            if group is not None:
                name, _, value = line.partition("=")
                found.append(EntryPoint(name.strip(), value.strip(), group, self))
        return EntryPoints(found)

    @property
    def files(self):
        text = self.read_text("RECORD")
        if text is None:
            return None
        found = []
        for name, digest, size in [row[:3] for row in _record_rows(text)]:
            path = PackagePath(name)
            path.hash = FileHash(digest) if digest else None
            path.size = int(size) if size else None
            path.dist = self
            if path.locate().exists():
                found.append(path)
        return found

    @property
    def requires(self):
        try:
            declared = self.metadata.get_all("Requires-Dist")
        except MetadataNotFound:
            declared = None
        if declared is not None:
            return list(declared)
        text = self.read_text("requires.txt")
        if text is None:
            return None
        return [_egg_requirement(section, line) for section, line in _sections(text)] or None

    @property
    def origin(self):
        """direct_url.json: where the distribution was installed from."""
        text = self.read_text("direct_url.json")
        return None if text is None else _namespace(json.loads(text))


class PathDistribution(Distribution):
    def __init__(self, path):
        self._path = path

    def read_text(self, filename):
        try:
            return self._path.joinpath(filename).read_text(encoding="utf-8")
        except (FileNotFoundError, IsADirectoryError, KeyError, NotADirectoryError, PermissionError):
            return None

    def locate_file(self, path):
        return self._path.parent / path


def _search(name, folders):
    """The distributions on ``folders``, all of them without a ``name``."""
    wanted = None if name is None else _normalized(name)
    found = []
    for folder in folders:
        try:
            children = os.listdir(folder or ".")
        except OSError:
            continue
        for child in children:
            stem, dot, suffix = child.rpartition(".")
            if not dot or suffix.lower() not in ("dist-info", "egg-info"):
                continue
            if wanted is None or _normalized(stem.partition("-")[0]) == wanted:
                found.append(PathDistribution(pathlib.Path(folder) / child))
    return found


def distribution(distribution_name):
    """The Distribution of the named package."""
    return Distribution.from_name(distribution_name)


def distributions(**kwargs):
    """Every Distribution on the path."""
    return Distribution.discover(**kwargs)


def metadata(distribution_name):
    """The metadata of the named package."""
    return distribution(distribution_name).metadata


def version(distribution_name):
    """The version string of the named package."""
    return distribution(distribution_name).version


def entry_points(**params):
    """The entry points of every installed package, the first of each name."""
    seen = set()
    found = []
    for dist in distributions():
        name = _normalized(dist.metadata["Name"])
        if name not in seen:
            seen.add(name)
            found.extend(tuple(dist.entry_points))
    return EntryPoints(found).select(**params)


def files(distribution_name):
    """The files of the named package, or None without a list of them."""
    return distribution(distribution_name).files


def requires(distribution_name):
    """The requirements of the named package, or None."""
    return distribution(distribution_name).requires
