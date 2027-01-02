"""Workers of a native compiler are copies of one process that is a child of the command."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.frontends.python import worker_process_pool, worker_process_template

PROGRAM = '''
import os
import subprocess
import sys

from pcc.frontends.python import worker_process_template
from pcc.frontends.python.worker_process_pool import (
    run_chained_worker_processes, run_weighted_worker_processes, run_worker_processes,
)

prepared = 0


def prepare():
    global prepared
    prepared += 1


def work(arguments):
    kind, path = arguments[1:3]
    if kind == "fail":
        sys.exit(7)
    if kind == "raise":
        raise KeyError("in a worker")
    fields = [prepared, os.getppid() == int(arguments[3]), os.getpgrp() == os.getpid(),
              os.environ.get("PCC_PY_FRONTEND_JOBS"), os.environ.get("KEPT"), os.environ.get("OTHER"),
              os.environ.get("PCC_PROGRAM_HAS_ENUM"),
              sys.argv[1:3], os.path.basename(sys.argv[0])]
    with open(path, "w") as out:
        print(*fields, sep="|", file=out)
    print("worker", kind)
    return 0


def attempt(run):
    try:
        run()
    except subprocess.CalledProcessError as error:
        print("failed", error.returncode, flush=True)


def main():
    if len(sys.argv) > 1 and sys.argv[1] in worker_process_template.WORKER_MODES:
        return work(sys.argv[1:])
    directory = sys.argv[1]
    print("command", end=";")
    worker_process_template.start_template([sys.executable], prepare, work)
    mode = sys.executable + " --pcc-python-multi-codegen-worker "

    def command(kind, name, before=""):
        return before + mode + kind + " " + os.path.join(directory, name) + " " + str(os.getpid())

    run_worker_processes([command("a", "a"), command("b", "b", "PCC_PY_FRONTEND_JOBS=3 ")], 2)
    run_weighted_worker_processes([command("c", "c")], [5], 2, 10)
    run_chained_worker_processes([command("d", "d")], [5], [command("e", "e")], [os.path.join(directory, "d")],
                                 (1, 1, 1), 2, 10)
    os.environ["PCC_PY_FRONTEND_JOBS"] = "4"
    os.environ["PCC_PROGRAM_HAS_ENUM"] = "1"
    run_worker_processes([command("f", "f")], 1)
    del os.environ["PCC_PROGRAM_HAS_ENUM"]
    # Another environment, another directory and another program start anew.
    run_worker_processes([command("g", "g", "OTHER=here ")], 1)
    os.chdir(directory)
    run_worker_processes([command("h", "h")], 1)
    os.chdir("/")
    os.chdir(os.environ["PWD"])
    sys.stdout.flush()
    attempt(lambda: run_worker_processes([command("fail", "x"), command("i", "i")], 1))
    attempt(lambda: run_worker_processes([command("raise", "x")], 1))
    template = worker_process_template._template
    if template is not None and len(sys.argv) > 2:
        os.kill(template.pid, 9)  # A template that is gone starts new processes.
        run_worker_processes([command("j", "j"), command("k", "k")], 1)
    worker_process_template.end_template()
    try:
        os.waitpid(-1, os.WNOHANG)
    except ChildProcessError:
        print("no child is left")
    return 0


sys.exit(main())
'''


@pytest.fixture(scope="module")
def program(tmp_path_factory, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python_multi

    directory = tmp_path_factory.mktemp("template")
    source = directory / "command.py"
    source.write_text(PROGRAM)
    compile_python_multi(
        [str(Path(worker_process_pool.__file__)), str(Path(worker_process_template.__file__)), str(source)],
        str(directory / "command"),
        module_names=["pcc.frontends.python.worker_process_pool", "pcc.frontends.python.worker_process_template",
                      "command"],
        entry_module="command", recursive_stdlib=True, backend="self", runtime_archive=str(pcc_runtime_archive),
    )
    return directory / "command"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX processes")
@pytest.mark.parametrize("copies", [True, False])
def test_a_worker_begins_where_its_command_prepared_it(program, tmp_path, copies):
    copied = copies and sys.platform == "linux"
    environment = {name: value for name, value in os.environ.items()
                   if name not in ("PCC_PY_FRONTEND_JOBS", "PCC_WORKER_TREE_STATE_PATH")}
    environment.update(KEPT="kept", PWD=os.getcwd(), PCC_HOST_FORK_WORKERS="1" if copies else "0")
    result = subprocess.run([str(program), str(tmp_path), *(["kill"] if copied else [])],
                            env=environment, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    # What the command had written before it made the template appears once.
    lines = result.stdout.split("\n")
    assert lines[0].startswith("command;") or result.stdout.count("command;") == 1
    assert result.stdout.count("command;") == 1
    assert [line for line in lines if line.startswith(("failed", "no child"))] == [
        "failed 7", "failed 1", "no child is left"]
    assert "KeyError: 'in a worker'" in result.stderr
    assert not (tmp_path / "i").exists()
    for name, jobs, other, anew in (
        ("a", None, None, False), ("b", "3", None, False), ("c", None, None, False), ("d", None, None, False),
        ("e", None, None, False), ("f", "4", None, False), ("g", "4", "here", True), ("h", "4", None, True),
    ) + ((("j", "4", None, True), ("k", "4", None, True)) if copied else ()):
        prepared, *fields = (tmp_path / name).read_text().strip().split("|")
        assert prepared == ("1" if copied and not anew else "0"), name
        assert fields == ["True", "True", str(jobs), "kept", str(other), "1" if name == "f" else "None",
                          str(["--pcc-python-multi-codegen-worker", name]), program.name], name


def test_every_answer_about_the_program_reaches_a_copy(monkeypatch):
    """One that did not made each worker of a program with an enum a new process."""
    from pcc.frontends.python import program_annotations

    environment = dict(os.environ)
    monkeypatch.setattr(os, "environ", environment)
    setters = [name for name in dir(program_annotations) if name.startswith("set_program_")]
    assert len(setters) >= 2
    for name in setters:
        before = dict(environment)
        before_answer = getattr(program_annotations, name)(not getattr(program_annotations, name[4:])())
        changed = {key for key in {*before, *environment} if before.get(key) != environment.get(key)}
        assert changed and all(map(worker_process_template.of_a_worker, changed)), (name, changed)
        getattr(program_annotations, name)(before_answer)


def test_the_host_makes_no_template(monkeypatch):
    monkeypatch.setattr(os, "fork", lambda: pytest.fail("a host command forked"), raising=False)
    worker_process_template.start_template([sys.executable], None, None)
    assert worker_process_template._template is None
    assert worker_process_template.worker_spec([sys.executable, "--pcc-self-backend-split-worker"], {"A": "b"}) == (
        [sys.executable, "--pcc-self-backend-split-worker"], ["A=b"])
