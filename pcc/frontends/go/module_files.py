"""Read the selected requirements and replacements of a main go.mod offline.

https://go.dev/ref/mod#go-mod-file
https://go.dev/ref/mod#go-sum-files
"""

import os
import re

from .strings import literal_bytes
from .syntax import Token

_FIELD = re.compile(r'//.*|"(?:\\.|[^"\\])*"|["()]|[^\s"()]+')


def _directives(text, filename):
    block = ""
    for number, line in enumerate(text.splitlines(), 1):
        fields = []
        for match in _FIELD.finditer(line):
            word = match.group()
            if word.startswith("//"):
                break
            if word == '"':
                raise ValueError(f"{filename}:{number}: unterminated quoted word")
            if word.startswith('"'):
                token = Token("string", word, filename, number, match.start() + 1)
                word = literal_bytes(token).decode("utf-8")
            fields.append(word)
        if not fields:
            continue
        if block:
            if fields == [")"]:
                block = ""
            else:
                yield block, fields
        elif len(fields) == 2 and fields[1] == "(":
            block = fields[0]
        else:
            yield fields[0], fields[1:]
    if block:
        raise ValueError("unterminated " + block + " block in " + filename)


def _record(mapping, key, value, filename):
    if key in mapping and mapping[key] != value:
        raise ValueError("conflicting module directives in " + filename)
    mapping[key] = value


def _local(path):
    return os.path.isabs(path) or path in (".", "..") or path.startswith(("./", "../"))


def module_spec(text, filename):
    """Read main-module pins. A replacement alone adds no dependency."""
    name = ""
    requires, replacements, excluded = {}, {}, set()
    for directive, args in _directives(text, filename):
        if directive == "module":
            if name or len(args) != 1 or not args[0]:
                raise ValueError("invalid module directive in " + filename)
            name = args[0]
        elif directive in ("require", "exclude"):
            if len(args) != 2:
                raise ValueError("invalid " + directive + " directive in " + filename)
            if directive == "require":
                _record(requires, args[0], args[1], filename)
            else:
                excluded.add(tuple(args))
        elif directive == "replace":
            if args.count("=>") != 1:
                raise ValueError("invalid replace directive in " + filename)
            i = args.index("=>")
            old, new = args[:i], args[i + 1 :]
            if (
                len(old) not in (1, 2)
                or len(new) not in (1, 2)
                or _local(new[0]) != (len(new) == 1)
            ):
                raise ValueError("invalid replace directive in " + filename)
            _record(replacements, tuple(old), tuple(new), filename)
    if not name:
        raise ValueError("missing module directive in " + filename)
    sources = {}
    for path, version in requires.items():
        if (path, version) in excluded:
            raise ValueError("excluded Go module requires version selection: " + path)
        sources[path] = replacements.get(
            (path, version), replacements.get((path,), (path, version))
        )
    return name, sources


def read_module(directory):
    filename = os.path.join(directory, "go.mod")
    with open(filename, encoding="utf-8") as stream:
        return module_spec(stream.read(), filename)


def _escaped(value):
    """Go module cache spelling on case-insensitive file systems."""
    return "".join("!" + c.lower() if "A" <= c <= "Z" else c for c in value)


def _checksum(directory, name, version):
    path = os.path.join(directory, "go.sum")
    found = set()
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as stream:
            for line in stream:
                fields = line.split()
                if (
                    len(fields) == 3
                    and fields[:2] == [name, version]
                    and fields[2].startswith("h1:")
                ):
                    found.add(fields[2])
    if len(found) != 1:
        raise ValueError(f"expected one go.sum checksum for {name} {version}")
    return found.pop()


def _zip_sources(stream, prefix):
    import base64
    import hashlib

    entries = stream.infolist()
    if sum(entry.file_size for entry in entries) > 500 * 1024 * 1024:
        raise ValueError("Go module exceeds 500 MiB: " + prefix)
    digest = hashlib.sha256()
    sources = {}
    previous = ""
    # HashZip covers every member, including tests and documentation.
    # Keep the verified source bytes so parsing never needs to reopen the zip.
    for entry in sorted(entries, key=lambda item: item.filename):
        path = entry.filename
        relative = path[len(prefix) :]
        parts = relative.removesuffix("/").split("/") if relative else []
        if (
            not path.startswith(prefix)
            or path == previous
            or "\n" in path
            or "\\" in path
            or any(part in ("", ".", "..") for part in parts)
        ):
            raise ValueError("invalid Go module archive member: " + path)
        previous = path
        content = hashlib.sha256()
        keep = relative.endswith(".go") or os.path.basename(relative) == "go.mod"
        with stream.open(entry) as member:
            if keep:
                sources[relative] = member.read()
                content.update(sources[relative])
            else:
                while True:
                    chunk = member.read(65536)
                    if not chunk:
                        break
                    content.update(chunk)
        digest.update((content.hexdigest() + "  " + path + "\n").encode("utf-8"))
    return "h1:" + base64.b64encode(digest.digest()).decode("ascii"), sources


def cached_module(root, cache, name, version):
    """Read original bytes from one explicitly supplied module zip. Never extract it."""
    import zipfile

    if not os.path.isabs(cache):
        raise ValueError("GOMODCACHE must be an absolute path")
    if not re.fullmatch(r"v[0-9][A-Za-z0-9.+-]*", version) or not all(
        part not in (".", "..") and re.fullmatch(r"[A-Za-z0-9._~-]+", part)
        for part in name.split("/")
    ):
        raise ValueError("invalid Go module path or version: " + name + " " + version)
    archive = os.path.join(
        cache, "cache", "download", _escaped(name), "@v", _escaped(version) + ".zip"
    )
    required = _checksum(root, name, version)
    prefix = name + "@" + version + "/"
    try:
        with zipfile.ZipFile(archive) as stream:
            actual, sources = _zip_sources(stream, prefix)
    except zipfile.BadZipFile as exc:
        raise ValueError("invalid Go module zip: " + archive) from exc
    if actual != required:
        raise ValueError("Go module checksum mismatch: " + name + " " + version)
    return prefix, sources
