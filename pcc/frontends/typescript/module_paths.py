"""Resolve local TypeScript sources for one program. No package installation or code execution."""

import json
import os


def _nearest(directory, name):
    while True:
        path = os.path.join(directory, name)
        if os.path.isfile(path):
            return path
        parent = os.path.dirname(directory)
        if parent == directory:
            return None
        directory = parent


def _jsonc(text):
    """Remove comments and final commas outside quoted strings, keeping line numbers."""
    result = list(text)
    i, comma = 0, -1
    while i < len(text):
        if text.startswith("//", i) or text.startswith("/*", i):
            if text[i + 1] == "/":
                end = text.find("\n", i)
                if end < 0:
                    end = len(text)
            else:
                end = text.find("*/", i + 2)
                if end < 0:
                    raise ValueError("unterminated comment")
                end += 2
            while i < end:
                if text[i] != "\n":
                    result[i] = " "
                i += 1
            continue
        if not text[i].isspace():
            if text[i] in "]}" and comma >= 0:
                result[comma] = " "
            comma = i if text[i] == "," else -1
        if text[i] == '"':
            i += 1
            while i < len(text) and text[i] != '"':
                i += 2 if text[i] == "\\" else 1
        i += 1
    return "".join(result)


class ProjectError(ValueError):
    """The project or package configuration cannot select source files."""


def _object(path, comments=False):
    with open(path, encoding="utf-8") as stream:
        text = stream.read().removeprefix("\ufeff")
    try:
        data = json.loads(_jsonc(text) if comments else text)
    except ValueError as error:
        raise ValueError(f"{path}: {error}") from error
    if not isinstance(data, dict):
        raise ProjectError(f"{path}: expected an object")
    return data


def _options(path, ancestors=()):
    """Keep relative options anchored at the config which introduced them."""
    if path in ancestors:
        raise ValueError(f"{path}: circular tsconfig extends")
    config = _object(path, comments=True)
    directory = os.path.dirname(path)
    options = {}
    parents = config.get("extends", [])
    for parent in parents if isinstance(parents, list) else [parents]:
        if not isinstance(parent, str) or not parent.startswith(("./", "../", "/")):
            raise ValueError(f"{path}: expected a local tsconfig extends path")
        base = os.path.normpath(os.path.join(directory, parent))
        if not os.path.isfile(base) and not base.endswith(".json"):
            base += ".json"
        options.update(_options(base, (*ancestors, path)))
    local = config.get("compilerOptions", {})
    if not isinstance(local, dict):
        raise ProjectError(f"{path}: expected an object for compilerOptions")
    if "allowJs" in local:
        if not isinstance(local["allowJs"], bool):
            raise ProjectError(f"{path}: expected a boolean for allowJs")
        options["allowJs"] = local["allowJs"]
    for key in ("baseUrl", "module", "moduleResolution"):
        if key in local:
            if not isinstance(local[key], str):
                raise ValueError(f"{path}: expected a string for {key}")
            options[key] = (
                os.path.join(directory, local[key])
                if key == "baseUrl"
                else local[key].lower()
            )
    if "paths" in local:
        paths = local["paths"]
        if not isinstance(paths, dict):
            raise ValueError(f"{path}: expected an object for paths")
        for pattern, targets in paths.items():
            if (
                pattern.count("*") > 1
                or not isinstance(targets, list)
                or not targets
                or any(not isinstance(t, str) or t.count("*") > 1 for t in targets)
            ):
                raise ValueError(f"{path}: invalid paths mapping for {pattern!r}")
        options["paths"], options["pathsRoot"] = paths, directory
    return options


def _mapped(specifier, paths):
    """Exact match first, otherwise only the longest matching prefix gets substitutions."""
    if specifier in paths:
        return paths[specifier]
    best, length, star = (), -1, ""
    for pattern, targets in paths.items():
        prefix, wildcard, suffix = pattern.partition("*")
        end = len(specifier) - len(suffix)
        if (
            wildcard
            and length < len(prefix) <= end
            and specifier.startswith(prefix)
            and specifier.endswith(suffix)
        ):
            best, length, star = targets, len(prefix), specifier[len(prefix) : end]
    return [target.replace("*", star) for target in best]


def _node_esm(filename):
    if filename.endswith((".mts", ".cts", ".mjs", ".cjs")):
        return filename.endswith((".mts", ".mjs"))
    package = _nearest(os.path.dirname(filename), "package.json")
    return bool(package and _object(package).get("type") == "module")


def _source_names(path, allow_js, implicit):
    stem, ext = os.path.splitext(path)
    if ext in (".ts", ".tsx", ".mts", ".cts"):
        yield path
    elif ext in (".js", ".jsx"):
        yield stem + ".ts"
        yield stem + ".tsx"
        if allow_js:
            yield path
    elif ext in (".mjs", ".cjs"):
        yield stem + ext[:2] + "ts"
        if allow_js:
            yield path
    elif implicit:
        for base in (path, os.path.join(path, "index")):
            yield base + ".ts"
            yield base + ".tsx"
            if allow_js:
                yield base + ".js"


def _export_target(exports, key, condition):
    """Select the exact public subpath or its most specific matching pattern."""
    star = ""
    if isinstance(exports, dict) and any(name.startswith(".") for name in exports):
        if key in exports:
            exports = exports[key]
        else:
            matches = []
            for pattern in exports:
                before, wildcard, after = pattern.partition("*")
                end = len(key) - len(after)
                if (
                    wildcard
                    and len(before) <= end
                    and key.startswith(before)
                    and key.endswith(after)
                ):
                    matches.append(
                        (len(before), len(pattern), pattern, key[len(before) : end])
                    )
            if not matches:
                return None
            _, _, pattern, star = max(matches)
            exports = exports[pattern]
    elif key != ".":
        return None
    # Preserve the order of conditions. A declaration-only "types" branch
    # does not contain the implementation the program will execute.
    while isinstance(exports, dict):
        exports = next(
            (
                value
                for name, value in exports.items()
                if name in ("node", condition, "default")
            ),
            None,
        )
    if exports is None:
        return None
    if not isinstance(exports, str) or not exports.startswith("./"):
        raise ProjectError("expected a relative package export target for " + key)
    target = exports[2:].replace("*", star)
    if not _valid_parts(target):
        raise ProjectError("invalid package export target for " + key)
    return target


def _valid_parts(name):
    return not any(c in name for c in ("\\", ":", "%", "\x00")) and all(
        p not in ("", ".", "..", "node_modules") for p in name.split("/")
    )


def _package_paths(specifier, directory, condition):
    if not _valid_parts(specifier):
        return
    parts = specifier.split("/")
    end = 2 if specifier.startswith("@") else 1
    if len(parts) < end:
        return
    name, subpath = "/".join(parts[:end]), "/".join(parts[end:])
    while True:
        root = os.path.join(directory, "node_modules", name)
        if os.path.isdir(root):
            manifest = os.path.join(root, "package.json")
            data = _object(manifest) if os.path.isfile(manifest) else {}
            if "exports" in data:
                target = _export_target(
                    data["exports"], "./" + subpath if subpath else ".", condition
                )
                if target is not None:
                    yield os.path.join(root, target), False
                return
            if subpath:
                yield os.path.join(root, subpath), condition == "require"
                return
            main = data.get("main")
            if isinstance(main, str) and _valid_parts(main.removeprefix("./")):
                yield os.path.join(root, main), True
            yield os.path.join(root, "index"), True
            return
        parent = os.path.dirname(directory)
        if parent == directory:
            return
        directory = parent


def _candidates(specifier, filename, options):
    directory = os.path.dirname(filename)
    mode = options.get("moduleResolution", options.get("module"))
    node = mode in ("node16", "node18", "node20", "nodenext")
    implicit = not node or not _node_esm(filename)
    if specifier.startswith(("./", "../")):
        yield os.path.join(directory, specifier), implicit
        return
    if not specifier or os.path.isabs(specifier) or specifier.startswith("node:"):
        return
    root = options.get("baseUrl", options.get("pathsRoot"))
    for name in _mapped(specifier, options.get("paths", {})):
        yield os.path.join(root, name), implicit
    if "baseUrl" in options:
        yield os.path.join(root, specifier), implicit
    if mode != "classic":
        require = implicit if node else options.get("module") == "commonjs"
        yield from _package_paths(
            specifier, directory, "require" if require else "import"
        )


def project_imports(entry):
    """Bind config once per compilation, including imports reached through a re-export."""
    config = _nearest(os.path.dirname(os.path.abspath(entry)), "tsconfig.json")
    options = _options(config) if config else {}

    def load(specifier, filename):
        for candidate, implicit in _candidates(
            specifier, os.path.abspath(filename), options
        ):
            for path in _source_names(
                os.path.normpath(candidate), options.get("allowJs"), implicit
            ):
                if not path.endswith((".d.ts", ".d.mts", ".d.cts")) and os.path.isfile(
                    path
                ):
                    with open(path, encoding="utf-8") as stream:
                        return stream.read(), os.path.realpath(path)
        return None

    return load
