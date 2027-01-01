"""Build scripts (Cargo Book: build scripts).

A package with a `build.rs` can ask for it to run before its crate is compiled. The script is an ordinary program of
the machine that compiles: this frontend compiles it like any other crate, and then runs it with the variables that
Cargo promises. The lines that it prints decide about options, variables and libraries of the crate.

Scripts often ask the compiler for its version, or let it compile a small probe, and some compile C code for the crate.
`RUSTC`, `CC`, `CXX` and `AR` name programs that pass such a request on to the process that runs the script: see `Tools`
and `foreign`.
"""
from __future__ import annotations

import hashlib
import json
import os
import socket
import stat
import subprocess
import sys
import tempfile
import threading

from .target import LIBRARY_VERSION, configuration
from .tokens import RustError

# The programs behind `RUSTC` and its like: they send their name, their arguments and their input over a socket and print
# the answer.
_PROGRAM = """#!%s -IS
import json, os, socket, sys
data = json.dumps([%r, sys.argv[1:], "" if "-" not in sys.argv else sys.stdin.read(), os.getcwd()]).encode()
with socket.socket(socket.AF_UNIX) as link:
    link.connect(%r)
    link.sendall(data)
    link.shutdown(socket.SHUT_WR)
    code, out, err = json.load(link.makefile("r", encoding="utf-8"))
sys.stdout.write(out)
sys.stderr.write(err)
sys.exit(code)
"""


class Tools:
    """Answers what a build script asks of `rustc`, `cc` and `ar`. `paths` has the program for each of them."""

    def __init__(self, triple, probe):
        self.triple, self.probe, self.failure = triple, probe, None
        self.directory = tempfile.TemporaryDirectory(prefix="pcc-rustc-")
        self.paths = {name: os.path.join(self.directory.name, name) for name in ("rustc", "cc", "ar")}
        address = os.path.join(self.directory.name, "socket")
        self.server = socket.socket(socket.AF_UNIX)
        self.server.bind(address)
        self.server.listen(8)
        for name, path in self.paths.items():
            with open(path, "w", encoding="utf-8") as stream:
                stream.write(_PROGRAM % (sys.executable, name, address))
            os.chmod(path, stat.S_IRWXU)
        size = threading.stack_size(256 << 20)  # A probe is compiled there, and nested code recurses deeply.
        try:
            threading.Thread(target=self.serve, daemon=True).start()
        finally:
            threading.stack_size(size)

    def serve(self):
        while True:
            try:
                link, _ = self.server.accept()
            except OSError:
                return  # It was closed.
            with link:
                try:
                    name, arguments, text, directory = json.load(link.makefile("r", encoding="utf-8"))
                    answer = {"rustc": self.answer, "cc": self.compile, "ar": self.archive}[name](
                        arguments, text, directory)
                except RustError as error:
                    answer = 1, "", "error: " + str(error) + "\n"
                except Exception as error:  # A defect of this compiler is no answer to the request.
                    self.failure = self.failure or error
                    answer = 1, "", "error: internal compiler error\n"
                link.sendall(json.dumps(answer).encode())

    def compile(self, arguments, text, directory):
        from .foreign import compiler
        return compiler(arguments, text, directory, self.triple)

    def archive(self, arguments, text, directory):
        from .foreign import archiver
        return archiver(arguments, text, directory, self.triple)

    def close(self):
        self.server.close()
        self.directory.cleanup()

    def answer(self, arguments, text, directory):
        """The exit code, the output and the errors."""
        version, commit, date = LIBRARY_VERSION
        if "--version" in arguments or "-V" in arguments or "-vV" in arguments or "-Vv" in arguments:
            first = "rustc %s (%s %s)\n" % (version, commit[:9], date)
            if any(a in arguments for a in ("-v", "--verbose", "-vV", "-Vv")):
                first += "binary: rustc\ncommit-hash: %s\ncommit-date: %s\nhost: %s\nrelease: %s\n" % (
                    commit, date, _host(self.triple), version)
            return 0, first, ""
        options, inputs, prints = {}, [], []
        at = iter(arguments)
        for argument in at:
            name, equal, value = argument.partition("=")
            if name in _VALUED:
                value = value if equal else next(at, "")
                if name == "--print":
                    prints.append(value)
                options.setdefault(name, []).append(value)
            elif not argument.startswith("-") or argument == "-":
                inputs.append(argument)
            elif argument.startswith(("-C", "-A", "-W", "-D", "-Z", "-L", "-l")):
                options.setdefault(argument[:2], []).append(argument[2:] or next(at, ""))
            else:
                return 1, "", "error: the option `" + argument + "` is not supported\n"
        triple = options.get("--target", [self.triple])[-1]
        if prints:
            found = []
            for what in prints:
                if what == "cfg":
                    found += [name if value is None else name + '="' + value + '"' for name, value in sorted(
                        configuration(triple), key=lambda option: (option[0], option[1] or ""))]
                else:
                    return 1, "", "error: `--print " + what + "` is not supported\n"
            return 0, "\n".join(found) + "\n", ""
        if len(inputs) != 1:
            return 1, "", "error: no input filename given\n"
        if inputs[0] != "-":
            with open(os.path.join(directory, inputs[0]), encoding="utf-8") as stream:
                text = stream.read()
        self.probe(text, int(options.get("--edition", ["2015"])[-1]), triple)
        name = options.get("--crate-name", ["rust_out"])[-1]
        place = os.path.join(directory, options.get("--out-dir", [""])[-1])
        for kind in options.get("--emit", ["link"])[-1].split(","):
            kind, _, file = kind.partition("=")
            ending = {"llvm-ir": ".ll", "metadata": ".rmeta", "obj": ".o", "asm": ".s", "mir": ".mir"}.get(kind)
            if ending is not None:  # A probe looks at the exit code. What it asked to write has to exist, no more.
                with open(file or os.path.join(place, name + ending), "wb"):
                    pass
        return 0, "", ""


_VALUED = {"--print", "--target", "--edition", "--crate-name", "--crate-type", "--out-dir", "--emit", "--cfg",
           "--check-cfg", "--cap-lints", "--extern", "-o", "--error-format", "--color"}


def _host(triple):
    return triple.replace("arm64-", "aarch64-", 1)


def variables(package, features, cfg, target, host, directory, tools, linked):
    """What Cargo puts into the environment of a build script."""
    found = package.environment() | {
        "OUT_DIR": directory, "TARGET": _host(target), "HOST": _host(host), "NUM_JOBS": "1",
        "RUSTC": tools["rustc"], "CC": tools["cc"], "CXX": tools["cc"], "AR": tools["ar"],
        "OPT_LEVEL": "3", "DEBUG": "false", "PROFILE": "release", "CARGO_ENCODED_RUSTFLAGS": "",
        "CARGO_CFG_FEATURE": ",".join(sorted(features)),
    }
    if "apple" in target:  # Otherwise the `cc` crate asks Xcode. The headers are those of pcc.
        found |= {"SDKROOT": os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), *[
            os.pardir] * 3, "include")), "MACOSX_DEPLOYMENT_TARGET": "11.0"}
    if package.links:
        found["CARGO_MANIFEST_LINKS"] = package.links
    for feature in features:
        found["CARGO_FEATURE_" + _upper(feature)] = "1"
    values = {}
    for name, value in cfg:
        if name != "feature":
            values.setdefault(name, []).append(value)
    for name, given in values.items():
        found["CARGO_CFG_" + _upper(name)] = ",".join(sorted(v for v in given if v is not None))
    for links, metadata in linked:
        for name, value in metadata.items():
            found["DEP_" + _upper(links) + "_" + _upper(name)] = value
    return found


def _upper(name):
    return name.upper().replace("-", "_")


def instructions(text, package):
    """What the lines of a build script say: the options `cfg`, the variables `env`, what the linker gets in `link`
    and what packages that depend on this one see, `metadata`."""
    found = {"cfg": set(), "env": {}, "link": [], "metadata": {}}
    for line in text.splitlines():
        new = line.startswith("cargo::")
        if not new and not line.startswith("cargo:"):
            continue
        name, equal, value = line[7 if new else 6:].partition("=")
        if not equal:
            raise RustError("the build script of `" + repr(package) + "` printed `" + line + "`")
        if name == "rustc-cfg":
            option, equal, given = value.partition("=")
            found["cfg"].add((option.strip(), given.strip().strip('"') if equal else None))
        elif name == "rustc-env":
            option, _, given = value.partition("=")
            found["env"][option] = given
        elif name in ("rustc-link-lib", "rustc-link-search", "rustc-link-arg", "rustc-cdylib-link-arg",
                      "rustc-link-arg-cdylib", "rustc-flags"):
            found["link"].append((name, value))
        elif name == "error":
            raise RustError("the build script of `" + repr(package) + "` failed: " + value)
        elif name == "metadata" and new:
            option, _, given = value.partition("=")
            found["metadata"][option] = given
        elif name.startswith("rustc-link-arg") or name in ("rustc-check-cfg", "rerun-if-changed",
                                                           "rerun-if-env-changed", "warning"):
            pass  # It is about other targets of the package, about checks, or about when to run the script again.
        elif new:
            raise RustError("the build script of `" + repr(package) + "` printed the unknown instruction `" + name + "`")
        else:
            found["metadata"][name] = value
    return found


class Scripts:
    """Compiles and runs the scripts. `builder` is what makes the programs of procedural macros too."""

    def __init__(self, builder, directory, probe, environment=()):
        self.builder, self.directory, self.probe, self.environment = builder, directory, probe, dict(environment)
        self.tools = None

    def output(self, graph, node):
        """What the script of a package says for the features of a node."""
        package = node.package
        if self.tools is None:
            self.tools = Tools(graph.host, self.probe)
        path = self.builder.script(graph, node)
        target = graph.host if node.host else graph.triple
        linked = [(other.package.links, graph.output(other)["metadata"])
                  for other in (*node.active.values(), *node.tools.values())
                  if other.package.links and not other.package.is_macro]
        state = hashlib.sha256(repr((path, target, sorted(node.features), linked, sorted(
            self.environment.items()))).encode()).hexdigest()[:24]
        place = os.path.join(self.directory, package.name + "-" + state)
        out = os.path.join(place, "out")
        os.makedirs(out, exist_ok=True)
        environment = dict(os.environ) | self.environment | variables(
            package, node.features, configuration(target, debug=graph.debug), target, graph.host, out,
            self.tools.paths, linked)
        done = subprocess.run([path], cwd=package.directory, env=environment, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
        if self.tools.failure is not None:
            failure, self.tools.failure = self.tools.failure, None
            raise failure
        if done.returncode:
            raise RustError("the build script of `" + repr(package) + "` failed: " + (
                done.stderr.strip() or done.stdout.strip() or "exit " + str(done.returncode)))
        found = instructions(done.stdout, package)
        found["env"]["OUT_DIR"] = out
        return found
