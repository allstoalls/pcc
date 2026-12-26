"""Host-development C, C++ and archive drivers for the PCC Meson adapter.

Unsupported options are errors. These commands never delegate target code to
an external compiler, assembler, linker, archiver or math library.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import os
from pathlib import Path
import sys
import tempfile


_SOURCE = {"c": (".c",), "cpp": (".cc", ".cpp", ".cxx", ".C", ".c++")}
_LINUX_X86_64 = "x86_64-unknown-linux-gnu"
_LINUX_ARM64 = "aarch64-unknown-linux-gnu"


def release() -> str:
    import tomllib
    root = Path(__file__).resolve().parents[2]
    config = root / "pyproject.toml"
    if config.is_file():
        project = tomllib.loads(config.read_text(encoding="utf-8"))["project"]
        if project["name"] != "python-cc":
            raise ValueError("invalid PCC source release metadata")
        return project["version"]
    from importlib.metadata import version
    return version("python-cc")


def banner(tool: str) -> str:
    if tool in _SOURCE:
        return f"PCC {tool} compiler {release()}"
    if tool == "ar":
        return f"PCC indexed archiver {release()}"
    raise ValueError("expected a PCC c, cpp or ar tool")


def _protect_output(output: Path, inputs) -> None:
    for path in inputs:
        if output.resolve() == path.resolve() or (output.exists() and path.exists() and output.samefile(path)):
            raise ValueError(f"compiler output aliases protected input: {path}")
    if output.is_symlink():
        raise ValueError("refusing to replace a symbolic-link output")


@contextmanager
def _product(output: Path, files):
    protected = list(files)
    runtime = os.environ.get("PCC_RUNTIME_ARCHIVE")
    if runtime:
        protected.append(Path(runtime))
    _protect_output(output, protected)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".pcc-meson-") as directory:
        draft = Path(directory) / "product"
        yield draft
        if not draft.is_file() or not draft.stat().st_size:
            raise ValueError("PCC produced no output")
        _protect_output(output, protected)
        os.replace(draft, output)


def _target() -> str:
    from pcc.frontends.python.pipeline_targets import host_target_triple
    target = host_target_triple()
    if target not in (_LINUX_X86_64, _LINUX_ARM64):
        raise ValueError("PCC Meson requires native Linux x86-64 or arm64")
    return target


def archive(args) -> None:
    from pcc.backend.ar_writer import write_archive
    from pcc.backend.elf_x86_64 import EM_AARCH64, EM_X86_64

    machine, arch = {
        _LINUX_X86_64: (EM_X86_64, "x86-64"),
        _LINUX_ARM64: (EM_AARCH64, "arm64"),
    }[_target()]
    if len(args) < 2 or args[0] != "--create" or any(x.startswith("-") for x in args[1:]):
        raise ValueError("PCC ar requires --create OUTPUT [OBJECT ...]")
    output = Path(args[1]); objects = [Path(name) for name in args[2:]]
    with _product(output, objects) as draft:
        members = []
        for path in objects:
            data = path.read_bytes()
            # The writer performs the complete ET_REL validation and builds its
            # symbol index from definitions, not a supplied name/sidecar list.
            if (data[:7] != b"\x7fELF\x02\x01\x01" or data[18:20] != machine.to_bytes(2, "little")):
                raise ValueError(f"not a Linux {arch} ELF object: {path}")
            members.append((path.name, data))
        draft.write_bytes(write_archive(members))


@dataclass(frozen=True)
class _Invocation:
    flags: list[str]
    names: list[str]
    # Stock Meson sends preprocessed tokens to stdout, not to an object path.
    output: Path | None
    object_only: bool
    level: int
    pic: bool = False
    depfile: Path | None = None
    dep_target: str | None = None

    @property
    def inputs(self):
        return [Path(name) for name in self.names]


def _parse(lang, args):
    if lang not in _SOURCE:
        raise ValueError("expected explicit c or cpp language")
    flags, inputs = [], []
    output, obj, level = None, False, 0
    preprocess = no_markers = pic = dependency_mode = False
    depfile = dep_target = None
    operands = {"-I", "-D", "-U", "-isystem", "-include"}
    dialect = "-std=" + ("c11" if lang == "c" else "c++17")
    sequence = iter(args)
    last_category = 0
    for arg in sequence:
        if arg == "-c":
            if obj:
                raise ValueError("duplicate -c")
            obj = True
        elif arg == "-MD":
            if dependency_mode:
                raise ValueError("duplicate -MD")
            dependency_mode = True
        elif arg in ("-MF", "-MQ"):
            value = next(sequence, None)
            if not value:
                raise ValueError("missing operand for " + arg)
            if arg == "-MF":
                if depfile is not None:
                    raise ValueError("duplicate -MF")
                depfile = Path(value)
            else:
                if dep_target is not None:
                    raise ValueError("duplicate -MQ")
                dep_target = value
        elif arg == "-fPIC":
            pic = True
        elif arg == "-E":
            preprocess = True
        elif arg == "-P":
            no_markers = True
        elif arg == "-o" or arg in operands:
            value = next(sequence, None)
            if not value:
                raise ValueError("missing operand for " + arg)
            if arg == "-o":
                if output is not None:
                    raise ValueError("duplicate -o")
                output = Path(value)
            else:
                flags.extend((arg, value))
        elif arg.startswith(("-I", "-D", "-U")) or arg in ("-nostdinc", dialect):
            flags.append(arg)
        elif arg in ("-O0", "-O1", "-O2", "-O3"):
            level = int(arg[-1])
        elif arg.startswith("-"):
            raise ValueError(f"unsupported PCC {lang} option: {arg}")
        else:
            path = Path(arg)
            if path.suffix in _SOURCE[lang]:
                category = 0
            elif path.suffix in (".o", ".a"):
                category = 1 if path.suffix == ".o" else 2
            else:
                raise ValueError(f"unsupported PCC {lang} input: {arg}")
            if category < last_category:
                raise ValueError("PCC requires sources, then objects, then archives in their original order")
            last_category = category
            inputs.append(arg)
    if dependency_mode or depfile is not None or dep_target is not None:
        if not dependency_mode or not obj or depfile is None or preprocess or no_markers:
            raise ValueError("PCC dependency recording requires -MD -MF DEPFILE with compile-only -c")
    if pic and not obj:
        raise ValueError("PCC -fPIC requires compile-only -c (shared linking is not enabled)")
    if pic:
        flags = ["-D__PIC__=2", "-D__pic__=2", *flags]
    if not inputs:
        raise ValueError("no compiler inputs")
    first = Path(inputs[0])
    if preprocess or no_markers:
        # Do not ignore -P during compilation, replace linking with preprocessing,
        # synthesize GCC line markers, or overwrite a file named by -o.
        if not (preprocess and no_markers) or obj or output is not None:
            raise ValueError("PCC Meson preprocessing requires -E -P to stdout, without -c or -o")
        if len(inputs) != 1 or first.suffix not in _SOURCE[lang]:
            raise ValueError("preprocess-only requires one source of the selected language")
        return _Invocation(flags, inputs, None, False, level)
    if obj and (len(inputs) != 1 or first.suffix not in _SOURCE[lang]):
        raise ValueError("compile-only requires one source of the selected language")
    return _Invocation(flags, inputs, output or (first.with_suffix(".o") if obj else Path("a.out")), obj, level, pic, depfile, dep_target)


def parse(lang, args):
    """Return flags, input paths, destination, object-only flag and optimization level."""
    req = _parse(lang, args)
    return req.flags, req.inputs, req.output, req.object_only, req.level


def _depfile_token(value: str) -> str:
    # The finite make/Ninja format need not accept arbitrary control characters
    # or backslashes, whose escaping differs between consuming parsers.
    if any(char in value for char in "\r\n\t\\"):
        raise ValueError("dependency path contains an unsupported character")
    return value.replace("$", "$$").replace("#", "\\#").replace(" ", "\\ ").replace(":", "\\:")


def _write_depfile(path: Path, target: str, dependencies: list[str], protected) -> None:
    row = _depfile_token(target) + ": " + " ".join(
        _depfile_token(name) for name in dict.fromkeys(dependencies)
    ) + "\n"
    with _product(path, protected) as draft:
        draft.write_bytes(os.fsencode(row))


def _preprocess_stdout(lang, name, flags, target):
    from pcc.driver.project import _collect_input_units

    if not Path(name).is_file():
        raise ValueError("missing compiler input: " + name)
    # Do not resolve a symlinked source before searching for its quoted headers.
    # Keep the command-line spelling (even ./) for the main file's __FILE__.
    (unit,), directory = _collect_input_units(os.path.abspath(name))
    if lang == "cpp":
        from pcc.frontends.cpp.driver import preprocess_cpp
        result = preprocess_cpp(unit.source, base_dir=directory, cpp_args=flags, target_triple=target,
                                source_name=name, line_markers=False)
    else:
        from pcc.frontends.c.preprocessor_compat import _OWNED_C_EXTENSION_COMPAT_DEFINES
        from pcc.frontends.c.preprocessor import preprocess
        result = preprocess(unit.source, base_dir=directory,
                            cpp_args=[*_OWNED_C_EXTENSION_COMPAT_DEFINES, *flags],
                            target_triple=target, source_name=name)
    # A successfully preprocessed empty TU is valid. Do not parse, link, or
    # write anything (including partial stdout) before all directives succeed.
    sys.stdout.write(result)
    if result and not result.endswith("\n"):
        sys.stdout.write("\n")
    return 0


@contextmanager
def _owned_selection():
    # In particular, PCC_SELF_OBJ can explicitly select a host assembler in the
    # general-purpose frontend. This adapter must reject, not inherit or mask,
    # an incompatible selection, including invocations made outside Meson.
    expected = {"PCC_SELF_OBJ": "pcc", "PCC_SELF_LINK": "pcc", "PCC_IR_TO_OBJ_EMITTER": "pcc",
                "PCC_RUNTIME_BUILD": "owned", "PCC_RUNTIME_CC": "pcc", "PCC_RUNTIME_HIGH": "py"}
    root = Path(__file__).resolve().parents[2]
    for key, target in (("PCC_SOURCE_ROOT", root), ("PCC_REPO_ROOT", root), ("PCC_RUNTIME_DIR", root / "pcc/runtime")):
        if key in os.environ and Path(os.environ[key]).resolve() != target:
            raise ValueError(f"PCC Meson refuses alternate {key} source identity")
    for key, wanted in expected.items():
        if key in os.environ and os.environ[key] != wanted:
            raise ValueError(f"PCC Meson requires {key}={wanted}")
    added = [key for key in expected if key not in os.environ]
    try:
        for key in added:
            os.environ[key] = expected[key]
        yield
    finally:
        for key in added:
            del os.environ[key]


def run(tool, args):
    with _owned_selection():
        return _run(tool, args)


def _run(tool, args):
    if list(args) == ["--version"]:
        print(banner(tool)); return 0
    if tool == "ar":
        archive(args); return 0
    req = _parse(tool, args)
    target = _target()
    if req.output is None:
        return _preprocess_stdout(tool, req.names[0], req.flags, target)
    flags, inputs, output, obj, level = req.flags, req.inputs, req.output, req.object_only, req.level
    from pcc.driver.project import _collect_input_units
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    ev = CEvaluator(backend="self", target_triple=target)
    runtime = None
    if not obj:
        if not os.environ.get("PCC_RUNTIME_ARCHIVE"):
            raise ValueError("PCC Meson linking requires a current explicit PCC_RUNTIME_ARCHIVE")
        runtime = ev.validate_owned_freestanding_request()
    with _product(output, inputs + ([req.depfile] if req.depfile is not None else [])) as draft:
        units, objects, archives = [], [], []
        for path in inputs:
            if not path.is_file():
                raise ValueError("missing compiler input: " + str(path))
            if path.suffix == ".o":
                objects.append(str(path))
            elif path.suffix == ".a":
                archives.append(str(path))
            else:
                # The public source loader preserves the requested spelling of
                # symlinked TUs for relative includes and uses surrogateescape.
                selected, _ = _collect_input_units(os.path.abspath(path))
                units.extend(selected)
        if units:
            dependencies = [os.path.abspath(req.names[0])] if req.depfile is not None else None
            compiled = ev.compile_translation_units(units, use_system_cpp=False, use_compile_cache=False,
                                                      cpp_args=flags, frontend_opt_level=level,
                                                      dependencies=dependencies)
            if obj:
                ev.emit_compiled_units(compiled, emit_obj=str(draft), optimize=level, pic=req.pic)
                if req.depfile is not None:
                    headers = [Path(filename) for filename in dependencies]
                    _protect_output(output, headers)
                    _write_depfile(req.depfile, req.dep_target or str(output), dependencies,
                                   [output, *headers])
            else:
                ev.emit_executable(compiled, str(draft), optimize=level, link_args=objects + archives,
                                   freestanding_libc=True)
        else:
            from pcc.backend.owned_elf_link import link_inputs
            link_inputs(output=str(draft), target=target, objects=objects, archives=[*archives, str(runtime)])
    return 0


def main():
    try:
        if len(sys.argv) < 2:
            raise ValueError("missing explicit compiler language or ar")
        return run(sys.argv[1], sys.argv[2:])
    except Exception as err:
        print(f"pcc: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
