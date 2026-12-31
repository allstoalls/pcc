"""The store of finished runtime build steps returns whole entries or nothing."""

from __future__ import annotations

import os

import pytest

from pcc.frontends.python import runtime_step_store as store_module
from pcc.frontends.python.pipeline_ir_text import without_unused_declarations

INPUTS = '{"module": "probe", "source_sha256": "12"}'
OUTPUTS = {".o": b"object\n\0", ".ll": b"define void @f() {\n}\n"}


def test_a_step_is_found_by_its_inputs_only(tmp_path):
    store = store_module.StepStore(str(tmp_path))
    assert store.take("object", INPUTS) == {}
    store.keep("object", INPUTS, OUTPUTS)
    assert store.take("object", INPUTS) == OUTPUTS
    assert store.take("ir", INPUTS) == {}
    assert store.take("object", INPUTS.replace("12", "13")) == {}


@pytest.mark.parametrize("damage", (
    lambda data: data[:-1], lambda data: data + b"x", lambda data: data.replace(b"object", b"0bject"),
    lambda data: data.replace(b'12', b'13'), lambda data: b"", lambda data: b"[]\n",
), ids=("short", "long", "output", "inputs", "empty", "header"))
def test_a_damaged_file_is_removed_and_can_be_stored_again(tmp_path, damage):
    store = store_module.StepStore(str(tmp_path))
    store.keep("object", INPUTS, OUTPUTS)
    path = next(path for path in tmp_path.rglob("object") if path.is_file())
    path.write_bytes(damage(path.read_bytes()))
    assert store.take("object", INPUTS) == {}
    assert not path.exists()
    store.keep("object", INPUTS, OUTPUTS)
    assert store.take("object", INPUTS) == OUTPUTS


def test_the_least_recently_used_steps_are_removed_first(tmp_path, monkeypatch):
    store = store_module.StepStore(str(tmp_path))
    inputs = [INPUTS.replace("12", str(number)) for number in range(8)]
    for number, text in enumerate(inputs):
        store.keep("ir", text, {".opt.ll": bytes(1000)})
        os.utime(store._path("ir", text), ns=(number, number))
    assert store.take("ir", inputs[0])
    size = os.path.getsize(store._path("ir", inputs[0]))
    monkeypatch.setattr(store_module, "_KEPT_BYTES", size * 4)
    store.sweep()
    assert [bool(store.take("ir", text)) for text in inputs] == [True] + [False] * 5 + [True, True]


def test_the_environment_selects_the_directory(tmp_path, monkeypatch):
    for name in (store_module.DIRECTORY_ENV, store_module._GUARD_ENV):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert store_module.store_directory() == str(tmp_path / ".cache" / "pcc" / "runtime-steps")
    # A stage build or a measurement compiles everything unless it says otherwise.
    monkeypatch.setenv(store_module._GUARD_ENV, str(tmp_path / "state"))
    assert store_module.open_store() is None
    monkeypatch.setenv(store_module.DIRECTORY_ENV, str(tmp_path / "named"))
    assert store_module.store_directory() == str(tmp_path / "named")
    monkeypatch.setenv(store_module.DIRECTORY_ENV, "off")
    assert store_module.open_store() is None


GLOBAL = "@table = internal constant ptr @used_by_data"
USED = ['declare external i64 @"odd name"(ptr) nounwind', "declare external i64 @called(ptr, ...)",
        "declare external ptr @used_by_data(ptr)"]
UNUSED = ["declare external void @unused(ptr)", "declare external void @called_twice(ptr)"]
FUNCTION = """define i64 @f(ptr %a) {
entry:
  %r = call i64 @called(ptr %a)
  call i64 @"odd name"(ptr %a)
  ret i64 %r
}
"""


def _generated(declarations):
    """The layout of code generation: a blank line after each declaration."""
    return "\n".join([GLOBAL, ""] + [line for name in declarations for line in (name, "")] + [FUNCTION])


def _optimized(declarations):
    """The layout after the passes: the same blank lines at the head."""
    return "\n".join([""] * len(declarations) + [GLOBAL] + declarations + ["", FUNCTION])


@pytest.mark.parametrize("layout", (_generated, _optimized))
def test_only_named_declarations_stay(layout):
    kept = without_unused_declarations(layout(UNUSED[:1] + USED + UNUSED[1:]))
    assert [line for line in kept.split("\n") if line.startswith("declare ")] == USED
    assert FUNCTION in kept and GLOBAL in kept
    assert without_unused_declarations(kept) == kept
    # The text does not tell how many there were.
    assert without_unused_declarations(layout(UNUSED + USED + ["declare external void @another()"])) == kept
