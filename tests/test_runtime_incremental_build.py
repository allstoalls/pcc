"""An owned runtime build compiles again only what an edit can change.

Every build here runs in a private copy of the compiler with a runtime of
three small modules, so a test can edit any source. The driver reports which
modules each step ran for. The reference for every incremental archive is a
clean one built in one process from the same sources.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline_targets import host_target_triple
from pcc.frontends.python.runtime_object_step import cross_module_inline_target
from pcc.tools.runtime_archive_provenance import verify_runtime_archive_manifest


ROOT = Path(__file__).resolve().parents[1]
TARGET = host_target_triple()
IMPORTS_ACROSS_MODULES = cross_module_inline_target(TARGET)
KERNEL = "freestanding_thread_kernel_pthread"

DEFINER = '''"""Defines a small function and a global that other modules use."""

__pcc_runtime_port__ = True

from pcc.extern import c_abi_export
from pcc.runtime.py.py_abi_constants import PYBYTESOBJECT_DATA_OFFSET
from pcc.unsafe import define_global_i64

define_global_i64("probe_state", 3)


@c_abi_export("PyProbe_Small")
def PyProbe_Small(value: int) -> int:
    return value + 7
'''
IMPORTER = '''"""Calls the small function, so its object can hold a copy of it."""

__pcc_runtime_port__ = True

from pcc.extern import c_abi_export, c_int64, extern

PyProbe_Small = extern("PyProbe_Small", (c_int64,), c_int64)


@c_abi_export("PyProbe_Caller")
def PyProbe_Caller(value: int) -> int:
    return PyProbe_Small(value) * 3
'''
NEIGHBOUR = '''"""Uses nothing of the other modules."""

__pcc_runtime_port__ = True

from pcc.extern import c_abi_export


@c_abi_export("PyProbe_Alone")
def PyProbe_Alone(value: int) -> int:
    return value - 1
'''
MODULES = {"probe_definer": DEFINER, "probe_importer": IMPORTER, "probe_neighbour": NEIGHBOUR}

# The reservation blocks native provisioning. This build is the test's own
# subject and compiles a handful of modules.
DRIVER = '''
import json, sys
from pcc.frontends.python import owned_runtime_build as build
from pcc.frontends.python.pipeline_targets import host_target_triple
from pcc.frontends.python.runtime_object_step import cross_module_inline_target

steps = {"ir": [], "object": []}
run = build._build_runtime_modules_in_workers

def recorded(prefix, names, jobs, manifest):
    steps[manifest["phase"]] += names
    exec(sys.argv[3])
    run(prefix, names, jobs, manifest)

build._build_runtime_modules_in_workers = recorded
build.require_native_provisioning_allowed = lambda: None
build.build_runtime_archive(sys.argv[1], sys.argv[2], host_target_triple())
print(json.dumps({step: sorted(names) for step, names in steps.items()}))
'''


class Tree:
    """A private checkout with a small runtime."""

    def __init__(self, root: Path):
        self.root = root
        self.runtime = root / "pcc" / "runtime"
        self.archive = root / "out" / "libpy_runtime_pcc_py.a"
        # Bytecode comes along with the source times it was made for.
        shutil.copytree(ROOT / "pcc", root / "pcc", ignore=shutil.ignore_patterns(
            "gui", "build*", "_native", "*.a", "*.a.*", "*.dylib", "*.o"))
        (root / "scripts").mkdir()
        makefile = (ROOT / "pcc/runtime/Makefile").read_text(encoding="utf-8")
        passes = next(line for line in makefile.splitlines() if line.startswith("PCC_RUNTIME_IR_PASSES ?="))
        (self.runtime / "Makefile").write_text(
            "PY_MODULES = " + " ".join(MODULES) + "\n" + passes + "\n", encoding="utf-8")
        for name, text in MODULES.items():
            self.module(name).write_text(text, encoding="utf-8")
        self.archive.parent.mkdir()

    def module(self, name: str) -> Path:
        return self.runtime / "py" / (name + ".py")

    def run(self, archive: Path, jobs: int, before_workers: str = "", **environment):
        env = {name: value for name, value in os.environ.items() if not name.startswith("PCC_")}
        env.update(PYTHONPATH=str(self.root), PCC_RUNTIME_BUILD_JOBS=str(jobs), PCC_RUNTIME_STEP_CACHE_DIR="off")
        env.update(environment)
        return subprocess.run(
            [sys.executable, "-P", "-c", DRIVER, str(self.runtime), str(archive), before_workers],
            cwd=ROOT, env=env, capture_output=True, text=True, timeout=300,
        )

    def build(self, before_workers: str = "", **environment) -> tuple[list[str], list[str]]:
        """Build incrementally; the modules each step ran for."""
        done = self.run(self.archive, 3, before_workers, **environment)
        assert done.returncode == 0, done.stderr[-4000:]
        steps = json.loads(done.stdout.splitlines()[-1])
        return steps["ir"], steps["object"]

    def edit(self, relative: str, old: str = "", new: str = "\n# edited\n") -> None:
        path = self.root / relative
        text = path.read_text(encoding="utf-8")
        assert old in text
        path.write_text(text.replace(old, new, 1) if old else text + new, encoding="utf-8")

    def assert_equals_clean_build(self) -> None:
        clean = self.root / "clean" / self.archive.name
        shutil.rmtree(clean.parent, ignore_errors=True)
        clean.parent.mkdir()
        done = self.run(clean, 1)
        assert done.returncode == 0, done.stderr[-4000:]
        assert json.loads(done.stdout.splitlines()[-1]) == {"ir": [], "object": []}, "the reference uses no workers"
        for suffix in ("", ".capi_syms", ".provenance.json"):
            assert (Path(str(self.archive) + suffix).read_bytes()
                    == Path(str(clean) + suffix).read_bytes()), suffix or "archive"

    def members(self) -> dict[str, dict]:
        manifest = verify_runtime_archive_manifest(self.archive, runtime_root=self.runtime)
        return {record["member"]: record for record in manifest["members"]}


@pytest.fixture
def tree(tmp_path):
    return Tree(tmp_path / "checkout")


def test_runtime_edits_rebuild_the_module_and_its_readers(tree):
    every = tree.build()[0]
    assert set(MODULES) | {KERNEL} <= set(every)
    tree.assert_equals_clean_build()
    assert tree.build() == ([], [])

    # Nothing else reads this module.
    tree.edit("pcc/runtime/py/probe_neighbour.py", "value - 1", "value - 2")
    assert tree.build() == (["probe_neighbour"], ["probe_neighbour"])

    # A comment changes the source and leaves the IR as it was.
    before = tree.members()["probe_neighbour.o"]
    tree.edit("pcc/runtime/py/probe_neighbour.py")
    assert tree.build() == (["probe_neighbour"], [])
    after = tree.members()["probe_neighbour.o"]
    assert after["source_sha256"] != before["source_sha256"]
    assert after["object_sha256"] == before["object_sha256"]

    # The importer holds a copy of the function that changed.
    tree.edit("pcc/runtime/py/probe_definer.py", "value + 7", "value + 9")
    readers = ["probe_definer", "probe_importer"] if IMPORTS_ACROSS_MODULES else ["probe_definer"]
    assert tree.build() == (["probe_definer"], readers)
    tree.assert_equals_clean_build()


def test_an_image_local_name_rebuilds_only_the_modules_that_declare_it(tree):
    tree.edit("pcc/runtime/py/probe_importer.py", "from pcc.extern import c_abi_export, c_int64, extern\n",
              "from pcc.extern import c_abi_export, c_int64, extern\n"
              "from pcc.unsafe import global_addr, load_i64\n")
    tree.edit("pcc/runtime/py/probe_importer.py", "PyProbe_Small(value) * 3",
              'value + load_i64(global_addr("probe_state"), 0)')
    tree.build()
    tree.edit("pcc/runtime/py/probe_definer.py", 'define_global_i64("probe_state", 3)\n', "")
    tree.edit("pcc/runtime/py/probe_neighbour.py", "from pcc.extern import c_abi_export\n",
              "from pcc.extern import c_abi_export\nfrom pcc.unsafe import define_global_i64\n\n"
              'define_global_i64("probe_unread", 1)\n')
    assert tree.build() == (["probe_definer", "probe_neighbour"],
                            ["probe_definer", "probe_importer", "probe_neighbour"])
    tree.edit("pcc/runtime/py/probe_neighbour.py", "probe_unread", "probe_state")
    assert tree.build() == (["probe_neighbour"], ["probe_importer", "probe_neighbour"])
    tree.assert_equals_clean_build()


def test_compiler_edits_rebuild_the_steps_that_can_load_the_file(tree):
    every, objects = tree.build()
    assert every == objects

    # Never imported on the way from a runtime module to its object.
    for unrelated in ("pcc/driver/cli_kernel_image.py", "pcc/backend/aarch64_kernel_image.py",
                      "pcc/frontends/cpp/driver.py", "pcc/proof/session.py"):
        tree.edit(unrelated)
    assert tree.build() == ([], [])

    # A frontend edit that keeps the IR stops before the object step.
    before = tree.archive.read_bytes()
    tree.edit("pcc/frontends/python/codegen/unsafe_lowering.py")
    assert tree.build() == (every, [])
    assert tree.archive.read_bytes() == before

    # The code generator imports this one inside functions only.
    tree.edit("pcc/frontends/python/codegen/private_frame_scopes.py")
    assert tree.build() == (every, [])

    # The emitter reaches both steps.
    tree.edit("pcc/backend/self_backend_aarch64_darwin_regalloc.py")
    assert tree.build() == (every, every)

    # The runtime's own layout constants: the frontend reads them too.
    tree.edit("pcc/runtime/py/py_abi_constants.py")
    assert tree.build()[0] == every
    tree.assert_equals_clean_build()


def test_a_new_runtime_function_leaves_the_other_objects_alone(tree):
    """Every module declares the whole runtime interface. The declarations a
    module does not use are no input of its object."""
    every = tree.build()[0]
    tree.edit("pcc/frontends/python/codegen/runtime_abi.py", '    "py_incref": (',
              '    "py_probe_added": (_I64, [_PYOBJ], False),\n    "py_incref": (')
    assert tree.build() == (every, [])
    tree.assert_equals_clean_build()


def test_checkouts_share_what_one_of_them_compiled(tmp_path):
    first = Tree(tmp_path / "one")
    second = Tree(tmp_path / "another checkout")
    store = {"PCC_RUNTIME_STEP_CACHE_DIR": str(tmp_path / "store")}
    every = first.build(**store)[0]
    assert set(MODULES) | {KERNEL} <= set(every)
    assert second.build(**store) == ([], [])
    assert second.archive.read_bytes() == first.archive.read_bytes()
    assert str(tmp_path).encode() not in second.archive.read_bytes()
    second.assert_equals_clean_build()

    # Only the edited module is compiled, and the first checkout gets it back.
    for tree in (second, first):
        tree.edit("pcc/runtime/py/probe_neighbour.py", "value - 1", "value - 2")
    assert second.build(**store) == (["probe_neighbour"], ["probe_neighbour"])
    assert first.build(**store) == ([], [])

    # Another compiler finds nothing, and a damaged file costs a compile.
    first.edit("pcc/frontends/python/codegen/unsafe_lowering.py")
    assert first.build(**store) == (every, [])
    for path in (tmp_path / "store").rglob("object"):
        path.write_bytes(path.read_bytes()[:-1])
    shutil.rmtree(str(second.archive) + ".objects")
    assert second.build(**store) == ([], every)
    second.assert_equals_clean_build()


def test_missing_or_damaged_results_are_built_again(tree):
    tree.build()
    objects = Path(str(tree.archive) + ".objects")

    # A missing record, a changed output and a truncated record.
    (objects / "probe_neighbour.object.step.json").unlink()
    assert tree.build() == ([], ["probe_neighbour"])
    with open(objects / "probe_definer.o", "ab") as stream:
        stream.write(b"x")
    assert tree.build() == ([], ["probe_definer"])
    (objects / "probe_importer.ir.step.json").write_text("{", encoding="utf-8")
    assert tree.build() == (["probe_importer"], [])
    with open(objects / "probe_importer.opt.ll", "a", encoding="utf-8") as stream:
        stream.write("; changed\n")
    assert tree.build() == (["probe_importer"], [])
    tree.assert_equals_clean_build()


def test_a_failed_or_killed_build_never_leaves_an_old_object_in_place(tree):
    tree.build()
    objects = Path(str(tree.archive) + ".objects")

    # A worker that fails: the step's old results are already gone.
    good = MODULES["probe_neighbour"].replace("value - 1", "value - 5")
    tree.module("probe_neighbour").write_text("def broken(:\n", encoding="utf-8")
    failed = tree.run(tree.archive, 3)
    assert failed.returncode != 0
    assert not (objects / "probe_neighbour.ir.step.json").exists()
    assert not (objects / "probe_neighbour.opt.ll").exists()
    tree.module("probe_neighbour").write_text(good, encoding="utf-8")
    assert tree.build() == (["probe_neighbour"], ["probe_neighbour"])

    # A process that dies between removing the old results and the new ones.
    tree.edit("pcc/runtime/py/probe_neighbour.py", "value - 5", "value - 6")
    killed = tree.run(tree.archive, 3, "import os\nif manifest['phase'] == 'object': os._exit(9)")
    assert killed.returncode == 9
    shutil.rmtree(tree.runtime / ".pcc-runtime-build.lock", ignore_errors=True)
    assert not (objects / "probe_neighbour.o").exists()
    assert tree.build() == ([], ["probe_neighbour"])

    # An input written while the workers run, even with its old text.
    tree.edit("pcc/runtime/py/probe_neighbour.py", "value - 6", "value - 8")
    touch = "path = %r\ntext = open(path).read()\nopen(path, 'w').write(text)" % str(tree.module("probe_definer"))
    raced = tree.run(tree.archive, 3, touch)
    assert raced.returncode != 0 and "sources changed during the runtime build" in raced.stderr
    assert tree.build() == (["probe_neighbour"], ["probe_neighbour"])
    tree.assert_equals_clean_build()


def test_the_environment_of_a_step_is_an_input_unless_it_is_known_not_to_matter(tree):
    every = tree.build()[0]
    assert tree.build(PCC_SELF_BRANCH_PROTECTION="0") == (every, every)
    assert tree.build(PCC_SELF_BRANCH_PROTECTION="0", PCC_PY_FRONTEND_JOBS="2") == ([], [])
    assert tree.build() == (every, every)
    tree.assert_equals_clean_build()


def test_a_worker_that_loads_an_uncovered_compiler_file_fails(tree):
    """The identity is read from import statements; the workers check it."""
    tree.edit("pcc/frontends/python/compiled_default_passes.py", "\ndef _has_py_cpy_call(",
              "\n_hidden = __builtins__['__import__'] if isinstance(__builtins__, dict) else __builtins__.__import__\n"
              "_hidden('pcc.driver.' + 'cli_kernel_image')\n\n\ndef _has_py_cpy_call(")
    failed = tree.run(tree.archive, 3)
    assert failed.returncode != 0
    assert "outside its build identity" in failed.stderr and "cli_kernel_image.py" in failed.stderr
    assert not tree.archive.exists()
