"""Exercise large immutable field layouts through the owned runtime."""
import os
from pathlib import Path
import sys

import pytest

from tests.python.owned_regression_support import explicit_owned_runtime
from tests.python.process_timeout import run_process_group_timeout


FIELD_NAMES = (
    "a", "ab", "abc", "abcd", "field_ZypxpMvxA",
    *(f"member_{i}" for i in range(58)),
    "field_nTqeoyZPc",
)


def _field_hash(name):
    value = 2166136261
    for byte in name.encode("ascii"):
        value = ((value ^ byte) * 16777619) & 0xFFFFFFFF
    return value


def _program():
    # These distinct names collide at the full 32-bit hash, not only the
    # bucket mask. A hash-only resolution would silently alias their slots.
    assert _field_hash(FIELD_NAMES[4]) == _field_hash(FIELD_NAMES[-1])
    lines = ["class Large:", "    def __init__(self):"]
    lines.extend(f"        self.{name} = {i + 1}"
                 for i, name in enumerate(FIELD_NAMES))
    lines.extend(["", "names = " + repr(list(FIELD_NAMES))])
    lines.append('''
class Derived(Large):
    pass

class Epoch:
    pass

class Small:
    def __init__(self):
        self.x = 9
        self.xy = 10

def verify(obj):
    for i in range(len(names)):
        # Globally invalidate the attribute outcome cache so the test
        # exercises field resolution, not just a warm cached slot.
        setattr(Epoch, "marker", i)
        assert getattr(obj, names[i]) == i + 1
    assert getattr(obj, "missing_field", -7) == -7
    for i in range(len(names)):
        setattr(Epoch, "marker", i + 100)
        setattr(obj, names[i], i * 2)
    for i in range(len(names)):
        assert getattr(obj, names[i]) == i * 2
    for index in (0, 4, len(names) - 1):
        key = names[index]
        delattr(obj, key)
        assert getattr(obj, key, -33) == -33
        setattr(obj, key, index + 1000)
        assert getattr(obj, key) == index + 1000

verify(Large())
verify(Derived())
small = Small()
assert getattr(small, "x") == 9 and getattr(small, "xy") == 10
assert getattr(small, "xyz", -1) == -1
print("FIELD_INDEX_CORRECT")
''')
    return "\n".join(lines)


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64",))
def test_large_class_field_names_inherited_hash_collision_and_deletion(
        tmp_path, monkeypatch, explicit_owned_runtime):
    from pcc.frontends.python.pipeline import compile_python_multi
    from scripts.owned_image_linkage import inspect_owned_image

    source = tmp_path / "field_probe.py"
    source.write_text(_program(), encoding="utf-8")
    binary = tmp_path / "field_probe"
    monkeypatch.setenv("PCC_PY_FRONTEND_JOBS", "2")
    monkeypatch.setenv("PCC_SELF_BACKEND_JOBS", "2")
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    compile_python_multi(
        [str(source)], str(binary), module_names=["field_probe"],
        entry_module="field_probe", backend="self", ir_scaffold_mode="on",
        runtime_archive=str(explicit_owned_runtime),
    )
    assert inspect_owned_image(binary.read_bytes())["libpython"] == "off"
    reference = run_process_group_timeout([sys.executable, str(source)], timeout=30)
    assert (reference.returncode, reference.stdout.splitlines(), reference.stderr) == (
        0, ["FIELD_INDEX_CORRECT"], "",
    )
    environment = dict(os.environ, PATH="", PCC_HOST_PYTHON="/nonexistent/host-python",
                       PCC_HOST_PCC="/nonexistent/host-pcc")
    result = run_process_group_timeout([str(binary)], env=environment, timeout=30)
    assert (result.returncode, result.stdout, result.stderr) == (
        reference.returncode, reference.stdout, reference.stderr,
    )
