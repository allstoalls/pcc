"""What the tests of `pcc.frontends.go.program` share.

The compiler reads the sources of Go's own library: `ROOT` is the directory `src` of builds.LIBRARY_VERSION, from
PCC_GO_LIBRARY or a toolchain in a module store. pcc compiles those files, no Go toolchain takes part. The tests then
compare with what the toolchain beside the library makes of the same program.
"""
import glob
import os
import subprocess
import sys
from pathlib import Path

from pcc.frontends.go.program import builds
from tests.go.reference_build_cache import REFERENCE_BUILD_SECONDS, reference_build_slot

PROGRAMS = Path(__file__).parent / "programs"
HOST_RUNS_TARGET = sys.platform == "darwin" and os.uname().machine == "arm64"


def _roots():
    chosen = os.environ.get("PCC_GO_LIBRARY")
    if chosen:
        return [chosen]
    if os.environ.get("GOROOT"):
        yield os.path.join(os.environ["GOROOT"], "src")
    places = [os.environ.get("GOMODCACHE", ""), *glob.glob(os.path.expanduser("~/go/pkg/mod")),
              *glob.glob(os.path.expanduser("~/go/*/pkg/mod"))]
    for place in filter(None, places):
        yield from glob.glob(os.path.join(place, "golang.org/toolchain@*-" + builds.LIBRARY_VERSION + ".*", "src"))


ROOT = next((root for root in _roots() if builds.library_version(root) == builds.LIBRARY_VERSION), None)
UNAVAILABLE = (None if HOST_RUNS_TARGET else "needs macOS on arm64") or (
    None if ROOT else "needs the sources of Go's library, version " + builds.LIBRARY_VERSION)


def compiled(tmp_path, files, runtime, jobs=4):
    """The program of a module, compiled by pcc and linked with the archive `runtime`, which has the heap."""
    directory = tmp_path / "program"
    for name, text in {"go.mod": "module program\n\ngo 1.27\n", **files}.items():
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    (tmp_path / "work").mkdir(exist_ok=True)
    output = tmp_path / "compiled"
    builds.build(str(directory), str(output), root=ROOT, work=str(tmp_path / "work"), jobs=jobs,
                 runtime=str(runtime))
    return output


def reference(tmp_path, *flags):
    """The same program, made by Go's own toolchain."""
    command = os.path.join(os.path.dirname(ROOT), "bin", "go")
    environment = {**os.environ, "GOROOT": os.path.dirname(ROOT), "GOTOOLCHAIN": "local", "GOPROXY": "off",
                   "CGO_ENABLED": "0", "GOFLAGS": "-mod=mod"}
    cache = environment.setdefault("GOCACHE", str(tmp_path / "cache"))
    with reference_build_slot(cache):
        subprocess.run([command, "build", *flags, "-o", str(tmp_path / "reference"), "."], cwd=tmp_path / "program",
                       env=environment, check=True, timeout=REFERENCE_BUILD_SECONDS, stdin=subprocess.DEVNULL)
    return tmp_path / "reference"


def run(binary, seconds=60, **environment):
    return subprocess.run([str(binary)], cwd=binary.parent, capture_output=True, text=True, timeout=seconds,
                          stdin=subprocess.DEVNULL, env={**os.environ, **environment})
