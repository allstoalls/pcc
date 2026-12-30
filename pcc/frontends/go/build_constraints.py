"""Pure Go file selection for the program target, independent of the build host."""

import re

from pcc.backend.self_backend_target_match import (
    is_aarch64_darwin_triple,
    is_aarch64_linux_triple,
    is_x86_64_linux_triple,
    is_x86_64_windows_triple,
)

_SYSTEMS = frozenset(
    (
        "aix",
        "android",
        "darwin",
        "dragonfly",
        "freebsd",
        "hurd",
        "illumos",
        "ios",
        "js",
        "linux",
        "nacl",
        "netbsd",
        "openbsd",
        "plan9",
        "solaris",
        "wasip1",
        "windows",
        "zos",
    )
)
_ARCHES = frozenset(
    (
        "386",
        "amd64",
        "amd64p32",
        "arm",
        "armbe",
        "arm64",
        "arm64be",
        "loong64",
        "mips",
        "mipsle",
        "mips64",
        "mips64le",
        "mips64p32",
        "mips64p32le",
        "ppc",
        "ppc64",
        "ppc64le",
        "riscv",
        "riscv64",
        "s390",
        "s390x",
        "sparc",
        "sparc64",
        "wasm",
    )
)


def platform(target):
    if is_aarch64_darwin_triple(target):
        return "darwin", "arm64"
    if is_aarch64_linux_triple(target):
        return "linux", "arm64"
    if is_x86_64_linux_triple(target):
        return "linux", "amd64"
    if is_x86_64_windows_triple(target):
        return "windows", "amd64"
    # wasm64 has no corresponding Go port. Untagged files can still be used.
    return "", ""


def filename_matches(name, system, arch):
    parts = name.partition(".")[0].split("_")[1:]
    if not parts:
        return True
    if not system and parts[-1] in _SYSTEMS | _ARCHES:
        raise ValueError("no Go build target for " + name)
    if parts[-1] in _ARCHES and parts.pop() != arch:
        return False
    return not parts or parts[-1] not in _SYSTEMS or parts[-1] == system


def _condition(expression, tags):
    """Parse both operands even when the first one already determines the result."""
    tokens = re.findall(r"[\w.]+|&&|\|\||\S", expression)
    if len(tokens) > 1000:
        raise ValueError("build expression is too large")
    tokens.append("")
    index = 0

    def take(token):
        nonlocal index
        if tokens[index] == token:
            index += 1
            return True
        return False

    def term(depth):
        nonlocal index
        negate = take("!")
        if take("("):
            if depth >= 100:
                raise ValueError("build expression is nested too deeply")
            value = disjunction(depth + 1)
            if not take(")"):
                raise ValueError("missing ')' in build expression")
        else:
            name = tokens[index]
            if not re.fullmatch(r"[\w.]+", name):
                raise ValueError("expected build tag")
            index += 1
            if name.startswith("goexperiment."):
                raise ValueError("unsupported Go experiment tag " + name)
            value = name in tags
        return value != negate

    def conjunction(depth):
        value = term(depth)
        while take("&&"):
            value = term(depth) and value
        return value

    def disjunction(depth):
        value = conjunction(depth)
        while take("||"):
            value = conjunction(depth) or value
        return value

    result = disjunction(0)
    if tokens[index]:
        raise ValueError("unexpected token in build expression: " + tokens[index])
    return result


def _header(source):
    """Only line comments before the package clause can select a file."""
    block = False
    for line in source.removeprefix("\ufeff").splitlines():
        line = line.strip()
        if not block and line.startswith("//"):
            yield line[2:]
            continue
        while line:
            if block:
                _, end, line = line.partition("*/")
                block = not end
                line = line.lstrip()
            elif line.startswith("/*"):
                line = line[2:]
                block = True
            elif line.startswith("//"):
                break
            else:
                return
        if not block:
            yield ""


def source_matches(filename, source, system, arch):
    modern, legacy, separated = [], [], 0
    for line in _header(source):
        if not line:
            separated = len(legacy)
        elif re.match(r"go:build(?:\s|$)", line):
            modern.append(line[len("go:build") :])
        elif re.match(r"\s*\+build(?:\s|$)", line):
            legacy.append(line.strip()[len("+build") :])
    if not modern and not separated:
        return True
    if not system:
        raise ValueError("no Go build target for " + filename)
    if len(modern) > 1:
        raise ValueError(filename + ": multiple //go:build lines")
    tags = {system, arch, "gc", "amd64.v1" if arch == "amd64" else "arm64.v8.0"}
    tags.update("go1." + str(n) for n in range(1, 28))
    if system in ("linux", "darwin"):
        tags.add("unix")
    # In +build lines spaces mean OR, commas mean AND, separate lines mean AND.
    conditions = modern or [
        " || ".join(part.replace(",", " && ") for part in line.split())
        for line in legacy[:separated]
    ]
    try:
        selected = True
        for expression in conditions:
            # Validate later lines even if a previous one excluded this file.
            selected = _condition(expression, tags) and selected
        return selected
    except ValueError as error:
        raise ValueError(filename + ": " + str(error)) from error
