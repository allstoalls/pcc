"""scripts/check_proof_sources.py names stale translations and stops the push that makes one."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_proof_sources.py"
pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the script forks one process per translator")

TRANSLATOR = '''
import ast, os
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]

def translate():
    with open(os.environ["RUNS"], "a") as runs:
        runs.write({name!r} + "\\n")
    tree = ast.parse((ROOT / {source!r}).read_text())
    if len(tree.body) != 1:
        raise ValueError("more than one function")
    return "# " + tree.body[0].name + "\\n"
'''
LISTING = '''
import os
from pathlib import Path

def validate():
    with open(os.environ["RUNS"], "a") as runs:
        runs.write("listing\\n")
    found = sorted(path.name for path in (Path(__file__).resolve().parents[1] / "runtime").glob("*.py"))
    if found != ["add.py", "sub.py"]:
        raise ValueError("a file nobody has looked at: " + str(found))
'''


@pytest.fixture
def clone(tmp_path, monkeypatch):
    """A repository with two translations, a roster of a folder and a remote."""
    root = tmp_path / "work"
    monkeypatch.setenv("RUNS", str(tmp_path / "runs"))
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        monkeypatch.delenv(name, raising=False)
    files = {
        ".python-version": sys.version.split()[0] + "\n", "pcc/__init__.py": "", "pcc/proof/__init__.py": "",
        "pcc/runtime/add.py": "def add(): pass\n", "pcc/runtime/sub.py": "def sub(): pass\n",
        "pcc/proof/extract_add.py": TRANSLATOR.format(name="add", source="runtime/add.py"),
        "pcc/proof/extract_sub.py": TRANSLATOR.format(name="sub", source="runtime/sub.py"),
        "pcc/proof/extract_listing.py": LISTING,
        "pcc/proof/add_source.py": "# add\n", "pcc/proof/sub_source.py": "# sub\n",
    }
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    (root / "scripts").mkdir()
    shutil.copy(SCRIPT, root / "scripts")
    subprocess.run(["git", "init", "-q", "--bare", str(tmp_path / "remote")], check=True)
    _git(root, "init", "-q", "-b", "main")
    _git(root, "remote", "add", "origin", str(tmp_path / "remote"))
    _commit(root, "first")
    return root


def _git(root, *arguments):
    who = ("-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false")
    return subprocess.run(["git", *who, *arguments], cwd=root, capture_output=True, text=True)


def _commit(root, message):
    _git(root, "add", "-A", "--", ".", ":!**/__pycache__")
    assert _git(root, "commit", "-qm", message).returncode == 0


def _compare(root, *arguments):
    done = subprocess.run(
        [sys.executable, str(root / "scripts" / SCRIPT.name), "--jobs", "2", *arguments],
        cwd=root, capture_output=True, text=True,
    )
    runs = Path(os.environ["RUNS"])
    ran = sorted(runs.read_text().split()) if runs.exists() else []
    runs.unlink(missing_ok=True)
    return done.returncode, done.stdout + done.stderr, ran


def test_names_the_stale_one_and_runs_only_what_changed(clone):
    code, out, ran = _compare(clone)
    assert (code, ran) == (0, ["add", "listing", "sub"]), out
    assert _compare(clone)[::2] == (0, [])
    (clone / "pcc/runtime/add.py").write_text("def plus(): pass\n")
    code, out, ran = _compare(clone)
    assert (code, ran) == (1, ["add"]) and "extract_add.translate: gives a text" in out and "extract_sub" not in out
    # Renewed, it stands again.
    (clone / "pcc/proof/add_source.py").write_text("# plus\n")
    assert _compare(clone)[0] == 0


def test_a_refusal_is_not_remembered_as_an_answer(clone):
    (clone / "pcc/runtime/add.py").write_text("def add(): pass\ndef more(): pass\n")
    for _again in range(2):
        code, out, ran = _compare(clone)
        assert code == 1 and "extract_add.translate: ValueError: more than one function" in out and "add" in ran


def test_a_new_file_in_a_listed_folder_and_a_changed_translator_run_again(clone):
    _compare(clone)
    (clone / "pcc/runtime/mul.py").write_text("def mul(): pass\n")
    code, out, ran = _compare(clone)
    assert (code, ran) == (1, ["listing"]) and "extract_listing.validate: ValueError: a file nobody" in out
    (clone / "pcc/runtime/mul.py").unlink()
    with (clone / "pcc/proof/extract_sub.py").open("a") as more:
        more.write("# changed\n")
    assert _compare(clone)[::2] == (0, ["listing", "sub"])


def test_a_translation_without_a_translator_and_the_other_way_round(clone):
    (clone / "pcc/proof/old_source.py").write_text("# old\n")
    (clone / "pcc/proof/extract_nothing.py").write_text("def helper(): pass\n")
    code, out, _ran = _compare(clone)
    assert code == 1 and "old_source.py: no translator" in out and "extract_nothing: has no translate()" in out


def test_a_push_is_stopped_by_what_it_makes_stale_and_by_nothing_else(clone, tmp_path):
    assert _compare(clone, "--install")[0] == 0
    push = ("push", "-q", "origin", "HEAD:main")
    assert _git(clone, *push).returncode == 0
    # The commit counts and not the working tree.
    (clone / "pcc/runtime/add.py").write_text("def plus(): pass\n")
    (clone / "pcc/runtime/sub.py").write_text("def minus(): pass\n")
    _commit(clone, "both")
    (clone / "pcc/proof/add_source.py").write_text("# plus\n")
    done = _git(clone, *push)
    assert done.returncode != 0 and "extract_add.translate" in done.stdout + done.stderr
    _commit(clone, "add renewed")
    done = _git(clone, *push)
    said = done.stdout + done.stderr
    assert done.returncode != 0 and "extract_sub.translate" in said and "extract_add" not in said
    # What is stale on the remote already is named and lets a push through, from another worktree too.
    assert _git(clone, *push, "--no-verify").returncode == 0
    assert _git(clone, "worktree", "add", "-q", "--detach", str(tmp_path / "other")).returncode == 0
    (tmp_path / "other" / "note").write_text("x")
    _commit(tmp_path / "other", "note")
    done = _git(tmp_path / "other", *push)
    said = done.stdout + done.stderr
    assert done.returncode == 0 and "stale on the remote before" in said and "extract_sub.translate" in said


def test_a_push_runs_what_its_own_commits_reach(clone, tmp_path):
    runs = Path(os.environ["RUNS"])

    def ran():
        names = sorted(runs.read_text().split()) if runs.exists() else []
        runs.unlink(missing_ok=True)
        return names

    _compare(clone, "--install")
    push = ("push", "-q", "origin", "HEAD:main")
    assert _git(clone, *push).returncode == 0 and ran() == ["add", "listing", "sub"]
    # Somebody else changes a source and its translation, and the folder that is listed.
    subprocess.run(["git", "clone", "-q", "-b", "main", str(tmp_path / "remote"), str(tmp_path / "else")], check=True)
    other = tmp_path / "else"
    (other / "pcc/runtime/add.py").write_text("def plus(): pass\n")
    (other / "pcc/proof/add_source.py").write_text("# plus\n")
    (other / "pcc/runtime/mul.py").write_text("def mul(): pass\n")
    _commit(other, "theirs")
    assert _git(other, *push).returncode == 0
    (clone / "note").write_text("x")
    _commit(clone, "mine")
    done = _git(clone, *push)
    assert done.returncode != 0 and "Fetch and integrate" in done.stdout + done.stderr and ran() == []
    assert _git(clone, "pull", "-q", "--rebase", "origin", "main").returncode == 0
    assert _git(clone, *push).returncode == 0 and ran() == []
    # A push that reaches one of them runs it, and a translation edited by hand is compared too.
    (clone / "pcc/proof/add_source.py").write_text("# by hand\n")
    _commit(clone, "by hand")
    done = _git(clone, *push)
    assert done.returncode != 0 and "add_source.py: no translator" in done.stdout + done.stderr and "add" in ran()
    (clone / "pcc/proof/add_source.py").write_text("# plus\n")
    (clone / "pcc/runtime/sub.py").write_text("def sub(): return 1\n")
    _commit(clone, "right again")
    assert _git(clone, *push).returncode == 0 and ran() == ["sub"]


def test_install_leaves_another_hook_alone(clone):
    hook = clone / ".git/hooks/pre-push"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nexit 0\n")
    code, out, _ran = _compare(clone, "--install")
    assert code != 0 and "is there already" in out and hook.read_text() == "#!/bin/sh\nexit 0\n"


def test_another_python_is_refused(clone):
    (clone / ".python-version").write_text("3.0.0\n")
    code, out, ran = _compare(clone)
    assert code != 0 and "needs Python 3.0.0" in out and ran == []
