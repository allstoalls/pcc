"""Functional checks of the CPython side and the timing report. No benchmark runs."""
import ast
import contextlib
import json
import os
import subprocess
import sys
import time

import pytest

from benchmarks.python import feature_costs as costs


def _checked_rows(tmp_path, group, names, features=()):
    script = costs.prepare(group, tmp_path / "src")
    # The fixed answers and scaled result checks are exercised on CPython.
    # Replace the clock so this is only a correctness test.
    driver = """
import itertools, runpy, sys, time
sys.path.insert(0, sys.argv.pop(1))
sys.argv.pop(0)
time.perf_counter_ns = itertools.count(1).__next__
runpy.run_path(sys.argv[0], run_name="__main__")
"""
    result = subprocess.run(
        [*costs.reference_command(group, script)[:-1], "-I", "-c", driver, str(script.parent), str(script), "64", "2", *features],
        capture_output=True, text=True, timeout=20,
    )
    assert (result.returncode, result.stderr) == (0, ""), result.stderr
    rows = costs.parse_output(result.stdout, names, 64)
    assert all(elapsed == 1 for _, elapsed in rows.values())
    return rows


def test_focused_pairs_keep_sizes_and_registry_order(tmp_path):
    from benchmarks.python.feature_trials import selected_names

    features = ["python.calls.keyword-only-methods", "python.classes.list-set-bases"]
    names = selected_names("classes", features)
    assert names == features[::-1]
    rows = _checked_rows(tmp_path, "classes", names, features)
    assert list(rows) == [(name, count) for name in names for count in (64, 256, 1024)]
    assert selected_names("classes", []) == costs.groups()["classes"]
    for invalid in (features * 2, ["python.str.upper"], ["unknown"]):
        with pytest.raises(ValueError, match="distinct features"):
            selected_names("classes", invalid)


@pytest.mark.parametrize("group", sorted(costs.groups()))
def test_individual_cost_cases_have_checked_answers(tmp_path, group):
    names = costs.groups()[group]
    rows = _checked_rows(tmp_path, group, names)
    for name in names:
        assert rows[name, 64][0] != rows[name, 1024][0] or name in {
            "core.primitive.dict_set",
        }


@pytest.mark.parametrize("host", (False, True))
def test_compile_environment_binds_runtime_sources_and_archive(tmp_path, monkeypatch, host):
    root = tmp_path / "selected"
    archive = tmp_path / "runtime" / "libpy_runtime_pcc_py.a"
    monkeypatch.setenv("PCC_RUNTIME_DIR", str(tmp_path / "builder"))
    env = costs.user.environment(tmp_path / "compiler", root, archive, host=host)
    assert env["PCC_SOURCE_ROOT"] == env["PCC_REPO_ROOT"] == str(root)
    assert env["PCC_RUNTIME_DIR"] == str(root / "pcc/runtime")
    assert env["PCC_RUNTIME_ARCHIVE"] == str(archive)
    assert env["PYTHONPYCACHEPREFIX"] == str(tmp_path / "compiler/pycache")
    assert ("PYTHONPATH" in env) is host


def test_super_cases_separate_proxy_construction_from_method_binding(monkeypatch):
    from benchmarks.python.features import data_model

    events = []
    original = data_model.Base.score

    def counted_super(cls, obj):
        events.append("proxy")
        return super(cls, obj)

    class CountedScore:
        def __get__(self, obj, owner):
            events.append("bind")
            return original.__get__(obj, owner)

    monkeypatch.setattr(data_model, "super", counted_super, raising=False)
    monkeypatch.setattr(data_model.Base, "score", CountedScore())
    for name, expected in (
        ("super-explicit", ["proxy", "bind"] * 4),
        ("super-proxy", ["proxy"] + ["bind"] * 4),
        ("super-bound", ["proxy", "bind"]),
    ):
        operation, answer = data_model.CASES["core.data-model." + name]
        events.clear()
        assert operation(4) == 12
        assert events == expected
        assert operation(64) == answer == 64 * 63


def test_radix_text_reads_rendered_characters_and_round_trips():
    from benchmarks.python.features import radix_text

    alphabet = "0123456789abcdef"
    for count in (0, 1, 16, 17, 64, 1024):
        values = [i * 257 - 4096 for i in range(count)]
        for render, base in ((radix_text.binary, 2), (radix_text.octal, 8), (radix_text.hexadecimal, 16)):
            assert render(count) == sum(ord("-" if n < 0 else "0") + ord(alphabet[abs(n) % base])
                                        for n in values)
        assert radix_text.round_trip(count) == 3 * sum(values)


def test_integer_reads_keep_base_and_unicode_controls_distinct():
    from benchmarks.python.features import radix_text

    for operation, answers in (
        (radix_text.decimal, (123, -7, 1001, 42)),
        (radix_text.infer_base, (255, -63, 5, 1234)),
        (radix_text.base36, (35, 36, -10, 1295)),
        (radix_text.separators, (12345, 9, 10, -11)),
        (radix_text.unicode_digits, (123, 7, 5, -4)),
        (radix_text.large, (1, 255)),
    ):
        for count in (0, 1, 3, 4, 64, 257):
            rounds, tail = divmod(count, len(answers))
            assert operation(count) == rounds * sum(answers) + sum(answers[:tail])


def test_each_documented_builtin_has_its_own_call():
    # https://docs.python.org/3.15/builtins/functions.html
    # Discover the public callables in a fresh interpreter with no site
    # hooks. Exception classes have their own reference chapter.
    source = """
import builtins
for name, value in vars(builtins).items():
    if (not name.startswith('_') or name == '__import__') and callable(value):
        if not isinstance(value, type) or not issubclass(value, BaseException):
            print(name)
"""
    run = subprocess.run([sys.executable, "-I", "-S", "-c", source],
                         capture_output=True, text=True, check=True, timeout=10)
    inventory = costs.builtin_inventory()
    assert set(inventory) == set(run.stdout.splitlines()) | {"help"}
    assert [k for k, row in inventory.items() if row["site"]] == ["help"]
    seen = set()
    for group in {row["group"] for row in inventory.values()}:
        assert ("-S" in costs.reference_command(group, "run.py")) == (group != "builtin_site")
        tree = ast.parse((costs.FEATURES / (group + ".py")).read_bytes())
        funcs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
        cases, = [n.value for n in tree.body if isinstance(n, ast.Assign)
                  if any(isinstance(t, ast.Name) and t.id == "CASES" for t in n.targets)]
        for key, entry in zip(cases.keys, cases.values, strict=True):
            name = ast.literal_eval(key).removeprefix("core.builtin.")
            func = funcs[entry.elts[0].id]
            assert (group, func.name) not in seen
            seen.add((group, func.name))
            assert any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                       and n.func.id == name for n in ast.walk(func)), name
    assert len(seen) == len(inventory)


def test_each_language_node_has_source_outside_the_runner():
    inventory = costs.syntax_inventory()
    assert not [tag for tag, row in inventory.items() if not row["examples"]]
    assert "patterns" in inventory["MatchClass"]["examples"]
    assert "declarations" in inventory["TypeVarTuple"]["examples"]
    assert "protocols" in inventory["TryStar"]["examples"]
    assert "primitives" not in inventory["TemplateStr"]["examples"]
    assert all((costs.ROOT / path).is_file() for row in inventory.values()
               for path in row["examples"].values())


def test_feature_coverage_distinguishes_runtime_from_other_boundaries():
    inventory = costs.inventory()
    assert inventory["python.str.upper"]["group"] == "operations"
    assert inventory["python.lexical.template-strings"]["group"] == "declarations"
    assert inventory["python.imports.private-dotted"] == {
        "route": "runtime", "status": "supported", "group": "private_imports",
    }
    assert inventory["python.classes.builtin-container-bases"] == {
        "route": "runtime", "status": "supported", "group": "mutable_binary",
    }
    assert inventory["python.classes.owned-module-bases"]["route"] == "diagnostic"
    assert inventory["python.capi-buffer-slots"]["route"] == "extension"
    assert inventory["python.asyncio.tls-servers"]["route"] == "integration"
    assert inventory["core.iter.reversed"]["status"] == "supplemental"
    ids = {r["id"] for r in json.loads((costs.ROOT / "specs/features/python.json").read_bytes())["features"]}
    assert ids == {key for key in inventory if key.startswith("python.")}


def test_mismatch_in_any_run_prevents_a_timing_result():
    key = ("python.str.upper", 64)
    samples = [
        {"cpython": {key: (832, 2000)}, "pcc0": {key: (832, 3200)}},
        {"pcc0": {key: (832, 1280)}, "cpython": {key: (832, 2560)}},
        {"cpython": {key: (832, 5120)}, "pcc0": {key: (832, 2560)}},
    ]
    row, = costs.summarize(samples, 2)
    assert row["ns_per_iteration"] == {"cpython": 30, "pcc0": 15}
    assert row["relative_time"] == {"pcc0": 0.5}
    samples[-1]["pcc0"][key] = 830, 1280
    with pytest.raises(ValueError, match="returned 830, expected 832"):
        costs.summarize(samples, 2)


def test_every_size_must_have_one_valid_observation():
    good = "op 64 3 4\nop 256 5 7\nop 1024 8 11\n"
    assert len(costs.parse_output(good, ["op"], 64)) == 3
    for text in (good + good, good.replace("op 64 3 4\n", ""), good.replace("8 11", "8 0")):
        with pytest.raises(ValueError):
            costs.parse_output(text, ["op"], 64)



def test_feature_pairs_compare_each_size_and_withhold_noisy_wins():
    from benchmarks.python.feature_trials import score

    samples = []
    for i in range(6):
        row = {}
        for arm, elapsed in (("cpython", 800), ("base", 1000), ("control", 1010), ("trial", 600)):
            row[arm] = {("core.test", size): (size * 2, elapsed * size) for size in (64, 256, 1024)}
        samples.append(row)
    # A single noisy control pair disqualifies this size, not the whole run.
    samples[2]["control"]["core.test", 256] = 512, 1500 * 256
    results = score(samples, 2)
    assert [r["comparison"]["verdict"] for r in results] == ["gain", "inconclusive", "gain"]
    assert results[0]["comparison"]["wins"] == 5
    assert results[0]["ns_per_iteration"]["trial"] == 300
    with pytest.raises(ValueError, match="five complete"):
        score(samples[:-1], 2)
    samples[0]["trial"]["core.test", 1024] = 17, 300
    with pytest.raises(ValueError, match="returned 17"):
        score(samples, 2)


@pytest.fixture
def performance_lock(tmp_path, monkeypatch):
    """Keep the tests off the lock that real builds share."""
    from scripts import pcc_optimization_trials as trials

    path = tmp_path / "performance.lock"
    monkeypatch.setattr(trials, "performance_lock_path", lambda root: path)
    return path


def test_a_group_holds_the_lock_and_the_wait_for_quiet_does_not(performance_lock, monkeypatch):
    from scripts import pcc_optimization_trials as trials
    from scripts.file_lock import exclusive_file_lock

    other = contextlib.ExitStack()
    seen = []

    def quiet(_):
        seen.append(trials._building())
        if len(seen) == 1:
            other.enter_context(exclusive_file_lock(performance_lock))
        if len(seen) == 3:  # somebody built through two windows, one of them busy
            other.close()
            raise TimeoutError
        return [len(seen)] * 3

    monkeypatch.setattr(trials, "_quiet", quiet)
    admission = trials.Admission(300)
    with admission.turn() as samples:
        assert trials._building() and samples == [4, 4, 4]
    assert seen == [False, True, True, False] and not trials._building()
    with admission.turn(quiet=False) as samples:
        assert trials._building() and samples == []
    assert len(seen) == 4 and not trials._building()


def test_a_busy_desktop_stops_the_wait_early(performance_lock, monkeypatch):
    from scripts import pcc_optimization_trials as trials

    limits = []

    def quiet(deadline):
        limits.append(deadline - time.monotonic())
        raise TimeoutError

    monkeypatch.setattr(trials, "_quiet", quiet)
    with pytest.raises(TimeoutError), trials.Admission(1800).turn():
        pytest.fail("measured on a busy host")
    assert len(limits) == 1 and trials.IDLE_LIMIT - 5 < limits[0] <= trials.IDLE_LIMIT


@pytest.mark.parametrize("active", [True, False])
def test_a_trial_never_waits_for_the_lock_of_its_own_guard(performance_lock, active):
    from scripts import pcc_optimization_trials as trials

    performance_lock.write_text(json.dumps(dict(active=active, pid=os.getppid())))
    if active:
        with pytest.raises(ValueError, match="--no-performance-lock"), trials.performance_lock():
            pytest.fail("took the lock")
        return
    with trials.performance_lock():
        assert trials._building()


@pytest.mark.usefixtures("performance_lock")
@pytest.mark.parametrize("scenario", ["target", "small", "wrong", "busy", "wait", "group", "late", "recheck"])
def test_feature_pairs_stop_before_spending_another_opportunity(tmp_path, monkeypatch, scenario):
    from benchmarks.python import feature_trials as runner

    t = runner.trials
    calls = []
    names = ["target", "neighbour"]
    plan = dict(commands={k: [k] for k in ("cpython", *t.ARMS)}, size=64, batches=1,
                pairs=5, features=names, target=None if scenario == "group" else "target",
                orders=[t.order("python-features", i) for i in range(-1, 5)],
                rechecks="report" if scenario == "recheck" else None)

    def quiet(_):
        if scenario == "wait":
            raise TimeoutError
        return [1, 2, 3]

    def invoke(cmd, *_):
        assert t._building()
        index = len(calls) // 4
        calls.append(cmd[0])
        lines = []
        for name in names:
            for count in (64, 256, 1024):
                cost, answer = 100, 42
                if cmd[0] == "trial":
                    cost = 102 if name == "target" else 70
                    if scenario == "small" and count == 64:
                        cost = 150
                    if scenario == "late" and index > 1:
                        cost = 80
                    if scenario == "wrong" and index == 1:
                        answer = 43
                lines.append(f"{name} {count} {answer} {cost}")
        return "\n".join(lines), 1

    monkeypatch.setattr(t, "_quiet", quiet)
    monkeypatch.setattr(runner.host, "sample", lambda: None)
    monkeypatch.setattr(runner.host, "window", lambda *_: dict(
        background_percent=75 if scenario in ("wrong", "busy") else 5))
    monkeypatch.setattr(costs, "invoke", invoke)
    if scenario == "wrong":
        with pytest.raises(ValueError, match="differs from the CPython"):
            runner._execution_pairs(plan, tmp_path, names, 60, 300)
        assert len(calls) == 8
        return
    report = runner._execution_pairs(plan, tmp_path, names, 60, 300)
    if scenario in ("group", "late", "recheck"):
        assert len(calls) == 24 and len(report["results"]) == 6
        assert report["results"][-1]["comparison"]["wins"] == 5
        return
    reason, expected = dict(target=("insufficient_possible_wins", 12), small=("adverse_trend", 8),
                            busy=("repeated_exclusion", 16), wait=("wait_limit", 4))[scenario]
    assert report["schema"] == t.STOPPED and report["result"]["reason"] == reason
    assert len(calls) == expected and not (tmp_path / "report.json").exists()
    assert len(report["attempts"]) == len(calls) // 4


def test_a_recheck_measures_only_the_suspects_on_twice_the_pairs():
    from benchmarks.python import feature_trials as runner

    def report(*slower):
        return dict(group="library", size=64, batches=8, pairs=7, results=[
            dict(feature=name, count=n, comparison=dict(verdict="loss" if (name, n) in slower else "gain"))
            for name in costs.groups()["library"] for n in (64, 256, 1024)])

    first, second = costs.groups()["library"][:2]
    data = report((second, 64), (second, 256), (first, 1024))
    options = runner.recheck_options(data, "library", 5)
    assert options == dict(features=[first, second], pairs=14, size=64, batches=8,
                           rechecks=runner.trials.digest(data))
    assert runner.recheck_options(data, "library", 40)["pairs"] == 40
    for other, group in ((report(), "library"), (data, "operations")):
        with pytest.raises(ValueError, match="suspected loss"):
            runner.recheck_options(other, group, 5)


@pytest.mark.parametrize("completed", [0, 1])
def test_only_a_series_without_a_measured_pair_accepts_a_new_driver(tmp_path, monkeypatch, completed):
    from benchmarks.python import feature_resume as resume

    old, new = tmp_path / "old", tmp_path / "new"
    new.mkdir()
    inputs = {"python": "p", "/driver.py": "1"}
    for arm in resume.trials.ARMS:
        (old / arm).mkdir(parents=True)
        (old / arm / "program").write_text(arm)
        inputs[str(old / arm / "program")] = resume.trials.sha(old / arm / "program")
    keys = "schema group revisions driver size batches pairs orders features target".split()
    plan = dict.fromkeys(keys, 1) | dict(inputs=inputs, commands=dict(cpython=["python"]))
    saved = dict(plan=plan, result=dict(completed=completed), attempts=[dict(launch_ns={})])
    now = dict(plan, inputs={"python": "p", "/driver.py": "2"})
    monkeypatch.setattr(costs, "check_native_linkage", lambda path: [])
    if completed:
        with pytest.raises(ValueError, match="changed measurement tool"):
            resume.reuse(old, saved, now, new, ["/driver.py"])
        return
    images = resume.reuse(old, saved, now, new, ["/driver.py"])
    assert {arm: path.read_text() for arm, path in images.items()} == {arm: arm for arm in images}


@pytest.mark.usefixtures("performance_lock")
def test_resume_feature_queue_after_load_stop(tmp_path, monkeypatch):
    from benchmarks.python import feature_trials as runner

    names = ["python.stdlib.math"]
    queue = tmp_path / "pause.json"
    roots = {arm: tmp_path / arm for arm in runner.ARMS}
    for arm, root in roots.items():
        (root / "source/pcc").mkdir(parents=True)
        (root / "source/pcc/owner.py").write_text("x = 0")
        (root / "revision").write_text("new" if arm == "trial" else "old")
        (root / "runtime").mkdir()
        (root / "runtime/libpy_runtime_pcc_py.a").write_text("new" if arm == "trial" else "old")
        (root / "runtime/libpy_runtime_pcc_py.a.provenance.json").write_text("{}")
    calls = []

    def build(directory, source, archive, *args, **kwargs):
        directory.mkdir()
        image = directory / "program"
        image.write_bytes(archive.read_bytes())
        return image, {}

    def invoke(command, *_):
        arm = next((k for k in runner.ARMS if command[0].endswith(f"/{k}/program")), "cpython")
        calls.append(arm)
        # Preserve the first eligible loss across the interruption.
        cost = 100 if arm != "trial" else (102 if (len(calls) - 1) // 4 == 1 else 60)
        return "\n".join(f"{names[0]} {size} 42 {cost}" for size in (64, 256, 1024)), 1

    windows = iter([[1, 2, 3], [3, 4, 5], None])

    def quiet(_):
        values = next(windows, [4, 5, 6])
        if not values:
            raise TimeoutError
        return values

    monkeypatch.setattr(costs, "compile_program", build)
    monkeypatch.setattr(costs, "check_native_linkage", lambda path: [])
    monkeypatch.setattr(costs, "invoke", invoke)
    monkeypatch.setattr(runner.trials, "_quiet", quiet)
    monkeypatch.setattr(runner.host, "sample", lambda: None)
    loads = iter([30, 5, 24])  # warmup, loss, excluded
    monkeypatch.setattr(runner.host, "window", lambda *_: dict(background_percent=next(loads, 3)))
    first = tmp_path / "first"
    options = dict(group="library", features=names, queue=queue)
    stopped = runner.compare(roots, first, **options)
    assert stopped["result"]["completed"] == 1 and queue.exists()
    monkeypatch.setattr(costs, "compile_program", lambda *a, **kw: pytest.fail("rebuilt"))
    with pytest.raises(ValueError, match="queue paused"):
        runner.compare(roots, tmp_path / "next", **options)
    with pytest.raises(ValueError, match="changed feature trial pairs"):
        runner.compare(roots, tmp_path / "changed", pairs=6, resume=first, **options)
    image = first / "trial/program"
    image.write_bytes(b"replacement")
    with pytest.raises(ValueError, match="program bytes"):
        runner.compare(roots, tmp_path / "bad", resume=first, **options)
    image.write_bytes(b"new")
    # A change can only be accepted on its target, and that needs a priced idea.
    with pytest.raises(ValueError, match="--idea"):
        runner.compare(roots, tmp_path / "target", target=names[0], resume=first, **options)
    assert not (tmp_path / "target").exists()
    report = runner.compare(roots, tmp_path / "again", resume=first, **options)
    assert not queue.exists()
    assert report["resumed_from"] == stopped["evidence_sha256"]
    assert [a["pair"] for a in report["attempts"]] == [-1, 0, 1, -1, 1, 2, 3, 4]
    assert len(calls) == 32 and len(report["launches_ns"]) == 6
    assert report["results"][-1]["comparison"]["wins"] == 4
    assert report["results"][-1]["comparison"]["losses"] == 1
    assert (first / "stopped.json").exists() and (tmp_path / "again/report.json").exists()
    stopped["attempts"][1]["preflight"] = [99]
    (first / "stopped.json").write_text(json.dumps(stopped))
    with pytest.raises(ValueError, match="intact"):
        runner.compare(roots, tmp_path / "tampered", resume=first, **options)


def test_feature_pairs_require_an_independent_byte_identical_control(tmp_path):
    from benchmarks.python.feature_trials import check_controls

    paths = {name: tmp_path / name for name in ("base", "trial", "control")}
    for name, path in paths.items():
        path.write_bytes(b"new" if name == "trial" else b"base")
    digests = check_controls(paths)
    assert digests["base"] == digests["control"] != digests["trial"]
    with pytest.raises(ValueError, match="independently"):
        check_controls(dict(paths, control=paths["base"]))
    paths["control"].write_bytes(b"different")
    with pytest.raises(ValueError, match="differs"):
        check_controls(paths)


def test_compile_trials_rotate_fresh_builds_and_require_the_same_images(tmp_path):
    from benchmarks.python import feature_trials as trials

    paths = {arm: tmp_path / arm for arm in trials.ARMS}
    for arm, path in paths.items():
        path.write_text("winner" if arm == "trial" else "baseline")
    expected = trials.check_controls(paths)
    calls = []

    def compile_one(arm, directory):
        directory.mkdir()
        calls.append((arm, directory))
        image = directory / "program"
        image.write_bytes(paths[arm].read_bytes())
        cpu = {"base": 10, "control": 10.1, "trial": 8}[arm]
        return image, {"cpu_s": cpu, "elapsed_ns": 100 if arm != "trial" else 110}

    report = trials.timed_builds(tmp_path, 5, compile_one, expected)
    assert len(calls) == len({directory for _, directory in calls}) == 15
    assert [arm for arm, _ in calls] == [arm for order in report["orders"] for arm in order]
    assert [[arm for arm in order if arm != "control"] for order in report["orders"]] == [
        ["base", "trial"], ["trial", "base"], ["base", "trial"], ["trial", "base"], ["base", "trial"],
    ]
    assert report["cpu_s"]["verdict"] == "gain" and report["elapsed_ns"]["verdict"] == "loss"
    assert all(row["trial"]["image_sha256"] == expected["trial"] for row in report["samples"])
    paths["trial"].write_text("different")
    (tmp_path / "drift").mkdir()
    with pytest.raises(ValueError, match="reproduce"):
        trials.timed_builds(tmp_path / "drift", 5, compile_one, expected)
    with pytest.raises(ValueError, match="five"):
        trials.timed_builds(tmp_path, 4, compile_one, expected)


@pytest.mark.parametrize("system, machine, symbols, named", [
    ("linux", "x86_64", True, True), ("linux", "x86_64", False, False),
    ("linux", "aarch64", True, False), ("darwin", "arm64", True, False)])
def test_function_names_are_requested_for_the_exact_linux_image(tmp_path, monkeypatch, system, machine, symbols, named):
    seen = {}
    monkeypatch.setattr(costs.sys, "platform", system)
    monkeypatch.setattr(costs.platform, "machine", lambda: machine)
    monkeypatch.setattr(costs, "invoke", lambda command, env, *a: (seen.update(env), (None, 1))[1])
    monkeypatch.setattr(costs, "check_native_linkage", lambda image: [])
    image, _ = costs.compile_program(tmp_path / "arm", tmp_path, tmp_path / "a", ["driver"], tmp_path / "p.py", 45,
                                     host=True, symbols=symbols)
    assert seen.get("PCC_OWNED_ELF_FUNCTION_MAP_FOR") == (str(image) if named else None)


def test_timed_compilation_keeps_the_uncached_command_and_matching_archive(tmp_path, monkeypatch):
    source = tmp_path / "source"
    archive = tmp_path / "runtime.a"
    program = tmp_path / "program.py"
    folder = tmp_path / "arm"

    def measure(command, env, directory, name, timeout):
        assert command == ["driver", "--backend=self", "--no-cache", str(program), "-o", str(folder / "program")]
        assert env["PCC_RUNTIME_ARCHIVE"] == str(archive) and env["PYTHONPATH"] == str(source)
        assert env["PCC_RUNTIME_LINK_CACHE_DIR"] == "off"
        assert (directory, name, timeout) == (folder, "build", 45)
        return dict(cpu_s=1.5, elapsed_ns=2_000_000_000), ("", "")

    monkeypatch.setattr(costs.user, "measure", measure)
    monkeypatch.setattr(costs, "check_native_linkage", lambda image: [image.name])
    image, result = costs.compile_program(folder, source, archive, ["driver"], program, 45, host=True, timed=True)
    assert image == folder / "program" and result["libraries"] == ["program"]
    assert result["cpu_s"] == 1.5 and result["elapsed_ns"] == 2_000_000_000
