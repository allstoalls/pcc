"""A number from the environment, and the collector's threshold: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import extract_gc_setting, gc_setting_source
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import Unsupported

PROOF = Path(gc_setting_source.__file__).parent

#: The theorems as they are to be read, so a weaker one fails here.
CLAIM = '''
from pcc.proof.gc_setting import anything_else_is_unset, digits, digits_spell_it, number, threshold_kept, threshold_read
from pcc.proof.gc_setting_source import setting, threshold_at_start
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Int, Nat, nonneg


def a_number(first: Nat, rest: list[Nat], unset: Int, most: Nat, good: Eq[digits([first, *rest]), True]) -> Eq[
        setting([first, *rest], unset, most),
        nonneg(most if most < number([first, *rest], 0) else number([first, *rest], 0))]:
    return digits_spell_it(first, rest, unset, most, good)


def no_number(text: list[Nat], unset: Int, most: Nat, bad: Eq[digits(text), False]) -> Eq[setting(text, unset, most), unset]:
    return anything_else_is_unset(text, unset, most, bad)


def threshold_of_a_number(old: Nat, first: Nat, rest: list[Nat], good: Eq[digits([first, *rest]), True]) -> Eq[
        threshold_at_start(old, [first, *rest]),
        2147483647 if 2147483647 < number([first, *rest], 0) else number([first, *rest], 0)]:
    return threshold_read(old, first, rest, good)


def threshold_without_one(old: Nat, text: list[Nat], bad: Eq[digits(text), False]) -> Eq[threshold_at_start(old, text), old]:
    return threshold_kept(old, text, bad)
'''


def test_the_translation_is_that_of_the_runtime():
    assert (PROOF / "gc_setting_source.py").read_text("utf-8") == extract_gc_setting.translate(), (
        "run python -m pcc.proof.extract_gc_setting > pcc/proof/gc_setting_source.py and repair the proof"
    )


def test_the_theorems_say_that_the_setting_is_its_number():
    Session()._check_source("<claim>", "claim", CLAIM)


@pytest.mark.parametrize(("old", "new"), [
    ("return most if most < value else value", "return value"),
    ("if ch < 48 or 57 < ch:", "if ch < 48:"),
    ("value * 10 + monus(ch, 48)", "value * 10 + monus(ch, 47)"),
    ("setting(text, negsuc(0), 2147483647)", "setting(text, nonneg(0), 2147483647)"),
])
def test_another_reading_is_not_proved(old, new):
    source = (PROOF / "gc_setting_source.py").read_text("utf-8")
    assert source.count(old) == 1
    session = Session()
    session._check_source("<gc_setting_source>", "pcc.proof.gc_setting_source", source.replace(old, new))
    with pytest.raises(CheckError):
        session._check_source(str(PROOF / "gc_setting.py"), "pcc.proof.gc_setting", (PROOF / "gc_setting.py").read_text("utf-8"))


@pytest.mark.parametrize(("old", "new"), [
    ("        if value > most:\n            value = most\n", ""),
    ("-1, 2147483647)", "0, 2147483647)"),
    ("-1, 2147483647)", "-1, 4294967296)"),
    ("if threshold >= 0:", "if threshold > 0:"),
])
def test_another_source_is_not_read(tmp_path, old, new):
    text = Path(extract_gc_setting.SOURCE).read_text("utf-8")
    assert text.count(old) == 1
    changed = tmp_path / "changed.py"
    changed.write_text(text.replace(old, new), encoding="utf-8")
    with pytest.raises(Unsupported):
        extract_gc_setting.translate(str(changed))


def test_the_compiled_function_gives_what_the_model_gives(tmp_path):
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.python.pipeline import compile_python
    from pcc.frontends.python.pipeline_targets import host_target_triple

    ir = tmp_path / "setting.ll"
    compile_python(extract_gc_setting.SOURCE, str(ir), emit_llvm_only=True, python_library=True, backend="self")
    assert "pcc_gc_config_setting" in ir.read_text("utf-8")
    assert emit_owned_object(ir.read_text("utf-8"), host_target_triple())
    model = gc_setting_source.setting
    for text in ("", "0", "7", "007", "-1", "+1", " 1", "1 ", "12x", "2147483647", "2147483648", "9" * 40, "4:", "4/"):
        want = min(int(text), 2147483647) if text.isdigit() else -1
        assert model([ord(letter) for letter in text], -1, 2147483647) == want, text
