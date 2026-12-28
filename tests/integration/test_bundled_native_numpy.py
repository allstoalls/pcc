"""User installation of a local python-cc distribution and its verified NumPy wheel.

The local repository is visible only to the host pip that acquires python-cc.
pcc1 installs and runs the application without a host interpreter. The
CPython-hosted console script separately checks the same site's receipt.
"""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

import pytest

from scripts.ci_native_wheel_gate import _isolated_environment
from scripts.verify_nolibpython import check_native_linkage
from tests.integration.test_pcc1_hostless_distribution import _guarded_hostless_env

pytestmark = [
    pytest.mark.integration,
    pytest.mark.pcc_gate(env="PCC_BUNDLED_NUMPY_DISTRIBUTION", platforms=("darwin",)),
]


def _sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _command(cwd, env, command, timeout=120):
    run = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
    assert run.returncode == 0, (command, run.stdout[-1800:], run.stderr[-1800:])
    return run


def test_name_install_and_run_numpy_in_a_fresh_venv(tmp_path):
    distribution = Path(os.environ["PCC_BUNDLED_NUMPY_DISTRIBUTION"]).resolve(strict=True)
    wheel, = distribution.glob("python_cc-*.whl")
    with zipfile.ZipFile(wheel) as archive:
        package, = [name for name in archive.namelist() if name.startswith("pcc/runtime/wheels/")
                    and Path(name).name.startswith("numpy-") and name.endswith(".whl")]
        script, = [name for name in archive.namelist() if name.endswith(".data/scripts/pcc1")]
        with archive.open(script) as stream:
            binary_digest = hashlib.file_digest(stream, "sha256").hexdigest()
        with archive.open(package) as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
    assert package == "pcc/runtime/wheels/" + digest + "/" + Path(package).name
    version = Path(package).name.split("-")[1]

    work = tmp_path.resolve()
    home = work / "home"
    home.mkdir()
    venv = work / ".venv"
    acquisition = _isolated_environment(dict(os.environ))
    acquisition.update(HOME=str(home), PIP_NO_INDEX="1", PIP_FIND_LINKS=str(distribution),
                       PIP_NO_CACHE_DIR="1")
    for variable in ("XDG_CACHE_HOME", "XDG_DATA_HOME"):
        acquisition.pop(variable, None)
    _command(work, acquisition, [sys.executable, "-m", "venv", str(venv)])
    _command(work, acquisition, [str(venv / "bin/python3"), "-m", "pip", "install", "python-cc"])

    native = venv / "bin/pcc1"
    assert _sha256(native) == binary_digest
    check_native_linkage(native)
    host_site, = venv.glob("lib/python*/site-packages")
    bundled = host_site / package
    assert _sha256(bundled) == digest and not (host_site / "numpy").exists()
    env, forbidden = _guarded_hostless_env(work, venv)
    env["PATH"] = str(work / "host-command-guard")
    env.pop("XDG_DATA_HOME", None)
    env.pop("XDG_CACHE_HOME", None)
    if "LC_ALL" in os.environ:
        env["LC_ALL"] = os.environ["LC_ALL"]
    info = json.loads(_command(work, env, [native, "env", "info", "--json"]).stdout)
    site = Path(info["selected_site_packages"])
    cache = Path(info["cache_root"])
    tag = info["compatibility_tag"]
    assert info["selection_reason"] == "virtual-env"
    assert site == venv / ".pcc" / "environments" / tag / "site-packages"
    assert cache == home / ".cache" / "pcc" / "package-cache"
    normal = env.copy()
    normal.pop("VIRTUAL_ENV")
    user = json.loads(_command(work, normal, [native, "env", "info", "--json"]).stdout)
    assert user["selection_reason"] == "user-data" and user["compatibility_tag"] == tag
    assert Path(user["selected_site_packages"]) == (
        home / ".local" / "share" / "pcc" / "environments" / tag / "site-packages"
    )
    assert Path(user["cache_root"]) == cache
    assert _command(work, env, [native, "-V"]).stdout.strip() == "pcc " + wheel.name.split("-")[1]
    assert not (site / "numpy").exists() and not (cache / "numpy").exists()

    def install(program, environment):
        result = _command(work, environment, [program, "-m", "pip", "install", "numpy"], timeout=360)
        report = json.loads(result.stdout)
        assert report["ok"] and not report["acquisitions"]
        item, = report["installs"]
        assert item["resolved_from"] == "bundled-wheel" and item["cache_record"] is None
        assert item["artifact_sha256"] == digest and Path(item["source_path"]) == bundled
        assert item["abi_mode"] == "pcc-native" and not item["links_libpython"]
        assert Path(item["installed_path"]) == site / "numpy"
        return item

    first = install(native, env)
    assert first["install_action"] == "installed"
    files = [Path(path) for path in first["wheel_files"]]
    assert all(p.is_file() and p.is_relative_to(site) for p in files)
    extensions = [p for p in files if p.suffix == ".so"]
    assert len(extensions) == 19 and all(".pcc3-pcc_native-" in p.name for p in extensions)
    files.append(Path(first["manifest_path"]))

    def identities():
        return [(s.st_ino, s.st_mtime_ns, s.st_size) for s in map(Path.stat, files)]

    previous = identities()
    assert install(native, env)["install_action"] == "already-satisfied"
    assert previous == identities()
    assert not (host_site / "numpy").exists() and not (cache / "numpy").exists()
    assert not (cache / ".pcc-wheels" / digest).exists()

    source = work / "main.py"
    source.write_text("""import numpy as np

def main():
    matrix = np.array([[4., 1.], [2., 3.]])
    print(np.__version__)
    print((matrix @ matrix).tolist())
    target = [1., 2.]
    print(bool(np.allclose(matrix @ np.linalg.solve(matrix, target), target)))

if __name__ == "__main__":
    main()
""", encoding="utf-8")
    app = work / "matrix"
    _command(work, env, [native, source, "-o", app], timeout=720)
    check_native_linkage(app)
    run = _command(work, dict(env, DYLD_PRINT_LIBRARIES="1"), [app])
    assert run.stdout.splitlines() == [version, "[[18.0, 7.0], [14.0, 11.0]]", "True"]
    loaded = [line for line in run.stderr.splitlines() if line.startswith("dyld[")]
    for module in ("_multiarray_umath", "_umath_linalg"):
        origin, = [p for p in extensions if p.name.startswith(module + ".")]
        assert any(line.endswith(" " + str(origin)) for line in loaded), loaded
    assert not any("libpython" in line.lower() or "/python.framework/" in line.lower() for line in loaded)
    assert not forbidden.exists()

    # The console script is a CPython entry point. Test its view of this
    # installation separately from native execution and library loading.
    host = dict(acquisition, VIRTUAL_ENV=str(venv))
    for key in ("PIP_FIND_LINKS", "PIP_NO_INDEX", "PIP_NO_CACHE_DIR"):
        host.pop(key)
    assert install(venv / "bin/pcc", host)["install_action"] == "already-satisfied"
    assert previous == identities()
    print("PCC site", site, "cache", cache, "NumPy", version, "SHA-256", digest)
    print(run.stdout, end="")
