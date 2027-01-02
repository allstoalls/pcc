"""Controls for the accepted instruction counts. Nothing is compiled here."""
import copy
import json
import subprocess
from types import SimpleNamespace

import pytest

from scripts import pcc_instruction_ratchet as ratchet

HOST = ["darwin", "27.2.0", "arm64"]
FIRST, SECOND = "a" * 40, "b" * 40


def report(revision=SECOND, scale=1.0, noise=0.0, names=("loop", "objects")):
    counts = [round(1_000_000 * scale * (1 + noise * step / 400)) for step in range(5)]
    return dict(schema=ratchet.REPORT, host=HOST, revision=revision, programs={
        name: dict(program="p-" + name, instructions=list(counts), cpython_instructions=500_000) for name in names})


@pytest.fixture
def baseline():
    return ratchet.accept(None, report(FIRST))


def verdicts(base, new):
    return {name: row["verdict"] for name, row in ratchet.compare(base, new).items()}


@pytest.mark.parametrize("scale, verdict", [(1.009, "same"), (1.011, "regression"), (0.991, "same"), (0.98, "gain")])
def test_one_percent_floor_for_a_stable_program(baseline, scale, verdict):
    assert verdicts(baseline, report(scale=scale)) == dict(loop=verdict, objects=verdict)


def test_a_program_with_its_own_noise_stays_unresolved(baseline):
    # 10% between the smallest and largest count: a shift of 8% proves nothing.
    noisy = report(scale=1.08, noise=10)
    assert verdicts(baseline, noisy)["loop"] == "unresolved"
    assert ratchet.accept(baseline, noisy)["programs"] == baseline["programs"]
    assert verdicts(baseline, report(scale=1.4, noise=10))["loop"] == "regression"


def test_small_losses_add_up_against_the_best_accepted_result(baseline):
    base = baseline
    for scale in (1.004, 1.008):
        base = ratchet.accept(base, report(scale=scale))
        assert base["programs"] == baseline["programs"]
    # Only 0.4% more than the previous run, 1.2% more than the accepted one.
    assert verdicts(base, report(scale=1.012))["loop"] == "regression"


def test_a_gain_tightens_the_baseline(baseline):
    better = ratchet.accept(baseline, report(scale=0.9))
    assert better["programs"]["loop"]["revision"] == SECOND
    assert verdicts(better, report(FIRST))["loop"] == "regression"


def test_a_loss_needs_a_reason_that_stays_in_the_file(baseline):
    slower = report(scale=1.05)
    with pytest.raises(ValueError, match="need a reason"):
        ratchet.accept(baseline, slower)
    accepted = ratchet.accept(baseline, slower, because="Checks integer overflow")
    assert accepted["history"] == [dict(revision=SECOND, accepted_losses_pct=dict(loop=5.0, objects=5.0),
                                        because="Checks integer overflow")]
    assert baseline["history"] == []


def test_a_rebase_cannot_carry_other_code(baseline):
    moved = dict(report(FIRST, scale=1.3), host=["darwin", "28.0.0", "arm64"])
    with pytest.raises(ValueError, match="different host"):
        ratchet.compare(baseline, moved)
    with pytest.raises(ValueError, match="rebase needs the accepted revision"):
        ratchet.accept(baseline, dict(moved, revision=SECOND), rebase="New macOS")
    rebased = ratchet.accept(baseline, moved, rebase="New macOS")
    assert rebased["host"] == moved["host"] and rebased["history"][0]["rebase"] == "New macOS"


def test_programs_cannot_change_or_disappear(baseline):
    with pytest.raises(ValueError, match="missing programs"):
        ratchet.compare(baseline, report(names=("loop",)))
    with pytest.raises(ValueError, match="cannot drop"):
        ratchet.accept(baseline, report(FIRST, names=("loop",)), rebase="Fewer programs")
    changed = report()
    changed["programs"]["loop"]["program"] = "other"
    with pytest.raises(ValueError, match="different program"):
        ratchet.compare(baseline, changed)
    more = report(names=("loop", "objects", "strings"))
    assert verdicts(baseline, more)["strings"] == "new"
    assert "strings" in ratchet.accept(baseline, more)["programs"]


def test_incomplete_or_uncommitted_reports_are_refused(baseline):
    short = report()
    short["programs"]["loop"]["instructions"].pop()
    with pytest.raises(ValueError, match="at least 5"):
        ratchet.compare(baseline, short)
    with pytest.raises(ValueError, match="committed revision"):
        ratchet.accept(baseline, report(revision=None))


def test_command_exit_codes(baseline, tmp_path, monkeypatch, capsys):
    base, new = tmp_path / "base.json", tmp_path / "report.json"

    def run(command, value, *options):
        new.write_text(json.dumps(value))
        return ratchet.main([command, str(new), "--baseline", str(base), *options])

    assert run("check", report()) == 2
    assert run("accept", report(FIRST)) == 0
    assert json.loads(base.read_text()) == baseline
    assert run("check", report()) == 0
    assert run("check", report(scale=1.02)) == 1
    assert "regression" in capsys.readouterr().out
    assert run("accept", report(scale=1.02)) == 2
    assert json.loads(base.read_text()) == baseline
    assert run("check", dict(report(), host=["linux", "6", "x86_64"])) == 2
    # Neither a missing report nor a failed build may look like a regression.
    assert ratchet.main(["check", str(tmp_path / "none.json"), "--baseline", str(base)]) == 2

    def fail(*args, **kwargs):
        raise RuntimeError("the program did not compile")

    monkeypatch.setattr(ratchet, "measure", fail)
    assert ratchet.main(["measure", "--source-root", str(tmp_path), "--archive", str(base),
                         "--out", str(tmp_path / "out")]) == 2
    assert "did not compile" in capsys.readouterr().err


def test_source_root_has_to_be_the_named_revision(tmp_path, monkeypatch):
    def git(*args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *args], cwd=tmp_path,
                              check=True, capture_output=True, text=True).stdout.strip()

    (tmp_path / "pcc").mkdir()
    source = tmp_path / "pcc" / "a.py"
    source.write_text("x = 1\n")
    git("init", "-q")
    git("add", ".")
    git("commit", "-q", "-m", "base")
    monkeypatch.setattr(ratchet, "ROOT", tmp_path)
    revision = git("rev-parse", "HEAD")
    assert ratchet.source_matches(tmp_path, revision)
    source.write_text("x = 2\n")
    assert not ratchet.source_matches(tmp_path, revision)
    source.write_text("x = 1\n")
    (tmp_path / "pcc" / "extra.py").write_text("")
    assert not ratchet.source_matches(tmp_path, revision)


@pytest.mark.parametrize("output, message", [(("7\n", ""), None), (("8\n", ""), "differs from CPython"),
                                             (("7\n", "warning"), "differs from CPython")])
def test_a_wrong_answer_is_no_measurement(tmp_path, monkeypatch, output, message):
    def compile_program(folder, root, archive, driver, source, timeout, *, host):
        folder.mkdir()
        (folder / "program").write_bytes(b"image")
        return folder / "program", {}

    launches = iter(range(100, 200))

    def run(command, env, directory, name, timeout):
        if name == "cpython":
            return dict(instructions=50), ("7\n", "")
        return dict(instructions=next(launches)), output

    monkeypatch.setattr(ratchet.feature_costs, "compile_program", compile_program)
    monkeypatch.setattr(ratchet.user, "measure", run)
    if message:
        with pytest.raises(ValueError, match=message):
            ratchet._program("startup", tmp_path, tmp_path, tmp_path, 5, HOST)
        return
    row = ratchet._program("startup", tmp_path, tmp_path, tmp_path, 5, HOST)
    # The first launch of a fresh image is not a sample.
    assert row["instructions"] == [101, 102, 103, 104, 105] and row["cpython_instructions"] == 50


def test_each_counter_has_its_own_baseline(baseline, monkeypatch):
    monkeypatch.setattr(ratchet.sys, "platform", "linux")
    monkeypatch.setattr(ratchet.os, "uname", lambda: SimpleNamespace(release="6.18", machine="x86_64"))
    monkeypatch.setattr(ratchet.linux_program, "simulator", lambda: "cachegrind-3.22.0")
    monkeypatch.setattr(ratchet.linux_program, "has_counter", lambda: False)
    simulated = ratchet.host()
    monkeypatch.setattr(ratchet.linux_program, "has_counter", lambda: True)
    hardware = ratchet.host()
    assert simulated == ["linux", "cachegrind-3.22.0", "x86_64"] and hardware == ["linux", "6.18", "x86_64"]
    assert len({ratchet.baseline_path(machine) for machine in (HOST, simulated, hardware)}) == 3

    # A simulated count repeats itself, so two launches are enough. Hardware needs five.
    def counted(machine, launches, scale=1.0):
        programs = {name: dict(row, instructions=row["instructions"][:launches])
                    for name, row in report(FIRST, scale=scale)["programs"].items()}
        return dict(report(FIRST), host=machine, programs=programs)

    first = ratchet.accept(None, counted(simulated, 2))
    assert verdicts(first, counted(simulated, 2, 1.02))["loop"] == "regression"
    for other in (baseline, ratchet.accept(None, counted(hardware, 5))):
        with pytest.raises(ValueError, match="different host"):
            ratchet.compare(other, counted(simulated, 2))
    with pytest.raises(ValueError, match="at least 2"):
        ratchet.compare(first, counted(simulated, 1))
    with pytest.raises(ValueError, match="at least 5"):
        ratchet.compare(ratchet.accept(None, counted(hardware, 5)), counted(hardware, 2))


def test_a_simulated_program_runs_every_launch_in_the_simulator(tmp_path, monkeypatch):
    def compile_program(folder, root, archive, driver, source, timeout, *, host):
        folder.mkdir()
        (folder / "program").write_bytes(b"image")
        return folder / "program", {}

    counts = iter((50, 100, 101))
    monkeypatch.setattr(ratchet.feature_costs, "compile_program", compile_program)
    monkeypatch.setattr(ratchet.linux_program, "simulated", lambda *a: (next(counts), ("7\n", "")))
    monkeypatch.setattr(ratchet.user, "measure", lambda *a: pytest.fail("used the hardware counter"))
    row = ratchet._program("startup", tmp_path, tmp_path, tmp_path, 2, ["linux", "cachegrind-3.22.0", "x86_64"])
    assert row["instructions"] == [100, 101] and row["cpython_instructions"] == 50


def test_committed_baselines_cover_the_current_programs():
    files = sorted(ratchet.BASELINES.glob("programs-*.json"))
    assert files
    for path in files:
        data = json.loads(path.read_bytes())
        assert path == ratchet.baseline_path(data["host"])
        assert data["schema"] == ratchet.BASELINE
        # Editing a program needs a rebase, or its old count means nothing.
        assert {name: row["program"] for name, row in data["programs"].items()} == {
            name: ratchet.sha(ratchet.SCENARIOS / (name + ".py")) for name in ratchet.PROGRAMS}
        unchanged = copy.deepcopy(data)
        same = dict(schema=ratchet.REPORT, host=data["host"], revision=data["revision"], programs=data["programs"])
        assert {r["verdict"] for r in ratchet.compare(unchanged, same).values()} <= {"same", "unresolved"}
