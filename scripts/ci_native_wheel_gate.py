"""Install one locally built platform wheel and execute its native compiler.

The wheel build itself is a separate CI step. A platform without a complete
native pcc1 must fail that step; this gate never substitutes the host launcher.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib
import venv
import zipfile


# Per distribution file, as granted in https://github.com/pypi/support/issues/12429
PYPI_FILE_LIMIT = 300 * 1024 * 1024

RELEASE_TARGETS = {
    "macos-arm64": ("macosx_12_0_arm64", "arm64-apple-darwin"),
    "linux-x86_64": ("manylinux_2_17_x86_64", "x86_64-unknown-linux-gnu"),
    "linux-aarch64": ("manylinux_2_17_aarch64", "aarch64-unknown-linux-gnu"),
    "windows-x86_64": ("win_amd64", "x86_64-pc-windows-msvc"),
}


_RUNTIME_ARCHIVE = "pcc/runtime/libpy_runtime_pcc_py.a"
_RUNTIME_ABI_SOURCE = "pcc/runtime/py/py_abi_constants.py"
_REQUIRED_RUNTIME_MEMBERS = (
    _RUNTIME_ARCHIVE,
    _RUNTIME_ARCHIVE + ".provenance.json",
    _RUNTIME_ARCHIVE + ".capi_syms",
    _RUNTIME_ARCHIVE + ".target",
    _RUNTIME_ARCHIVE + ".wheel",
    _RUNTIME_ABI_SOURCE,
)


def _wheel_abi_source_sha256(archive: zipfile.ZipFile) -> str:
    """Require the canonical owned runtime payload and its ABI source.

    The build hook owns these five archive member names. No substitute,
    duplicate or missing ABI source can qualify through the install gate.
    Native compile/execute and the archive's usual provenance checks remain
    separate requirements.
    """
    names = archive.namelist()
    for name in _REQUIRED_RUNTIME_MEMBERS:
        if names.count(name) != 1:
            raise RuntimeError(f"wheel must contain exactly one {name}")
    return hashlib.sha256(archive.read(_RUNTIME_ABI_SOURCE)).hexdigest()


def _release_version() -> str:
    project = Path(__file__).resolve().parents[1] / "pyproject.toml"
    return tomllib.loads(project.read_text(encoding="utf-8"))["project"]["version"]


def _verify_release_set(directory: Path, version: str) -> None:
    expected = {f"python_cc-{version}.tar.gz"}
    expected.update(f"python_cc-{version}-py3-none-{tag}.whl" for tag, _ in RELEASE_TARGETS.values())
    actual = {path.name for path in directory.iterdir() if path.is_file()}
    if actual != expected:
        raise RuntimeError(f"release files differ: missing={sorted(expected - actual)}, "
                           f"unexpected={sorted(actual - expected)}")
    for name in sorted(expected):
        path = directory / name
        size = path.stat().st_size
        if size > PYPI_FILE_LIMIT:
            raise RuntimeError(f"{name} is {size} bytes, exceeds PyPI file limit of {PYPI_FILE_LIMIT} bytes")
        with path.open("rb") as stream:
            print(hashlib.file_digest(stream, "sha256").hexdigest(), name, f"bytes={size}")


def _verify_release_wheel(archive: zipfile.ZipFile, platform: str, version: str,
                          tags: list[str], stage1: Path) -> None:
    tag, target = RELEASE_TARGETS[platform]
    expected = f"py3-none-{tag}"
    prefix = f"python_cc-{version}"
    if tags != [expected] or Path(archive.filename).name != f"{prefix}-{expected}.whl":
        raise RuntimeError(f"expected {prefix} wheel tagged {expected}, found {tags!r}")
    binary = "pcc1.exe" if platform == "windows-x86_64" else "pcc1"
    scripts = [name for name in archive.namelist()
               if name.endswith((".data/scripts/pcc1", ".data/scripts/pcc1.exe"))]
    if scripts != [f"{prefix}.data/scripts/{binary}"]:
        raise RuntimeError(f"unexpected native compiler entries: {scripts!r}")
    with archive.open(scripts[0]) as bundled, stage1.open("rb") as original:
        if hashlib.file_digest(bundled, "sha256").digest() != hashlib.file_digest(original, "sha256").digest():
            raise RuntimeError("wheel compiler differs from the admitted Stage1")
    runtime = "pcc/runtime/libpy_runtime_pcc_py.a"
    library = f"pcc/runtime/library/{target}.pcl"
    with archive.open(library) as stream, stage1.open("rb") as original:
        header = stream.readline(4096).decode("ascii").split("\t")
        native = hashlib.file_digest(original, "sha256").hexdigest()
    if header[2] != target or native not in header[3].split(","):
        raise RuntimeError(f"{library} belongs to another compiler or target")
    manifest = json.loads(archive.read(runtime + ".provenance.json"))
    if manifest.get("target_triple") != target:
        raise RuntimeError(f"wheel runtime does not target {target}")


def _run(command: list[str], *, cwd: Path, env: dict[str, str], timeout: int,
         executable: Path | None = None) -> str:
    result = subprocess.run(
        command,
        executable=None if executable is None else str(executable),
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"command failed ({result.returncode}): {command!r}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result.stdout


def _installed_command(venv_root: Path, name: str) -> Path:
    bin_dir = venv_root / ("Scripts" if os.name == "nt" else "bin")
    candidates = (
        [bin_dir / f"{name}.exe", bin_dir / name]
        if os.name == "nt"
        else [bin_dir / name]
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise RuntimeError(f"installed wheel has no {name} command in {bin_dir}")


def _isolated_environment(source: dict[str, str]) -> dict[str, str]:
    """Do not let checkout routing or pip configuration select the test subject."""
    environment = {
        name: value
        for name, value in source.items()
        if not name.upper().startswith(("PCC_", "PYTHON", "PIP_"))
        and name.upper() != "VIRTUAL_ENV"
    }
    environment["PYTHONNOUSERSITE"] = "1"
    environment["PIP_CONFIG_FILE"] = os.devnull
    return environment


def _installed_identity(
    python: Path,
    venv_root: Path,
    *,
    cwd: Path,
    env: dict[str, str],
    wheel_version: str,
    abi_source_sha256: str,
) -> tuple[tuple[int, int, int], Path]:
    probe = (
        "import importlib.metadata, importlib.util, hashlib, json, pcc\n"
        "from pathlib import Path\n"
        "from pcc.driver import python_target\n"
        "distribution = importlib.metadata.distribution('python-cc')\n"
        "runtime = importlib.util.find_spec('pcc.runtime')\n"
        "runtime_py = importlib.util.find_spec('pcc.runtime.py') if runtime else None\n"
        "abi = importlib.util.find_spec('pcc.runtime.py.py_abi_constants') if runtime_py else None\n"
        "abi_source = abi.origin if abi else None\n"
        "def locations(spec):\n"
        "    return list(spec.submodule_search_locations or []) if spec else []\n"
        "print(json.dumps({"
        "'package': pcc.__file__, "
        "'target_module': python_target.__file__, "
        "'distribution_root': str(distribution.locate_file('')), "
        "'runtime_locations': locations(runtime), "
        "'runtime_py_locations': locations(runtime_py), "
        "'abi_source': abi_source, "
        "'abi_source_sha256': hashlib.sha256(Path(abi_source).read_bytes()).hexdigest() if abi_source else None, "
        "'version': distribution.version, "
        "'target': python_target.PYTHON_TARGET_VERSION_INFO}))\n"
    )
    identity = json.loads(_run(
        [str(python), "-I", "-c", probe], cwd=cwd, env=env, timeout=30,
    ))
    root = venv_root.resolve()
    for field in ("package", "target_module", "distribution_root"):
        if not Path(identity[field]).resolve().is_relative_to(root):
            raise RuntimeError(f"installed-wheel {field} escaped its venv: {identity[field]}")
    installed_root = Path(identity["distribution_root"]).resolve()
    for field, relative in (("runtime_locations", "pcc/runtime"),
                            ("runtime_py_locations", "pcc/runtime/py")):
        locations = identity[field]
        if (not isinstance(locations, list) or len(locations) != 1
                or Path(locations[0]).resolve() != installed_root / relative):
            raise RuntimeError(f"installed-wheel {field} differs from its distribution: {locations!r}")
    abi_source = identity["abi_source"]
    if (not abi_source or Path(abi_source).resolve() != installed_root / _RUNTIME_ABI_SOURCE
            or identity["abi_source_sha256"] != abi_source_sha256):
        raise RuntimeError("installed-wheel runtime ABI source differs from the wheel")
    if identity["version"] != wheel_version:
        raise RuntimeError(
            f"installed distribution version {identity['version']!r} "
            f"does not match wheel {wheel_version!r}"
        )
    target = identity["target"]
    if (
        not isinstance(target, list)
        or len(target) != 3
        or any(type(part) is not int or part < 0 for part in target)
    ):
        raise RuntimeError(f"invalid installed Python target version: {target!r}")
    print("installed identity=" + json.dumps(identity, sort_keys=True), flush=True)
    return tuple(target), installed_root / "pcc"


def _compile_environment(environment, path, number, program, verified_package):
    result = {name: value for name, value in environment.items()
              if name.upper() != "PCC_WHEEL_OBSERVE_PACKAGE"}
    result["PATH"] = path
    if number == 0 and program.suffix == ".py":
        # An equality witness only; never set a source/package routing variable.
        result["PCC_WHEEL_OBSERVE_PACKAGE"] = str(verified_package)
    return result


def main() -> None:
    if len(sys.argv) == 3 and sys.argv[1] == "--release-set":
        _verify_release_set(Path(sys.argv[2]), _release_version())
        return
    if len(sys.argv) != 2:
        raise SystemExit("usage: ci_native_wheel_gate.py [--release-set] DIRECTORY")
    wheels = sorted(Path(sys.argv[1]).resolve().glob("python_cc-*.whl"))
    if len(wheels) != 1:
        raise RuntimeError(f"expected one python-cc wheel, found {wheels!r}")
    wheel = wheels[0]
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
        abi_source_sha256 = _wheel_abi_source_sha256(archive)
        wheel_metadata = [name for name in names if name.endswith(".dist-info/WHEEL")]
        if len(wheel_metadata) != 1:
            raise RuntimeError("wheel must contain exactly one WHEEL metadata file")
        metadata_name = wheel_metadata[0].removesuffix("WHEEL") + "METADATA"
        from email.parser import Parser

        metadata = Parser().parsestr(archive.read(metadata_name).decode("utf-8"))
        versions = metadata.get_all("Version", [])
        if len(versions) != 1 or not versions[0].strip():
            raise RuntimeError("wheel must declare exactly one distribution version")
        wheel_version = versions[0].strip()
        tags = [
            line.removeprefix("Tag: ")
            for line in archive.read(wheel_metadata[0]).decode("utf-8").splitlines()
            if line.startswith("Tag: ")
        ]
        platform = os.environ.get("PCC_RELEASE_PLATFORM")
        if platform:
            if wheel_version != _release_version():
                raise RuntimeError("wheel version differs from the source candidate")
            _verify_release_wheel(archive, platform, wheel_version, tags, Path(os.environ["PCC_BUILD_PCC1"]))
    if not tags:
        raise RuntimeError("wheel metadata has no compatibility tag")
    if sys.platform.startswith("linux") and not any(
        tag.rsplit("-", 1)[-1].startswith(("manylinux", "musllinux")) for tag in tags
    ):
        raise RuntimeError(
            f"Linux wheel has no portable manylinux/musllinux tag: {tags!r}"
        )
    if not any(name.endswith((".data/scripts/pcc1", ".data/scripts/pcc1.exe")) for name in names):
        raise RuntimeError("wheel does not contain its native pcc1 script")

    with wheel.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    print(
        f"wheel={wheel.name} bytes={wheel.stat().st_size} sha256={digest}", flush=True
    )
    with TemporaryDirectory(prefix="pcc-native-wheel-ci-") as temp:
        root = Path(temp)
        venv_root = root / "venv"
        venv.EnvBuilder(with_pip=True).create(venv_root)
        python = _installed_command(venv_root, "python")
        environment = _isolated_environment(dict(os.environ))
        _run(
            [
                str(python),
                "-I",
                "-m",
                "pip",
                "install",
                "--no-index",
                "--no-deps",
                str(wheel),
            ],
            cwd=root,
            env=environment,
            timeout=180,
        )
        target_version, verified_package = _installed_identity(
            python, venv_root, cwd=root, env=environment, wheel_version=wheel_version,
            abi_source_sha256=abi_source_sha256,
        )
        host = _installed_command(venv_root, "pcc")
        native = _installed_command(venv_root, "pcc1")
        _run([str(host), "--help"], cwd=root, env=environment, timeout=30)
        _run([str(native), "--help"], cwd=root, env=environment, timeout=30)

        source = root / "main.py"
        source.write_text(
            "import sys\n\n"
            "def add(left: int, right: int) -> int:\n"
            "    return left + right\n\n"
            "print(add(20, 22))\n"
            "print(sys.version_info[:3])\n",
            encoding="utf-8",
        )
        c_source = root / "main.c"
        c_source.write_text(
            "#include <stdio.h>\n\n"
            "int main(void) {\n"
            '    printf("%d\\n", 20 + 22);\n'
            "    return 0;\n"
            "}\n",
            encoding="utf-8",
        )
        environment["PCC_HOST_PYTHON"] = str(root / "no-host-python")
        environment["PCC_RUNTIME_CC"] = str(root / "no-host-compiler")
        programs = [(source, "42\n" + str(target_version) + "\n"), (c_source, "42\n")]
        # By its path, by its bare name as a shell passes it for a command on
        # PATH, and through the link that a tool installer creates elsewhere.
        launches = [(native, str(native)), (native, native.name)]
        if os.name != "nt":
            links = root / "links"
            links.mkdir()
            (links / native.name).symlink_to(native)
            launches.append((links / native.name, native.name))
        for number, (executable, name) in enumerate(launches):
            path = os.pathsep.join([str(executable.parent), environment.get("PATH", "")])
            for program, expected in programs:
                output = root / f"{program.suffix[1:]}{number}{'.exe' if os.name == 'nt' else ''}"
                _run([name, str(program), "-o", str(output)], cwd=root, executable=executable,
                     env=_compile_environment(environment, path, number, program, verified_package),
                     timeout=600)
                if not output.is_file():
                    raise RuntimeError(
                        "installed pcc1 returned success without a native output"
                    )
                stdout = _run([str(output)], cwd=root, env=environment, timeout=30)
                if stdout != expected:
                    raise RuntimeError(f"native {program.name} printed {stdout!r}, expected {expected!r}")
        if os.name != "nt":
            # The compiler's own tools are part of the executable.
            report = json.loads(_run([str(native), "inspect", str(output), "--json"], cwd=root,
                                     env=environment, timeout=60))
            if report["kind"] != "executable" or any(
                "libpython" in dependency["name"] for dependency in report["declared_dependencies"]
            ):
                raise RuntimeError(f"unexpected inspection of a native program: {report!r}")
    print("installed pcc and pcc1: native compile and execution passed", flush=True)


if __name__ == "__main__":
    main()
