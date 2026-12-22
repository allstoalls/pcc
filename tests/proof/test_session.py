"""A module name stands for exactly one file, and requested files are checked."""

from __future__ import annotations

import os

import pytest

import pcc.proof
from pcc.proof.__main__ import main
from pcc.proof.session import CheckError, Session

TRUE = """from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Nat

def claim(n: Nat) -> Eq[n, n]:
    return Refl()
"""
FALSE = TRUE.replace("Eq[n, n]", "Eq[0, 1]")


def write(path, text=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return str(path)


def test_a_second_file_with_the_same_name_is_not_skipped(tmp_path, capsys):
    good = write(tmp_path / "a" / "probe.py", TRUE)
    bad = write(tmp_path / "b" / "probe.py", FALSE)
    assert main(["check", good, bad]) == 1
    assert "is another file" in capsys.readouterr().err
    assert main(["check", str(tmp_path / "a"), str(tmp_path / "b")]) == 1
    assert main(["check", good, good]) == 0


def test_the_prelude_cannot_be_replaced(tmp_path):
    write(
        tmp_path / "pcc" / "proof" / "prelude.py",
        "from dataclasses import dataclass\nfrom pcc.proof.runtime import Data\n\n"
        "class Empty(Data):\n    pass\n\n"
        "@dataclass(frozen=True)\nclass Oops(Empty):\n    pass\n",
    )
    victim = write(
        tmp_path / "victim.py",
        "from pcc.proof.prelude import Empty, Oops\n\ndef boom() -> Empty:\n    return Oops()\n",
    )
    with pytest.raises(CheckError, match="Oops"):
        Session(roots=[str(tmp_path)]).check_file(victim)


@pytest.mark.parametrize("name", ["runtime", "prelude", "extra"])
def test_the_checkers_own_names_are_reserved(tmp_path, name):
    write(tmp_path / "pcc" / "__init__.py")
    write(tmp_path / "pcc" / "proof" / "__init__.py")
    path = write(tmp_path / "pcc" / "proof" / f"{name}.py", FALSE)
    with pytest.raises(CheckError, match="reserved"):
        Session().check_file(path)
    with pytest.raises(CheckError, match="reserved"):
        Session().check_source(f"pcc.proof.{name}", TRUE)


def test_the_builtin_module_is_not_reported_as_checked():
    path = os.path.join(os.path.dirname(pcc.proof.__file__), "runtime.py")
    with pytest.raises(CheckError, match="built into the checker"):
        Session().check_file(path)


def test_an_import_must_name_one_file(tmp_path):
    write(tmp_path / "a" / "lemma.py", TRUE)
    write(tmp_path / "b" / "lemma.py", TRUE)
    client = write(tmp_path / "b" / "client.py", "from lemma import claim\n")
    with pytest.raises(CheckError, match="module lemma is ambiguous"):
        Session(roots=[str(tmp_path / "a")]).check_file(client)
    # The other file appears only after the first one was imported.
    session = Session()
    session.check_file(write(tmp_path / "a" / "first.py", "from lemma import claim\n"))
    with pytest.raises(CheckError, match="module lemma is ambiguous"):
        session.check_file(client)


def test_a_module_and_a_package_of_the_same_name_are_ambiguous(tmp_path):
    """Python would import the package."""
    write(tmp_path / "lemma.py", TRUE)
    write(tmp_path / "lemma" / "__init__.py", TRUE)
    client = write(tmp_path / "client.py", "from lemma import claim\n")
    with pytest.raises(CheckError, match="module lemma is ambiguous"):
        Session().check_file(client)
