"""Try edited runtime modules without building a runtime archive.

    uv run python scripts/try_runtime_modules.py DIR [-- COMMAND ...]

Copies the checkout's last built archive to ``DIR``, outside the repository, compiles
only the modules whose source is no longer the one in it, and runs ``COMMAND`` with the
result: a test, ``scripts/compare_with_cpython.py`` or ``scripts/pcc_per_op_cost_table.py``.
A second call with the same ``DIR`` compiles what changed since the first. A module takes
a few seconds.

The result is for looking only. The modules that did not change keep the code that an
earlier compiler gave them, so it says nothing about a compiler change that reaches them,
and the processes of ``COMMAND`` are the only ones that accept it. An edit of
``py_abi_constants`` or another file that several modules include needs the real build.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RUNTIME = ROOT / "pcc" / "runtime"
WORKERS = 4
# Each Python of COMMAND reads this at its start. The sources, objects and the archive are
# still checked against the manifest; only "made by this compiler" is not asked.
ACCEPT = """import sys
sys.path.append({root!r})
import pcc.tools.runtime_archive_provenance as provenance
provenance.manifest_codegen_staleness_reason = lambda manifest: ""
provenance.manifest_is_stale_for_current_codegen = lambda manifest: False
"""


def changed_modules(names: list[str], recorded: dict[str, str], hashes: dict[str, str]) -> list[str]:
    """The modules whose source is not the recorded one, or that have no record."""
    return [name for name in names if recorded.get(name) != hashes[name]]


def reached_modules(names: list[str], texts: dict[str, str], old: dict, new: dict) -> list[str]:
    """The modules that copy a small function whose definition is another one now."""
    from pcc.frontends.python.runtime_cross_module_inline import imported_definitions

    different = {symbol for symbol in old.keys() | new.keys() if old.get(symbol) != new.get(symbol)}
    return [name for name in names
            if different and (different & set(imported_definitions(texts[name], old, name))
                              or different & set(imported_definitions(texts[name], new, name)))]


def _compile_ir(job: tuple) -> tuple[str, float]:
    from pcc.frontends.python import owned_runtime_build as build

    name, target, objects, passes, config = job
    begin = time.time()
    build._build_runtime_module(str(RUNTIME), name, target, objects, passes, config, phase="ir", ir_suffix=".opt.ll")
    return name, time.time() - begin


def _emit_object(job: tuple) -> str:
    from pcc.frontends.python.runtime_object_step import run_object_worker

    name, manifest = job
    run_object_worker({**manifest, "names": [name]})
    return name


def refresh(directory: Path, base: Path, target: str, workers: int = WORKERS) -> Path:
    """Bring the archive in ``directory`` to the sources on disk and return its path."""
    from pcc.backend.ar_writer import _defined_symbols, write_archive
    from pcc.frontends.python import owned_runtime_build as build
    from pcc.frontends.python.runtime_object_step import (
        defers_outlining, imports_cross_module_definitions, read_ir, runtime_image_local_globals,
    )
    from pcc.frontends.python.runtime_step_records import _file_sha256
    from pcc.tools.runtime_archive_provenance import assemble_runtime_archive_manifest, is_capi_export_symbol

    archive, objects = directory / base.name, directory / (base.name + ".objects")
    if not objects.is_dir():
        shutil.copytree(str(base) + ".objects", objects)
    config = build.runtime_build_config()
    passes = build.runtime_ir_passes(str(RUNTIME))
    names = build.runtime_modules(str(RUNTIME), target, config["threads"])
    sources = {name: RUNTIME / "py" / (name + ".py") for name in names}
    hashes = {name: _file_sha256(str(path)) for name, path in sources.items()}
    recorded = {}
    for name in names:
        try:
            recorded[name] = json.loads((objects / (name + ".o.provenance.json")).read_text())["source_sha256"]
        except (OSError, ValueError, KeyError):
            continue
    stale = changed_modules(names, recorded, hashes)
    for name in stale:  # an interrupted run must not leave the record of an older source
        (objects / (name + ".o.provenance.json")).unlink(missing_ok=True)
    table_path = objects / build._CROSS_MODULE_INLINE_FILE
    old = json.loads(table_path.read_text(encoding="utf-8")) if table_path.is_file() else {}
    with ProcessPoolExecutor(workers) as pool:
        jobs = [(name, target, str(objects), passes, config) for name in stale]
        for name, seconds in pool.map(_compile_ir, jobs):
            print(f"{name}: {seconds:.1f} s", flush=True)
        texts = {name: read_ir(str(objects / (name + ".opt.ll"))) for name in names}
        new = build._cross_module_inline_table(target, names, list(texts.values())) or {}
        image_local = objects / build._IMAGE_LOCAL_GLOBALS_FILE
        image_local.write_text("".join(name + "\n" for name in sorted(runtime_image_local_globals(list(texts.values())))))
        table_path.write_text(json.dumps(new, sort_keys=True), encoding="utf-8")
        facts = {}
        for name in names:
            imports = imports_cross_module_definitions(name, sources[name].read_text(encoding="utf-8"))
            facts[name] = {"imports_definitions": imports, "defers_outlining": defers_outlining(imports, target, passes)}
        manifest = {"target": target, "output_dir": str(objects), "modules": facts,
                    "image_local_path": str(image_local), "inline_table_path": str(table_path) if new else ""}
        importing = [name for name in names if facts[name]["imports_definitions"]]
        emitted = sorted(set(stale) | set(reached_modules(importing, texts, old, new)))
        for name in pool.map(_emit_object, [(name, manifest) for name in emitted]):
            path = objects / (name + ".o")
            build._write_receipt(str(sources[name]), str(objects / (name + ".ll")), str(path), path.read_bytes(),
                                 target, str(RUNTIME), config, None)
    members = [(name + ".o", (objects / (name + ".o")).read_bytes()) for name in names]
    exported = {symbol for _name, data in members for symbol in _defined_symbols(data)[1] if is_capi_export_symbol(symbol)}
    archive.write_bytes(write_archive(members))
    inventory = Path(str(archive) + ".capi_syms")
    inventory.write_bytes(("\n".join(sorted(exported)) + "\n").encode("ascii"))
    assemble_runtime_archive_manifest(archive, [objects / (name + ".o") for name in names],
                                      runtime_root=RUNTIME, capi_inventory_path=inventory)
    print(f"{len(stale)} modules compiled, {len(emitted)} objects written: {archive}", flush=True)
    return archive


def environment(directory: Path, archive: Path) -> dict[str, str]:
    """What makes the processes of COMMAND take ``archive``, with caches of their own."""
    start, home = directory / "start", directory / "home"
    start.mkdir(exist_ok=True)
    home.mkdir(exist_ok=True)
    (start / "sitecustomize.py").write_text(ACCEPT.format(root=str(ROOT)), encoding="utf-8")
    path = os.pathsep.join(part for part in (str(start), os.environ.get("PYTHONPATH", "")) if part)
    return dict(os.environ, HOME=str(home), PYTHONPATH=path, PCC_RUNTIME_ARCHIVE=str(archive),
                PCC_NO_AUTO_PCC1="1", PCC_TEST_NO_NATIVE_PROVISIONING="1")


def main(argv=None) -> int:
    from pcc.frontends.python.pipeline_targets import host_target_triple

    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("directory", type=Path, help="where the copy is kept, outside the repository")
    parser.add_argument("--base", type=Path, help="the archive to start from; the checkout's last one by default")
    parser.usage = "%(prog)s DIR [--base ARCHIVE] [-- COMMAND ...]"
    given = sys.argv[1:] if argv is None else list(argv)
    end = given.index("--") if "--" in given else len(given)
    args, command = parser.parse_args(given[:end]), given[end + 1:]
    directory = args.directory.resolve()
    if directory == ROOT or ROOT in directory.parents:
        parser.error("DIR is inside the repository")
    target = host_target_triple()
    base = args.base or RUNTIME / "build_owned" / target / "threads-atomic" / "libpy_runtime_pcc_py.a"
    if not Path(str(base) + ".objects").is_dir():
        print("no built runtime archive with its objects; run scripts/build_runtime_archive.py first", file=sys.stderr)
        return 2
    directory.mkdir(parents=True, exist_ok=True)
    archive = refresh(directory, base, target)
    if not command:
        return 0
    return subprocess.run(command, env=environment(directory, archive), cwd=ROOT).returncode


if __name__ == "__main__":
    raise SystemExit(main())
