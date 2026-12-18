"""Another module assigns a module's bool or float global.

Cython's Pipeline runs ``saved, Options.cimport_from_pyx =
Options.cimport_from_pyx, False`` and later restores the saved value.
``cimport_from_pyx = False`` had an unboxed bool slot in Options, and pcc
stopped with "compiled module attribute assignment to raw typed storage is
not supported"; a float global failed alike. Such a global now has an object
slot. A tuple-unpack target also rebinds the compiled module's own value
cell now, not only its namespace, so the module's functions read the new
value. The program prints the same in CPython and compiled with pcc's self
backend.
"""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap

import pytest

_FILES = {
    "pkg/__init__.py": "",
    "pkg/options.py": '''
        cimport_from_pyx = False
        depth = 3
        ratio = 0.5
        name = "a"


        def snapshot():
            return (cimport_from_pyx, depth, ratio, name)
    ''',
    "pkg/pipeline.py": '''
        from . import options


        def plain(flag):
            options.cimport_from_pyx = flag
            return options.snapshot()[0], options.cimport_from_pyx


        def unpacked(flag):
            saved, options.cimport_from_pyx = options.cimport_from_pyx, flag
            try:
                return saved, options.snapshot(), options.cimport_from_pyx
            finally:
                options.cimport_from_pyx = saved
    ''',
    "main.py": '''
        from pkg import options, pipeline

        print(pipeline.plain(True), pipeline.plain(False))
        print(pipeline.unpacked(True), options.snapshot())
        options.ratio = 2.5
        before, options.ratio = options.ratio, 3.5
        options.depth = 4
        options.name = "b"
        print(before, options.ratio, options.snapshot())
        options.cimport_from_pyx = "yes"
        options.ratio = 7
        print(options.snapshot(), options.cimport_from_pyx, options.ratio)
    ''',
}


def _sharded_files() -> dict:
    """The same program, with the provider and its writer in different
    export shards: export workers take eight modules of the name-ordered
    closure each, so ten modules named between ``pkg.options`` and
    ``pkg.pipeline`` keep the writer's shard from seeing the provider."""
    files = dict(_FILES)
    fillers = ["p" + str(index) for index in range(10)]
    for filler in fillers:
        files["pkg/" + filler + ".py"] = "VALUE = " + repr(filler) + "\n"
    # Only pkg.pipeline assigns options' globals here.
    files["main.py"] = (
        "from pkg import options\n"
        + "".join("from pkg import " + filler + "\n" for filler in fillers)
        + "from pkg import pipeline\n\n"
        + "print(" + " + ".join("len(" + filler + ".VALUE)" for filler in fillers) + ")\n"
        + "print(pipeline.plain(True), pipeline.plain(False))\n"
        + "print(pipeline.unpacked(True), options.snapshot())\n"
    )
    return files


@pytest.mark.parametrize("files,jobs", ((_FILES, "1"), (_sharded_files(), "2")), ids=("serial", "sharded"))
def test_module_scalar_globals_assigned_elsewhere_match_cpython(tmp_path, monkeypatch, files, jobs):
    from pcc.frontends.python.pipeline import compile_python

    # Two frontend jobs take the parallel route, whose export workers each
    # see one shard of the closure.
    monkeypatch.setenv("PCC_PY_FRONTEND_JOBS", jobs)
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")
    main = tmp_path / "main.py"
    expected = subprocess.run(
        [sys.executable, "-E", "-s", str(main)],
        capture_output=True, text=True, timeout=120, cwd=tmp_path,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    binary = tmp_path / "main.out"
    compile_python(str(main), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120, cwd=tmp_path,
        env={**os.environ, "PATH": "/nonexistent", "PCC_GC_REFCOUNT_PROVENANCE_PROBE": "2"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    assert "pcc runtime:" not in native.stderr, native.stderr[-2000:]
    assert native.stdout == expected.stdout
