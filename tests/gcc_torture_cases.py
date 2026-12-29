from __future__ import annotations

import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import warnings
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from pcc.driver.project import TranslationUnit
from tests.owned_c_corpus import run_owned_c_corpus
from tests.worker_process import run_worker_process
from tests.corpus_execution_phases import (
    CStageResult, ExecutionPhases, PccCompileResult, run_reference_stages,
)

# GCC torture cases run under pytest-xdist and then spawn an extra worker
# process per case. A 10s budget is too tight under load and causes flaky
# false timeouts for cases that normally return a deterministic nonzero code.
DEFAULT_TIMEOUT = 20
_NATIVE_CC_FLAGS = (
    "-Wno-error=implicit-function-declaration",
    "-Wno-error=implicit-int",
)


# Pin the comparison dialect rather than inheriting the host compiler default.
# GNU17 supports C99 main fall-through and for declarations while retained
# legacy cases explicitly request GNU89. GCC 15 changed its default to GNU23:
# https://gcc.gnu.org/gcc-15/porting_to.html
# This is a language/link configuration adapter, not a DejaGnu replacement:
# https://gcc.gnu.org/onlinedocs/gccint/Directives.html
_DEFAULT_LANGUAGE_STANDARD = "-std=gnu17"
_COMMENT_OR_LITERAL = re.compile(
    r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'',
    re.DOTALL,
)
_DG_START = re.compile(r"\{\s*(dg-[a-z-]+)\b")
_OPTION_STRING = re.compile(r'\s*("(?:\\.|[^"\\])*")(.*)', re.DOTALL)


class GccTortureDirectiveWarning(UserWarning):
    """A retained corpus directive is outside this comparison adapter's scope."""


@dataclass(frozen=True)
class GccTortureComparisonOptions:
    standard: str
    link_args: tuple[str, ...]
    unmodeled_directives: tuple[str, ...] = ()
    # The reference's own spelling of the case's dialect. pcc emits a body for
    # every inline function it calls, as GNU89 does, and takes no option.
    reference_args: tuple[str, ...] = ()
    #: How many times the ordinary time GCC allows the case (dg-timeout-factor).
    timeout_factor: int = 1


def _gcc_directives(source: str):
    """Read balanced directive comments without matching C string literals."""
    for token in _COMMENT_OR_LITERAL.finditer(source):
        comment = token.group()
        if not comment.startswith(("/*", "//")):
            continue
        for start in _DG_START.finditer(comment):
            depth = 1
            quoted = False
            escaped = False
            end = start.end()
            while end < len(comment) and depth:
                char = comment[end]
                if escaped:
                    escaped = False
                elif char == "\\" and quoted:
                    escaped = True
                elif char == '"':
                    quoted = not quoted
                elif not quoted:
                    if char == "{":
                        depth += 1
                    elif char == "}":
                        depth -= 1
                end += 1
            if depth:
                raise ValueError("unterminated GCC test directive: " + start.group(1))
            yield start.group(1), comment[start.end() : end - 1].strip()


def gcc_torture_comparison_options(
    source: str, *, platform: str | None = None
) -> GccTortureComparisonOptions:
    """Share the explicit dialect and Linux libm across reference/PCC lanes.

    Only unconditional language-standard and inline options are interpreted. Target
    selectors, prerequisites and other compiler options remain visible as
    unmodeled directives; they must not become unconditional flags or implied
    qualification. Conditional standards and malformed options fail explicitly.
    Unknown standards are passed unchanged to each compiler, without fallback.
    """
    standard = _DEFAULT_LANGUAGE_STANDARD
    base_standard = None
    additional_standards = []
    unmodeled = []
    reference_args = []
    seen_options = False
    timeout_factor = 1
    for name, body in _gcc_directives(source):
        if name == "dg-timeout-factor":
            timeout_factor = int(body)
            continue
        if name not in ("dg-options", "dg-additional-options"):
            if (
                name.startswith("dg-require-")
                or name in ("dg-skip-if", "dg-xfail-if", "dg-add-options")
                or (name == "dg-do" and "target" in body)
            ):
                unmodeled.append(name + " " + body)
            continue
        match = _OPTION_STRING.fullmatch(body)
        if match is None:
            if "-std" in body or "-ansi" in body:
                raise ValueError(
                    "ambiguous GCC language-standard directive: " + name + " " + body
                )
            unmodeled.append(name + " " + body)
            continue
        options = shlex.split(shlex.split(match.group(1))[0])
        standards = []
        other_options = []
        for option in options:
            if option == "-ansi":
                standards.append("-std=c89")
            elif option.startswith("-std="):
                if not option[5:] or any(char.isspace() for char in option[5:]):
                    raise ValueError("invalid GCC language-standard option: " + option)
                standards.append(option)
            elif option == "-std":
                raise ValueError("GCC language-standard option requires -std=VALUE")
            else:
                other_options.append(option)
        if match.group(2).strip():
            if standards:
                raise ValueError(
                    "conditional GCC language-standard directive requires "
                    "target evaluation: " + name + " " + body
                )
            unmodeled.append(name + " " + body)
            continue
        if "-fgnu89-inline" in other_options:
            other_options.remove("-fgnu89-inline")
            reference_args.append("-fgnu89-inline")
        if other_options:
            unmodeled.append(name + " " + shlex.join(other_options))
        if name == "dg-options":
            if seen_options:
                raise ValueError("multiple unconditional dg-options directives are ambiguous")
            seen_options = True
            base_standard = standards[-1] if standards else None
        else:
            additional_standards.extend(standards)
    # dg-options replaces defaults; additional options are appended afterward.
    if base_standard is not None:
        standard = base_standard
    if additional_standards:
        standard = additional_standards[-1]
    target_platform = sys.platform if platform is None else platform
    link_args = ("-lm",) if target_platform.startswith("linux") else ()
    return GccTortureComparisonOptions(standard, link_args, tuple(unmodeled), tuple(reference_args), timeout_factor)


def gcc_torture_case_options(case_path: Path) -> GccTortureComparisonOptions:
    options = gcc_torture_comparison_options(_read_case_source(case_path))
    if options.unmodeled_directives:
        warnings.warn(
            f"{case_path.name}: comparison does not model GCC directives: "
            + "; ".join(options.unmodeled_directives),
            GccTortureDirectiveWarning,
            stacklevel=2,
        )
    return options


#: The platforms of gcc_torture_gaps.json, by the target of pcc on them.
GCC_TORTURE_PLATFORMS = {
    "darwin-arm64": "arm64-apple-darwin",
    "linux-arm64": "aarch64-unknown-linux-gnu",
    "linux-x86_64": "x86_64-unknown-linux-gnu",
    "windows-x86_64": "x86_64-w64-windows-gnu",
}


def gcc_torture_platform() -> str:
    machine = {"aarch64": "arm64", "amd64": "x86_64"}.get(platform.machine().lower(), platform.machine().lower())
    return {"win32": "windows"}.get(sys.platform, sys.platform) + "-" + machine


def gcc_torture_refusals(path: Path, platform_name: str) -> dict[str, str]:
    """The message of pcc's refusal for each program that it does not support on a platform."""
    return {case: gap["message"]
            for gap in json.loads(path.read_text(encoding="utf-8")) if platform_name in gap["platforms"]
            for case in gap["cases"]}


def gcc_torture_applies(case_path: Path, platform_name: str) -> bool:
    """Whether GCC runs the program on a platform. Windows has no mmap."""
    return not (platform_name.startswith("windows") and any(
        name == "dg-require-effective-target" and body.split()[0] == "mmap"
        for name, body in _gcc_directives(_read_case_source(case_path))))


def without_crash_report(stderr: str, returncode: int) -> str:
    """The output without what pcc's runtime writes when Windows ends a program
    for an exception. A reference program ends silently."""
    if returncode < 0xC0000000:
        return stderr
    return "".join(line for line in stderr.splitlines(keepends=True)
                   if not line.startswith("PCC_UNHANDLED_"))


def subprocess_env():
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    return env


def _host_cc():
    cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
    if cc is None:
        raise RuntimeError("host C compiler not found")
    return cc


_BUILTIN_LIBRARY_INCLUDE = re.compile(r'^[ \t]*#[ \t]*include[ \t]+"lib/([^"]+)"', re.MULTILINE)


@lru_cache(maxsize=None)
def gcc_torture_program(case_path: Path) -> tuple[Path, ...]:
    """The sources that GCC links into the program that runs ``case_path``.

    builtins/builtins.exp links NAME.c, NAME-lib.c and lib/main.c; none of them
    is a program. NAME-lib.c includes the other files of lib/, so the first
    program that includes such a file runs it.
    """
    directory = case_path.parent
    if directory.name == "lib" and directory.parent.name == "builtins":
        directory = directory.parent
        libraries = sorted(directory.glob("*-lib.c"))
        if case_path.name != "main.c":
            libraries = [library for library in libraries if case_path.name
                         in _BUILTIN_LIBRARY_INCLUDE.findall(_read_case_source(library))]
        name = libraries[0].stem
    elif directory.name == "builtins":
        name = case_path.stem
    else:
        return (case_path,)
    name = name.removesuffix("-lib")
    program = (directory / (name + ".c"), directory / (name + "-lib.c"),
               directory / "lib" / "main.c")
    missing = [str(source) for source in program if not source.is_file()]
    if missing:
        raise FileNotFoundError("incomplete GCC builtins program: " + ", ".join(missing))
    return program


def gcc_torture_link_args(program: tuple[Path, ...]) -> tuple[str, ...]:
    """The reference link options of a program, as builtins.exp adds them."""
    link_args = gcc_torture_case_options(program[0]).link_args
    if len(program) > 1 and sys.platform == "win32":
        # The program defines C library functions, and MinGW links them statically.
        link_args += ("-Wl,--allow-multiple-definition",)
    return link_args


def _case_timeout(program: tuple[Path, ...], timeout: int) -> int:
    return timeout * gcc_torture_case_options(program[0]).timeout_factor


def _read_case_source(case_path: Path) -> str:
    try:
        return case_path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return case_path.read_text(encoding="latin-1")


@lru_cache(maxsize=None)
def compile_native(case_path: Path, repo_root: Path, timeout: int = DEFAULT_TIMEOUT):
    cc = _host_cc()
    program = gcc_torture_program(case_path)
    options = gcc_torture_case_options(program[0])
    with tempfile.TemporaryDirectory(prefix="gcc_torture_native_compile_") as tmpdir:
        binary = Path(tmpdir) / "a.out"
        return subprocess.run(
            [
                cc, options.standard, *options.reference_args, *_NATIVE_CC_FLAGS, *map(str, program),
                "-o", str(binary), *gcc_torture_link_args(program),
            ],
            cwd=repo_root,
            env=subprocess_env(),
            capture_output=True,
            text=True,
            timeout=timeout,
        )


def run_native(case_path: Path, repo_root: Path, timeout: int = DEFAULT_TIMEOUT):
    program = gcc_torture_program(case_path)
    return _run_native_program(program, repo_root, _case_timeout(program, timeout))


@lru_cache(maxsize=None)
def _run_native_program(program: tuple[Path, ...], repo_root: Path, timeout: int):
    cc = _host_cc()
    options = gcc_torture_case_options(program[0])
    with tempfile.TemporaryDirectory(prefix="gcc_torture_native_") as tmpdir:
        objects = [Path(tmpdir) / f"{index}.o" for index in range(len(program))]
        binary = Path(tmpdir) / "a.out"
        commands = (
            *(("compile", [cc, options.standard, *options.reference_args, *_NATIVE_CC_FLAGS,
                           "-c", str(source), "-o", str(object_path)])
              for source, object_path in zip(program, objects)),
            ("link", [cc, options.standard, *map(str, objects), "-o", str(binary),
                      *gcc_torture_link_args(program)]),
            ("run", [str(binary)]),
        )
        return run_reference_stages(commands, cwd=repo_root,
                                    env=subprocess_env(), timeout=timeout)


def compile_pcc(case_path: Path, timeout: int = DEFAULT_TIMEOUT) -> PccCompileResult:
    program = gcc_torture_program(case_path)
    return _run_pcc_worker("compile", program[0], _case_timeout(program, timeout))


def run_pcc(
    case_path: Path, repo_root: Path, timeout: int = DEFAULT_TIMEOUT
) -> PccCompileResult:
    del repo_root
    program = gcc_torture_program(case_path)
    return _run_pcc_worker("run", program[0], _case_timeout(program, timeout))


def gcc_torture_units(program: tuple[Path, ...]) -> list[TranslationUnit]:
    return [TranslationUnit(source.name, str(source), _read_case_source(source))
            for source in program]


def run_native_and_pcc(
    case_path: Path,
    repo_root: Path,
    timeout: int = DEFAULT_TIMEOUT,
):
    """Run the native clang build and the pcc build concurrently.

    Both inner functions are subprocess-driven (GIL-free), so a 2-thread
    pool cuts per-test latency roughly in half. Returns (native, pcc) in
    the same order the serial callers expect.
    """
    with ThreadPoolExecutor(max_workers=2) as ex:
        f_native = ex.submit(run_native, case_path, repo_root, timeout)
        f_pcc = ex.submit(run_pcc, case_path, repo_root, timeout)
        return f_native.result(), f_pcc.result()


@lru_cache(maxsize=None)
def _run_pcc_worker(mode: str, main_source: Path, timeout: int) -> PccCompileResult:
    result = run_worker_process(
        _pcc_worker_entry,
        (mode, str(main_source), timeout),
        timeout,
    )
    if result.timed_out:
        return PccCompileResult.from_stages((
            CStageResult("worker", 124, stderr="timeout", completed=False),
        ))
    payload = result.payload
    if payload is None:
        return PccCompileResult.from_stages((CStageResult(
            "worker", 1,
            stderr=f"pcc worker exited without result (exitcode={result.exitcode})",
            completed=False,
        ),))
    return PccCompileResult.from_stages(
        CStageResult(**stage) for stage in payload["stages"]
    )


def _pcc_worker_entry(mode: str, case_path_str: str, timeout: int, conn) -> None:
    phases = ExecutionPhases()
    try:
        program = gcc_torture_program(Path(case_path_str))
        units = gcc_torture_units(program)
        directory = str(program[0].parent)
        options = gcc_torture_case_options(program[0])
        # The oracle's host -lm is supplied by PCC's own runtime in this lane.
        if options.link_args not in ((), ("-lm",)):
            raise RuntimeError("unsupported owned corpus link dependency: " + repr(options.link_args))
        cpp_args = [options.standard]
        evaluator = CEvaluator()
        if mode == "compile":
            phases.begin("compile")
            evaluator.compile_translation_units(
                units, base_dir=directory, include_dirs=[directory], cpp_args=cpp_args,
            )
            outcome = phases.complete()
        else:
            result = run_owned_c_corpus(
                evaluator, units, base_dir=directory,
                include_dirs=[directory], cpp_args=cpp_args,
                timeout=timeout, on_stage=phases.begin,
            )
            outcome = phases.complete(result)
    except Exception as exc:
        outcome = phases.fail(exc)
    finally:
        try:
            conn.send({
                "returncode": outcome.returncode,
                "stdout": outcome.stdout,
                "stderr": outcome.stderr,
                "stages": [asdict(stage) for stage in outcome.stages],
            })
        finally:
            conn.close()
