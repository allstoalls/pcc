"""Resolve local TypeScript sources for one program. No package installation or code execution."""

import itertools
import json
import os


# The modules of Node, which win over packages with these names.
NODE_MODULES = frozenset("""assert assert/strict async_hooks buffer child_process cluster console constants crypto
dgram diagnostics_channel dns dns/promises domain events fs fs/promises http http2 https inspector inspector/promises
module net os path path/posix path/win32 perf_hooks process punycode querystring readline readline/promises repl
stream stream/consumers stream/promises stream/web string_decoder sys timers timers/promises tls trace_events tty url
util util/types v8 vm wasi worker_threads zlib""".split())


def of_node(specifier):
    """Whether Node itself has the module."""
    return specifier.startswith("node:") or specifier in NODE_MODULES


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
    for key in ("allowJs", "esModuleInterop"):
        if key in local:
            if not isinstance(local[key], bool):
                raise ProjectError(f"{path}: expected a boolean for {key}")
            options[key] = local[key]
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


def is_commonjs(filename):
    """Whether a file without imports and exports is CommonJS: JavaScript in a package of no other type."""
    return filename.endswith((".js", ".cjs", ".jsx")) and not _node_esm(os.path.abspath(filename))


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
    found = _condition_target(exports, condition, key)
    if found is None:
        return None
    target = found[2:].replace("*", star)
    if not _valid_parts(target):
        raise ProjectError("invalid package export target for " + key)
    return target


def _condition_target(exports, condition, key):
    """The text that a target of a package stands for, or None, as PACKAGE_TARGET_RESOLVE of Node finds it."""
    if isinstance(exports, dict):
        for name, value in exports.items():
            if name in ("node", condition, "default"):
                found = _condition_target(value, condition, key)
                # A condition whose targets all fail lets the next one try, but null ends the search.
                if found is not None or value is None:
                    return found
        return None
    if isinstance(exports, list):
        # The first target that is valid counts, whether or not the file exists.
        for value in exports:
            if isinstance(value, str) and not value.startswith("./"):
                continue
            found = _condition_target(value, condition, key)
            if found is not None:
                return found
        return None
    if exports is None:
        return None
    if not isinstance(exports, str) or not exports.startswith("./"):
        raise ProjectError("expected a relative package export target for " + key)
    return exports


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


def _is_javascript(filename):
    return filename.endswith((".js", ".cjs", ".mjs", ".jsx"))


def _node_names(path, implicit):
    """The files that Node tries for a path, in its order."""
    yield path
    if implicit:
        yield path + ".js"
        yield path + ".json"
        manifest = os.path.join(path, "package.json")
        main = _object(manifest).get("main") if os.path.isfile(manifest) else None
        if isinstance(main, str) and main:
            main = os.path.normpath(os.path.join(path, main))
            yield from (main, main + ".js", main + ".json", os.path.join(main, "index.js"))
        yield os.path.join(path, "index.js")
        yield os.path.join(path, "index.json")


def _candidates(specifier, filename, options, dynamic=False):
    directory = os.path.dirname(filename)
    if of_node(specifier):
        for name in (specifier, "node:" + specifier.removeprefix("node:")):
            for target in _mapped(name, options.get("paths", {})):
                yield os.path.join(options.get("baseUrl", options.get("pathsRoot")), target), True
        return
    if _is_javascript(filename):
        # Node runs these files and knows no tsconfig.json.
        implicit = not _node_esm(filename) and not dynamic
        if specifier.startswith(("./", "../")) or specifier in (".", ".."):
            yield os.path.join(directory, specifier), implicit
        else:
            yield from _package_paths(specifier, directory, "require" if implicit else "import")
        return
    mode = options.get("moduleResolution", options.get("module"))
    node = mode in ("node16", "node18", "node20", "nodenext")
    implicit = not node or not _node_esm(filename)
    if specifier.startswith(("./", "../")):
        yield os.path.join(directory, specifier), implicit
        return
    if not specifier or os.path.isabs(specifier):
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
    """Bind config once per compilation, including imports reached through a re-export.

    The result has an attribute `interop`, a function that tells how a module sees
    the value of `module.exports` of a CommonJS file that it imports:

        "node"     the default import is the value, as in a module that Node runs
        "default"  it is the property `default` of a value with a true `__esModule`, else the value
        "none"     it is the property `default` of any value

    The function `dynamic` finds the file of an `import()`.
    """
    config = _nearest(os.path.dirname(os.path.abspath(entry)), "tsconfig.json")
    options = _options(config) if config else {}

    def load(specifier, filename, dynamic=False):
        for candidate, implicit in _candidates(
            specifier, os.path.abspath(filename), options, dynamic
        ):
            path = os.path.normpath(candidate)
            names = []
            packaged = "node_modules" in path.split(os.sep)
            if packaged or _is_javascript(filename) and not of_node(specifier):
                names.append(_node_names(path, implicit))
            if packaged or not _is_javascript(filename) or of_node(specifier):
                names.append(_source_names(path, options.get("allowJs"), implicit))
            for path in itertools.chain(*names):
                if not path.endswith((".d.ts", ".d.mts", ".d.cts")) and os.path.isfile(
                    path
                ):
                    with open(path, encoding="utf-8") as stream:
                        return stream.read(), os.path.realpath(path)
        return None

    def interop(filename):
        filename = os.path.abspath(filename)
        if _is_javascript(filename) or _node_esm(filename):
            return "node"
        node = options.get("module") in ("node16", "node18", "node20", "nodenext")
        return "default" if options.get("esModuleInterop", node) else "none"

    load.interop = interop
    load.dynamic = lambda specifier, filename: load(specifier, filename, True)
    return load
