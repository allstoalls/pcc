"""The census must not count a failed or a silently wrong unit as compiled."""
import json
import shlex

import pytest

from pcc.frontends.python.pipeline_targets import host_target_triple
from scripts import numpy_compile_census as census

CORE = "numpy/_core/libcensus.a.p/"


@pytest.fixture
def recorded_build(tmp_path):
    build = tmp_path / "source/build/pcc-package/meson-build"
    (build / "generated").mkdir(parents=True)
    (tmp_path / "source/include").mkdir()
    (tmp_path / "source/include/api.h").write_text("int api(int value);\n")
    (build / "generated/width.h").write_text("#define WIDTH 4\n")
    sources = {
        "good.c": '#include "api.h"\n#include "width.h"\n'
                  "#if defined(NPY_HAVE_NEON) || !defined(KEPT)\n#error wrong definitions\n#endif\n"
                  "int good(void) { return api(WIDTH); }\n",
        "implicit.c": "double implicit(double x) { return no_such_prototype(x); }\n",
        "broken.c": "int broken(void) { return missing_name; }\n",
    }
    entries = []
    for name, text in sources.items():
        (tmp_path / "source" / name).write_text(text)
        command = ["cc", "-Igenerated", "-I../../../include", "-DNPY_HAVE_NEON", "-DKEPT=1",
                   "-c", f"../../../{name}", "-o", CORE + name + ".o"]
        entries.append({"command": shlex.join(command), "file": f"../../../{name}",
                        "output": CORE + name + ".o"})
    entries.append({"command": "cython module.pyx", "file": "module.pyx", "output": "module.pyx.c"})
    entries.append({**entries[0], "output": "numpy/_core/_tests.so.p/good.c.o"})
    (build / "compile_commands.json").write_text(json.dumps(entries))
    return build


def test_census_separates_objects_implicit_calls_and_failures(recorded_build, tmp_path):
    generated = tmp_path / "generated"
    census.copy_generated(recorded_build, generated)
    units = census.read_units(recorded_build, generated)
    assert [unit["group"] for unit in units] == ["core", "core", "core", "other"]
    assert units[0]["includes"] == [str(generated / "generated"), str(tmp_path / "source/include")]
    assert units[0]["defines"] == ["-DKEPT=1"]
    rows = [census.compile_unit(unit, tmp_path / "objects", [], host_target_triple()) for unit in units]
    assert [row["status"] for row in rows] == ["object", "implicit", "failed", "object"], rows
    assert rows[1]["implicit"] == ["no_such_prototype"]
    assert "missing_name" in rows[2]["error"]
    assert census.summarize(rows) == {
        "core C": {"object": 1, "total": 3}, "other C": {"object": 1, "total": 1}}


def test_census_refuses_to_reuse_an_output_directory(recorded_build, tmp_path):
    with pytest.raises(FileExistsError):
        census.main(["--build-dir", str(recorded_build), "--out", str(tmp_path)])


def test_census_runs_a_native_compiler_without_other_programs(recorded_build, tmp_path):
    generated = tmp_path / "generated"
    census.copy_generated(recorded_build, generated)
    good, _implicit, broken, _other = census.read_units(recorded_build, generated)
    # It writes the object it is asked for, unless the source is broken.c.
    compiler = tmp_path / "pcc1"
    compiler.write_text("""#!/bin/sh
for argument; do [ "$previous" = --emit-obj ] && object=$argument; previous=$argument; done
case $argument in *broken.c) echo "Error: no such name" >&2; exit 1;; esac
echo "$PATH $CC ${PYTHONPATH-unset} $PCC_REPO_ROOT" > "$object"
""")
    compiler.chmod(0o755)
    rows = [census.compile_unit(unit, tmp_path / "objects", [], host_target_triple(), compiler)
            for unit in (good, broken)]
    assert [(row["status"], row["error"]) for row in rows] == [("object", ""), ("failed", "Error: no such name")]
    assert (tmp_path / "objects" / good["output"]).read_text().split() == [
        "/nonexistent", "/nonexistent", "unset", str(census.ROOT)]
