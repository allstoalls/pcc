"""Reusable skeleton for pcc-native package end-to-end gates.

One function drives the whole acquire/build/run pipeline
(docs/design/pcc-package-model.md) for ANY distribution: install it into a fresh
pcc-native site, compile a driver program with a no-libpython self-backend pcc1,
run the produced binary in isolation, and assert its output plus the absence of
any libpython / host-CPython linkage.

It is package-name agnostic on purpose: the package, the driver source, and the
expected output are parameters, and there is no per-package branching. The
pure-Python ``wheel`` gate uses it to prove the mechanism is generic (a second,
unrelated distribution flows through the same pipeline as numpy); the numpy gate
also uses this helper with a prebuilt site and a pinned extension.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Literal

from scripts.bootstrap_parity import native_environment
from scripts.verify_nolibpython import check_native_linkage

REPO = Path(__file__).resolve().parents[2]


def pcc1_binary() -> Path:
    env_path = os.environ.get("PCC1_BINARY")
    if env_path:
        return Path(env_path)
    return REPO / "build" / "bootstrap" / "pcc1"


def install_pcc_native(
    pcc1: Path,
    package: str,
    *,
    find_links,
    target: Path,
    timeout: int = 300,
) -> dict:
    """Install ``package`` into ``target`` as a pcc-native site.

    Drive the compiled pcc1's own local pip shim.  This is the literal code path
    documented by the package model, including pcc1's native source builder;
    calling the host ``install_package`` helper here used to bypass that layer
    and made the E2E skeleton incapable of proving a C-extension source build.
    No index/network: resolution is local (direct path / ``find_links``) only.
    """
    cache = target.parent / "package-cache"
    command = [
        str(pcc1),
        "-m",
        "pip",
        "install",
        package,
        "--no-index",
        "--abi",
        "pcc-native",
        "--target",
        str(target),
        "--cache-dir",
        str(cache),
    ]
    for link in find_links:
        command.extend(["--find-links", str(link)])
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_HOST_PYTHON"] = "/usr/bin/false"
    env["PCC_HOST_PCC"] = "/usr/bin/false"
    proc = subprocess.run(
        command,
        cwd=REPO,
        text=True,
        capture_output=True,
        timeout=timeout,
        env=env,
    )
    try:
        report = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(
            f"pcc1 installer returned non-JSON for {package!r} "
            f"(exit {proc.returncode}):\n{proc.stdout}\n{proc.stderr}"
        ) from exc
    assert proc.returncode == 0 and report.get("ok"), (
        f"pcc1 pcc-native install of {package!r} failed (exit {proc.returncode}):\n"
        f"{proc.stdout}\n{proc.stderr}"
    )
    return report


def compile_run_assert_no_libpython(
    compiler: Path | Literal["pcc0"],
    tmp_path: Path,
    *,
    driver_src: str,
    expected_stdout: str,
    compile_site: str,
    label: str = "package",
    runtime_site: str = "",
    compile_timeout: int = 600,
    run_timeout: int = 120,
    expected_extensions: tuple[Path, ...] = (),
) -> dict:
    """Build from the requested site and run with host tools disabled.

    The caller selects either pcc0 or a specific native compiler. A missing
    pcc1 is a failure. On Darwin the loader trace also identifies the exact
    extensions used by a program when the caller supplies them.
    """
    main = tmp_path / "driver.py"
    main.write_text(driver_src, encoding="utf-8")
    app = tmp_path / "app"
    env = dict(
        os.environ, PCC_PACKAGE_SITE=compile_site,
        PCC_NO_AUTO_PCC1="1", PCC_OWNED_STDLIB_ONLY="1",
    )
    if compiler == "pcc0":
        command = [sys.executable, "-m", "pcc"]
    else:
        executable = compiler.resolve(strict=True)
        check_native_linkage(executable)
        command = [str(executable)]
        env = native_environment(env, tmp_path)
        env["PYTHONPATH"] = ""
    build = subprocess.run(
        [*command, "--backend", "self", "--ir-scaffold=on", "--no-cache", str(main), "-o", str(app)],
        cwd=REPO, env=env, capture_output=True, text=True, timeout=compile_timeout,
    )
    assert build.returncode == 0, (compiler, label, build.stdout, build.stderr)
    assert app.is_file(), f"{compiler} produced no binary for {label!r}"
    check_native_linkage(app)

    isolated = native_environment({"PYTHONPATH": "", "PCC_PACKAGE_SITE": runtime_site}, tmp_path)
    trace_loads = sys.platform == "darwin" and bool(expected_extensions)
    if trace_loads:
        isolated["DYLD_PRINT_LIBRARIES"] = "1"
    result = subprocess.run(
        [str(app)], cwd=tmp_path, env=isolated, capture_output=True, text=True, timeout=run_timeout,
    )
    assert result.returncode == 0, (compiler, label, result.stdout, result.stderr)
    assert result.stdout == expected_stdout + "\n", (compiler, label, result.stdout)
    if trace_loads:
        loaded = [line for line in result.stderr.splitlines() if line.startswith("dyld[")]
        for extension in expected_extensions:
            assert any(line.endswith(" " + str(extension)) for line in loaded), result.stderr
        assert not any("libpython" in line.lower() or "/python.framework/" in line.lower()
                       for line in loaded), loaded
    if expected_extensions:
        diagnostics = [line for line in result.stderr.splitlines()
                       if not (trace_loads and line.startswith("dyld["))]
        assert not diagnostics, diagnostics
    return {"app": app}


def run_package_e2e(
    pcc1: Path,
    tmp_path: Path,
    *,
    package: str,
    find_links,
    driver_src: str,
    expected_stdout: str,
    compile_site_extra=(),
    runtime_site="",
    compile_timeout: int = 600,
    run_timeout: int = 120,
) -> dict:
    """Install ``package`` pcc-native, then compile+run ``driver_src`` via pcc1.

    The full skeleton: acquire/build (install into a fresh site) + the shared
    run layer (``compile_run_assert_no_libpython``). The numpy gate reuses that
    same run layer directly against a prebuilt site.
    """
    site = tmp_path / "site"
    install = install_pcc_native(
        pcc1,
        package,
        find_links=find_links,
        target=site,
        timeout=compile_timeout,
    )
    assert install.get("ok"), f"pcc-native install of {package!r} failed: {install}"

    compile_site = os.pathsep.join([str(site), *(str(p) for p in compile_site_extra)])
    result = compile_run_assert_no_libpython(
        pcc1,
        tmp_path,
        driver_src=driver_src,
        expected_stdout=expected_stdout,
        compile_site=compile_site,
        label=package,
        runtime_site=runtime_site,
        compile_timeout=compile_timeout,
        run_timeout=run_timeout,
    )
    result["site"] = site
    result["install"] = install
    return result
