"""An import of a module that has run gives what sys.modules has: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import extract_import_known, import_known_source
from pcc.proof.session import CheckError, Session

RUNTIME = Path(extract_import_known.RUNTIME)
PROOF = Path(import_known_source.__file__).parent
SOURCE, MODULES = extract_import_known.SOURCE, extract_import_known.MODULES


def runtime_with(folder, name, function, old, new):
    text = (RUNTIME / name).read_text("utf-8")
    start = text.index(f"\ndef {function}(")
    end = text.index("\n\n\n", start)
    body = text[start:end]
    assert body.count(old) == 1, body.count(old)
    other = MODULES if name == SOURCE else SOURCE
    (folder / other).symlink_to(RUNTIME / other)
    (folder / name).write_text(text[:start] + body.replace(old, new) + text[end:], "utf-8")
    return str(folder)


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "import_known_source.py").read_text("utf-8") == extract_import_known.translate(), (
        "run python -m pcc.proof.extract_import_known > pcc/proof/import_known_source.py and repair the proof"
    )


CLAIMS = '''
from pcc.proof.import_known import answered, same_import
from pcc.proof.import_known_source import Entry, quick, whole
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Bool


def same(
    alone: Bool, linked: Bool, complete: Bool, component: Bool, started: Bool, support: Bool, entry: Entry,
    yes: Eq[answered(quick(alone, linked, complete, component, started, support, entry)), True],
) -> Eq[quick(alone, linked, complete, component, started, support, entry), whole(linked, complete, component, started, support, entry)]:
    return same_import(alone, linked, complete, component, started, support, entry, yes)
'''


def test_the_theorem_says_that_the_two_imports_give_the_same():
    Session()._check_source("<claims>", "claims", CLAIMS)


def checked_with(source):
    session = Session()
    session._check_source("<import_known_source>", "pcc.proof.import_known_source", source)
    session._check_source(str(PROOF / "import_known.py"), "pcc.proof.import_known", (PROOF / "import_known.py").read_text("utf-8"))


def test_the_proof_checks_with_the_translation():
    checked_with(extract_import_known.translate())


@pytest.mark.parametrize("old, new", [
    # A finder may answer for the name, or the module has not run.
    (" and (py_import_system_started() == 0 or _is_support_module(name))", ""),
    ('atomic_load_i64(node, _INIT_COMPLETE, "acquire") != 0\n            and pcc_gc_counts_alone() != 0', "pcc_gc_counts_alone() != 0"),
])
def test_an_import_that_answers_too_early_does_not_check(tmp_path, old, new):
    source = extract_import_known.translate(runtime_with(tmp_path, SOURCE, "py_compiled_module_import_by_name", old, new))
    with pytest.raises(CheckError):
        checked_with(source)


def test_an_entry_of_none_is_no_module(tmp_path):
    folder = runtime_with(
        tmp_path, MODULES, "pcc_sys_modules_value_alone",
        '    if ptr_eq(load_ptr(result_slot, 0), global_load_ptr("py_None")):\n        # None is not counted: it stays where it is.\n        return 0\n', "",
    )
    with pytest.raises(extract_import_known.Unsupported):
        extract_import_known.translate(folder)
