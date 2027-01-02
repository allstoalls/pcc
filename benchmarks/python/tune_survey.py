"""Acquire observations on unmodified feature programs. Never grade a trial here."""

from __future__ import annotations

import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys

from benchmarks import bench_pcc_user as user
from benchmarks.python import feature_costs as costs, feature_report
from scripts import linux_program, pcc_instruction_ratchet as instructions, pcc_optimization_trials as trials


def git(*args):
    return subprocess.run(["git", *args], cwd=trials.ROOT, check=True, text=True,
                          capture_output=True, timeout=45).stdout.strip()


def survey(root, archive, out, groups, batches, repeats):
    """Build every group once on HEAD, then verify all answers and identities."""
    registry = costs.groups()
    if (not groups or len(set(groups)) != len(groups) or not set(groups) <= registry.keys()
            or batches < 1 or repeats < 3):
        raise ValueError("need distinct registered groups, positive batches and at least three repeats")
    revision = git("rev-parse", "HEAD")
    if not instructions.source_matches(root, revision):
        raise ValueError("survey requires a clean compiler matching HEAD")
    drivers = {"pcc0": [sys.executable, "-B", "-m", "pcc"]}
    settings = dict(size=64, batches=batches, repeats=repeats, timeout=420)
    inputs = costs.measurement_inputs(root, archive, drivers)
    report = dict(schema="pcc.python-feature-costs.v1", revision=revision, inputs=inputs,
                  python=sys.version, platform=sys.platform, host=platform.release(),
                  settings=settings, groups={})
    for group in groups:
        print("Checking", group, flush=True)
        data = costs.compare(group, registry[group], out / group, root, archive, drivers, symbols=True, **settings)
        report["groups"][group] = data
        trials._save(out / "costs.json", report)
    if inputs != costs.measurement_inputs(root, archive, drivers) or git("rev-parse", "HEAD") != revision:
        raise ValueError("survey inputs changed")
    rows, _, failed = feature_report.collect([report], registry)
    if failed or not rows:
        raise ValueError("incomplete survey")
    return report


def _answers(text, feature):
    rows = costs.parse_output(text, [feature], 64)
    return {str(count): answer for (_, count), (answer, _) in rows.items()}


def check_sampler():
    """Ask before the survey. Afterwards its minutes are spent."""
    if sys.platform == "linux" and platform.machine() == "x86_64":
        linux_program.check_sampling()
    elif sys.platform != "darwin":
        raise ValueError("sampling needs macOS or Linux on x86-64, use --profiles 0 elsewhere")


def _sampled(image, arguments, env, destination):
    """One launch under this system's sampler: pid, output, raw evidence and folded stacks."""
    if sys.platform == "linux":
        sample = destination / "startup.sample"
        command = [*linux_program.command("sample", sample), str(image), *arguments]
        output, _ = costs.invoke(command, env, destination, 240)
        pid, folded = linux_program.fold(sample.read_text(), linux_program.read_functions(image))
        return pid, output, sample, folded
    from scripts import pcc_flamegraph, pcc_profile

    pid, answer, sample = pcc_profile._capture_launch(image, destination, env, 240, arguments=arguments)
    raw = sample.read_text(errors="replace")
    base = pcc_profile._process_load(raw, pid, image.name, checked_launch=True)
    symbols = pcc_profile._symbols(image)
    if not symbols:
        raise ValueError("missing image symbols")
    folded = pcc_flamegraph._fold(raw, image.name, symbols, base - pcc_profile._text_vmaddr(image))
    return pid, answer[0], sample, folded


def profile(report, out, row, destination):
    """Measure disjoint self samples on one verified executable and one operation."""
    feature, group = row["feature"], row["group"]
    folder = out / group
    image = (folder / "pcc0/program").resolve(strict=True)
    source = folder / "src/run.py"
    data = report["groups"][group]
    for path in (image, *source.parent.rglob("*.py")):
        if data["inputs"].get(str(path)) != trials.sha(path):
            raise ValueError("different program or workload")
    destination.mkdir()
    # Target roughly a second of real work. Sampling includes startup, so
    # keep samples outside the workload visible in the denominator.
    batches = max(1, min(100000, round(1.2e9 / (row["native"] * 1344))))
    args = ["64", str(batches), feature]
    env = user._program_environment(destination)
    ref, _ = costs.invoke([*costs.reference_command(group, source), *args], env, destination, 240)
    pid, answer, sample, folded = _sampled(image, args, env, destination)
    if _answers(ref, feature) != _answers(answer, feature) or trials.sha(image) != data["inputs"][str(image)]:
        raise ValueError("profile output or program changed")
    if not sum(folded.values()):
        raise ValueError("no CPU samples")
    stacks = destination / "stacks.folded"
    stacks.write_text("".join(f"{key} {n}\n" for key, n in sorted(folded.items())))
    receipt = dict(pid=pid, feature=feature, image=trials.sha(image), sample=trials.sha(sample),
                   stacks=trials.sha(stacks), batches=batches, answers=_answers(ref, feature))
    trials._save(destination / "profile.json", receipt)
    return receipt, folded


def _build(arm):
    """Fresh sources at one stable path keep embedded filenames identical."""
    source = arm / "source"
    staging = arm.parent / ".feature-build"
    if staging.exists():
        raise ValueError(f"another build or interrupted snapshot at {staging}")
    source.rename(staging)
    try:
        env = dict(os.environ, PYTHONPATH=str(staging), PYTHONDONTWRITEBYTECODE="1")
        command = [sys.executable, "-B", "scripts/build_runtime_archive.py",
                   "--timeout", "1350", "--out", str(arm / "build")]
        build = subprocess.run(command, cwd=staging, env=env, check=True, text=True,
                               stdout=subprocess.PIPE, timeout=1680)
        (arm / "build.log").write_text(build.stdout)
        runtime = Path(build.stdout.splitlines()[-1]).resolve(strict=True)
        return source / runtime.relative_to(staging)
    finally:
        staging.rename(source)


def _inherit_origin(arm, previous):
    parent = previous / "step-origin"
    origin = parent.read_text().strip() if parent.exists() else str(previous.resolve())
    (arm / "step-origin").write_text(origin + "\n")


def _seed_steps(arm, previous):
    """Give the archive builder private copies of its checkable step records."""
    old = previous / "source/pcc/runtime/build_owned"
    new = arm / "source/pcc/runtime/build_owned"
    copied = 0
    for directory in old.glob("*/*/libpy_runtime_pcc_py.a.objects"):
        target = new / directory.relative_to(old)
        target.mkdir(parents=True)
        for path in directory.iterdir():
            if path.name.endswith((".step.json", ".o", ".ll")) and path.is_file():
                if not path.resolve().is_relative_to(previous.resolve()):
                    raise ValueError("step outside previous arm")
                shutil.copyfile(path, target / path.name)
                copied += path.name.endswith(".step.json")
    if not copied:
        raise ValueError("no runtime step records in previous arm")
    # Track common ancestry even through multiple rounds. An incremental
    # build cannot serve as an independent control for its own ancestor.
    _inherit_origin(arm, previous)


def freeze(name, archive=None, *, reuse_steps=None):
    """Seal HEAD into PCC_PERF_HOME. An omitted archive builds a fresh control.

    Invoke under the main checkout's process-tree guard. The isolated build
    uses the source snapshot's lock rather than re-entering the outer one.
    """
    from scripts import pcc_perf

    if archive is not None and reuse_steps is not None:
        raise ValueError("cannot seed a prebuilt archive")
    if any(not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_.-]*", value)
           for value in (name, reuse_steps) if value is not None):
        raise ValueError("invalid arm name")
    destination = pcc_perf.arm_dir(name)
    if destination.exists() or destination.is_relative_to(trials.ROOT):
        raise ValueError("use a new arm outside the checkout")
    arm = pcc_perf.seal(name)
    source = arm / "source"
    revision = json.loads((arm / "source.json").read_text())["revision"]
    if archive is None:
        if reuse_steps is not None:
            _seed_steps(arm, pcc_perf.arm_dir(reuse_steps))
        archive = _build(arm)
    elif archive.parent.name == "runtime" and (archive.parent.parent / "source.json").exists():
        _inherit_origin(arm, archive.parent.parent)
    from pcc.frontends.python.owned_runtime_build import ensure_target_runtime
    from pcc.frontends.python.pipeline_targets import host_target_triple

    runtime = arm / "runtime"
    runtime.mkdir()
    target = runtime / "libpy_runtime_pcc_py.a"
    for suffix in ("", ".provenance.json", ".capi_syms"):
        shutil.copyfile(str(archive) + suffix, str(target) + suffix)
    ensure_target_runtime(str(source / "pcc/runtime"), host_target_triple(), explicit_archive=str(target))
    if not instructions.source_matches(source, revision):
        raise ValueError("changed frozen compiler")
    (arm / "revision").write_text(revision + "\n")
    return arm
