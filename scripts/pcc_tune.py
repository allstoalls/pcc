"""Find expensive Python operations on the current compiler and follow them across revisions.

Run scan inside the repository performance guard. Review works offline.
The survey is diagnostic. Only a separate, completed three-arm trial can win.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
from statistics import median
import sys

from benchmarks.python import feature_costs as costs, feature_report, tune_survey, tune_trials
from scripts import pcc_candidates as candidates, pcc_optimization_trials as trials, worthwhile
from scripts.file_lock import performance_lock_path

SCHEMA = "pcc.tune.survey.v1"
DEFAULT_GROUPS = ("builtin_containers", "builtin_numbers", "builtin_objects", "operations", "library")


def memory(records):
    """Index stable feature names, including rejected and inconclusive attempts.

    The latest attempt speaks for an idea. An operation that only its plan
    names has no verdict, and a busy host leaves it as untried as before.
    """
    index = defaultdict(list)
    for slug, record in sorted(records.items()):
        found = {}
        for attempt in [*reversed(record["attempts"]), dict(workload=record.get("next", ""),
                                                          verdict=None, evidence=None)]:
            for name in re.findall(r"(?<![\w.])(?:core|python)\.[\w.-]+", attempt["workload"]):
                row = found.setdefault(name.rstrip("."), dict(
                    idea=slug, status=record["status"], paths=record["paths"],
                    verdict=attempt["verdict"], evidence=attempt["evidence"], reason=record.get("reason"),
                    reopen=record.get("reopen_when"), next=record.get("next"), tried=False))
                row["tried"] |= attempt["verdict"] in ("gain", "loss", "inconclusive")
        for name, row in found.items():
            index[name].append(row)
    return index


def observations(report, registry):
    if report.get("failure") or set(report["inputs"]["drivers"]) != {"pcc0"}:
        raise ValueError("need a complete host self-backend survey")
    rows, _, failed = feature_report.collect([report], registry)
    if failed or not rows:
        raise ValueError("empty or failed survey")
    result = {}
    size = report["settings"]["size"]
    for group, data in report["groups"].items():
        for entry in data["results"]:
            if entry["count"] != size * 16:
                continue
            name = entry["feature"]
            values = [rows[name, size * n] for n in costs.SCALES]
            times = values[-1]
            samples = entry["samples_ns"]["pcc0"]
            result[name] = dict(
                feature=name, group=group, native=times["pcc0"], reference=times["cpython"],
                ratio=times["pcc0"] / times["cpython"],
                excess=times["pcc0"] - times["cpython"],
                scales_slower=sum(row["pcc0"] > row["cpython"] for row in values),
                spread=(max(samples) - min(samples)) / median(samples),
                answers=[v["checksum"] for v in sorted(data["results"], key=lambda v: v["count"])
                         if v["feature"] == name],
            )
    return result


def identity(report):
    return dict(platform=report["platform"], host=report["host"], python=report["python"],
                settings=report["settings"], **{key: report["inputs"][key]
                for key in ("machine", "suite", "cpython", "drivers")})


def changes(previous, current):
    """Changes in this diagnostic panel request a paired retest, never acceptance."""
    if previous["identity"] != current["identity"]:
        raise ValueError("different platform, workloads, compiler driver or survey settings")
    old, new = previous["measurements"], current["measurements"]
    if old.keys() != new.keys() or not old:
        raise ValueError("panel membership changed")
    rows = []
    for name, now in new.items():
        before = old[name]
        if before["answers"] != now["answers"] or before["group"] != now["group"]:
            raise ValueError(f"changed answer or group for {name}")
        elapsed = now["native"] / before["native"] - 1
        relative = now["ratio"] / before["ratio"] - 1
        floor = max(.05, before["spread"] + now["spread"])
        rows.append(dict(feature=name, elapsed_pct=100 * elapsed, relative_pct=100 * relative,
                         floor_pct=100 * floor, investigate=min(elapsed, relative) > floor))
    rows.sort(key=lambda r: (-r["investigate"], -r["relative_pct"], r["feature"]))
    return dict(start=previous["revision"], end=current["revision"], rows=rows,
                equal_iteration_pct=100 * (sum(x["native"] for x in new.values()) /
                                           sum(x["native"] for x in old.values()) - 1))


def rank(measurements, ledger, regressions=()):
    """Order the operations by what is left to gain on them.

    A record belongs to an idea, never to the operation. However an earlier
    idea ended, an operation that is still slow comes up again. Each idea that
    was measured on it halves its weight, so the queue moves on to the others
    first. An open idea has a next step to finish. A rejected one stays closed
    until its own condition holds and needs a different idea in its place.
    """
    pending = []
    for name, row in measurements.items():
        history = ledger.get(name, [])
        regression = name in regressions
        if not regression and (row["excess"] <= 0 or row["scales_slower"] < 2):
            continue
        tried = sum(idea["tried"] for idea in history)
        unfinished = any(idea["status"] == "open" for idea in history)
        pending.append(dict(**row, prior=history, regression=regression, weight=row["excess"] / 2 ** tried,
                            action="recheck" if regression else "resume" if unfinished else "profile"))
    return sorted(pending, key=lambda r: (not r["regression"], -r["weight"], -r["ratio"], r["feature"]))


def queued(ranking):
    """A regression gets its own sample. Every other slow operation waits in this line."""
    return [row for row in ranking if row["action"] != "recheck"]


def family(symbol):
    """Use the leaf for exclusive weights. Keep the original callers for diagnosis."""
    name = symbol.lstrip("_").lower()
    for kind, words in (
        ("allocation and ownership", ("pcc_gc", "alloc", "decref", "incref", "free", "py_gc")),
        ("attribute lookup", ("getattr", "setattr", "attribute", "lookup", "py_class", "descriptor")),
        ("calling and binding", ("call", "dispatch", "vector", "bind", "py_func_")),
        ("mapping", ("py_dict", "hashtable", "hash", "py_set")),
        ("iteration", ("iter_", "_next", "py_iter")),
        ("text", ("py_str", "unicode", "utf8", "strlen", "strcmp")),
        ("numeric", ("py_int", "py_float", "bigint", "py_long")),
    ):
        if any(word in name for word in words):
            return kind
    return "other"


def shared_costs(measurements, profiles):
    """One sample contributes to one bucket per view. Never add the two views."""
    result = {}
    for mode in ("families", "symbols"):
        owners = defaultdict(dict)
        for feature, folded in profiles.items():
            total = sum(folded.values())
            if not total or any(type(w) is not int or w <= 0 for w in folded.values()):
                raise ValueError("invalid profile weight")
            counts, callers = Counter(), defaultdict(Counter)
            for stack, weight in folded.items():
                frames = stack.split(";")
                leaf = frames[-1]
                key = family(leaf) if mode == "families" else leaf
                counts[key] += weight
                callers[key][";".join(frames[-4:])] += weight
            for key, count in counts.items():
                row = measurements[feature]
                owners[key][feature] = dict(weight=count, total=total, share=count / total,
                    ceiling_ns=row["native"] * count / total,
                    remaining_ratio=row["ratio"] * (1 - count / total),
                    paths=callers[key].most_common(3))
        rows = [dict(owner=k, operations=len(v), ceiling_ns=sum(x["ceiling_ns"] for x in v.values()),
                     contributors=v) for k, v in owners.items()]
        result[mode] = sorted(rows, key=lambda r: (-r["ceiling_ns"], r["owner"]))
    return result


def _symbols(snapshot):
    """Names observed in this capture. Preserve raw frame spelling in the evidence."""
    names = set()
    for stack in snapshot:
        for frame in stack.split(";"):
            short = re.sub(r"^_*pccmod_[0-9a-f]+_", "", frame)
            names.add(re.sub(r"\.slow\.\d+$", "", short.lstrip("_")))
    return names


def touched_functions(diff, snapshot):
    """Only report edited function contexts also seen on a sampled stack."""
    names = _symbols(snapshot)
    hits = set()
    path = None
    for line in diff.splitlines():
        if line.startswith("+++ "):
            path = line.removeprefix("+++ b/") if line.startswith("+++ b/pcc/") else None
        if not path or not line.startswith(("@@", "+def ", "+    def ")):
            continue
        match = re.search(r"\bdef ([a-zA-Z_]\w*)\(", line)
        if not match:
            continue
        name = match[1]
        needle = f"user_{Path(path).stem}_{name}"
        if name.lstrip("_") in names or needle in names:
            hits.add((path, name))
    return [dict(path=path, function=name) for path, name in sorted(hits)]


def _read(folder):
    data = json.loads((folder / "survey.json").read_text())
    digest = data.pop("digest")
    if data["schema"] != SCHEMA or trials.digest(data) != digest:
        raise ValueError("invalid prior survey")
    report = json.loads((folder / "costs.json").read_text())
    if (trials.digest(report) != data["report"] or report["revision"] != data["revision"]
            or identity(report) != data["identity"]
            or observations(report, costs.groups()) != data["measurements"]):
        raise ValueError("observations differ from the measured series")
    for name, item in data.get("profiles", {}).items():
        if name not in data["measurements"]:
            raise ValueError("unmeasured profile")
        group = data["measurements"][name]["group"]
        files = report["groups"][group]["inputs"]
        directory = folder / ("profile-" + name)
        if (item["feature"] != name or item["image"] not in files.values()
                or trials.sha(directory / "stacks.folded") != item["stacks"]
                or trials.sha(directory / "startup.sample") != item["sample"]):
            raise ValueError("profile evidence changed")
    return data


def _compare(old, now):
    delta = changes(old, now)
    start, end = delta["start"], delta["end"]
    if not all(re.fullmatch("[0-9a-f]{40}", rev) for rev in (start, end)):
        raise ValueError("invalid revision")
    tune_survey.git("merge-base", "--is-ancestor", start, end)
    delta["commits"] = tune_survey.git("log", "--format=%H %s", f"{start}..{end}", "--", "pcc").splitlines()
    delta["paths"] = tune_survey.git("diff", "--name-only", start, end, "--", "pcc").splitlines()
    return delta


def _localize(delta, profiles):
    alerts = {x["feature"] for x in delta["rows"] if x["investigate"]}
    shared = alerts.intersection(profiles)
    if shared:
        diff = tune_survey.git("diff", "--unified=0", delta["start"], delta["end"], "--", "pcc")
        for row in delta["rows"]:
            if row["feature"] in shared:
                hits = touched_functions(diff, profiles[row["feature"]])
                for hit in hits:
                    hit["commits"] = tune_survey.git(
                        "log", "--format=%H", f'{delta["start"]}..{delta["end"]}', "--", hit["path"]
                    ).splitlines()
                row["sampled_edits"] = hits


def scan(args):
    pause = performance_lock_path(trials.ROOT).parent / ".pcc-feature-timing-paused.json"
    if pause.exists():
        raise ValueError(f"finish the paused trial before collecting new targets: {pause}")
    if args.profiles < 0:
        raise ValueError("negative profile count")
    previous = _read(args.previous) if args.previous else None
    initial = _read(args.initial) if args.initial else previous
    if initial and not previous:
        raise ValueError("an initial survey also requires the preceding survey")
    if previous and initial["revision"] != previous["initial"]:
        raise ValueError("campaign origin changed")
    if args.profiles:
        tune_survey.check_sampler()
    args.out.mkdir()
    report = tune_survey.survey(args.root.resolve(), args.archive.resolve(), args.out.resolve(),
                               args.group or DEFAULT_GROUPS, args.batches, args.repeats)
    now = dict(schema=SCHEMA, revision=report["revision"], identity=identity(report),
               report=trials.digest(report), measurements=observations(report, costs.groups()),
               initial=initial["revision"] if initial else report["revision"])
    suspect = set()
    if previous:
        now["previous"] = _compare(previous, now)
        now["cumulative"] = _compare(initial, now)
        suspect = {x["feature"] for key in ("previous", "cumulative")
                   for x in now[key]["rows"] if x["investigate"]}
    records = candidates.load()
    ledger = memory(records)
    now["ranking"] = rank(now["measurements"], ledger, suspect)
    # The queue has one head. The remaining observations are leads, not
    # assignments. A previous decision stays visible even on a faster run.
    line = queued(now["ranking"])
    now["next"] = line[0]["feature"] if line else None
    now["history"] = {k: v for k, v in ledger.items() if k in now["measurements"]}
    selected = line[:args.profiles]
    if args.profiles and suspect:
        selected += [x for x in now["ranking"] if x["regression"]][:1]
    profiles, now["profiles"] = {}, {}
    for row in selected:
        name = row["feature"]
        receipt, folded = tune_survey.profile(report, args.out.resolve(), row,
                                              args.out.resolve() / ("profile-" + name))
        profiles[name] = folded
        now["profiles"][name] = receipt
    now["shared"] = shared_costs(now["measurements"], profiles)
    for key in ("previous", "cumulative"):
        if key in now:
            _localize(now[key], profiles)
            now[key]["related_ideas"] = sorted(
                slug for slug, record in records.items() if set(record["paths"]) & set(now[key]["paths"]))
    now["digest"] = trials.digest(now)
    trials._save(args.out / "survey.json", now)
    show(now)
    return now


def show(now):
    print(now["revision"], len(now["measurements"]), "operations. Diagnostic data only.")
    for key in ("previous", "cumulative"):
        if key in now:
            delta = now[key]
            alerts = [x["feature"] for x in delta["rows"] if x["investigate"]]
            print(key, f'{delta["equal_iteration_pct"]:+.1f}% equal-iteration cost, recheck', *alerts)
    print("Next operation:", now["next"] or "none")
    for row in now["ranking"][:12]:
        print(row["action"], row["feature"], f'{row["ratio"]:.2f}x, {row["excess"]:.1f} ns excess',
              *(f'[{idea["status"]} {idea["idea"]}]' for idea in row["prior"]))
    for item in now["shared"]["families"]:
        print(item["owner"], item["operations"], f'{item["ceiling_ns"]:.1f} ns ceiling')


def ceiling(args):
    """Turn a sampled share into the ceiling that a candidate record needs."""
    data = _read(args.directory)
    found = [owner for view in data["shared"].values() for owner in view
             if owner["owner"] == args.owner and args.feature in owner["contributors"]]
    if not found:
        raise ValueError(f"no sample of {args.owner} under {args.feature}")
    share = round(100 * found[0]["contributors"][args.feature]["share"], 2)
    limit = worthwhile.ceiling(share, args.removable)
    size = data["identity"]["settings"]["size"] * 16
    print(json.dumps(dict(workload=f"{args.feature}, n={size}, pcc0 self, {data['identity']['platform']}",
                          share_pct=share, removable_pct=args.removable, evidence=args.evidence), indent=1))
    print(f"{args.owner} can save at most {limit:.2f}% of {args.feature}. "
          f"A trial asks for {worthwhile.OPERATION_PCT}%.", file=sys.stderr)
    if limit < worthwhile.OPERATION_PCT:
        raise SystemExit(2)


def advance(args):
    """Advance only after the new survey has passed all checks."""
    directory = args.campaign.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "history.json"
    history = json.loads(path.read_text()) if path.exists() else []
    args.initial = args.previous = None
    if history:
        for row in (history[0], history[-1]):
            name = row["directory"]
            if (not re.fullmatch("[0-9a-f]{40}", row["revision"])
                    or not re.fullmatch(row["revision"] + "(-[0-9]+)?", name)):
                raise ValueError("invalid history revision")
            if trials.sha(directory / name / "survey.json") != row["sha256"]:
                raise ValueError("campaign survey changed")
        args.initial = directory / history[0]["directory"]
        args.previous = directory / history[-1]["directory"]
    head = tune_survey.git("rev-parse", "HEAD")
    if history and history[-1]["revision"] == head:
        show(_read(args.previous))
        return
    args.out = directory / head
    retry = 0
    while args.out.exists():
        retry += 1
        args.out = directory / f"{head}-{retry}"
    now = scan(args)
    if now["revision"] != head:
        raise ValueError("HEAD changed before the survey started")
    history.append(dict(revision=head, next=now["next"], directory=args.out.name,
                        sha256=trials.sha(args.out / "survey.json")))
    trials._save(path, history)


def verify(args):
    data = json.loads(args.report.read_text())
    recheck = json.loads(args.recheck.read_text()) if args.recheck else None
    result = tune_trials.verdict(data, args.target, recheck=recheck)
    result["attempt"] = tune_trials.attempt(data, args.target, result, trials.sha(args.report))
    print(json.dumps(result, indent=2))
    if not result["passed"]:
        raise SystemExit(2)


def summarize(args):
    result = tune_trials.cumulative(*([json.loads(path.read_text()) for path in paths]
                                      for paths in (args.reports, args.recheck)))
    print(json.dumps(result, indent=2))
    if result["regressions"]:
        raise SystemExit(2)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    from scripts.tune_evolution.campaign import register
    register(commands)
    from scripts.tune_scan import study
    study.register(commands)
    from scripts.tune_stages import survey as stages
    stages.register(commands)
    run = argparse.ArgumentParser(add_help=False)
    run.add_argument("--root", type=Path, default=trials.ROOT)
    run.add_argument("--archive", type=Path, required=True)
    run.add_argument("--group", action="append", choices=costs.groups())
    run.add_argument("--batches", type=int, default=4)
    run.add_argument("--repeats", type=int, default=3)
    run.add_argument("--profiles", type=int, default=3)
    standalone = commands.add_parser("scan", parents=[run])
    standalone.add_argument("--out", type=Path, required=True)
    standalone.add_argument("--initial", type=Path)
    standalone.add_argument("--previous", type=Path)
    standalone.set_defaults(action=scan)
    campaign = commands.add_parser("advance", parents=[run], help="measure HEAD against the last and first surveys")
    campaign.add_argument("--campaign", type=Path, required=True)
    campaign.set_defaults(action=advance)
    review = commands.add_parser("review")
    review.add_argument("directory", type=Path)
    review.set_defaults(action=lambda args: show(_read(args.directory)))
    limit = commands.add_parser("ceiling", help="what an idea can save, for its candidate record")
    limit.add_argument("directory", type=Path, help="a survey with a sample of the feature")
    limit.add_argument("--feature", required=True)
    limit.add_argument("--owner", required=True, help="family or symbol as the survey lists it")
    limit.add_argument("--removable", type=float, default=100, help="percent of the owner that the idea removes")
    limit.add_argument("--evidence", required=True, help="link or repository path of the sample")
    limit.set_defaults(action=ceiling)
    arm = commands.add_parser("freeze", help="seal HEAD for a feature trial under PCC_PERF_HOME")
    arm.add_argument("name")
    source = arm.add_mutually_exclusive_group()
    source.add_argument("--archive", type=Path, help="use a verified runtime")
    source.add_argument("--reuse-steps", metavar="ARM", help="revalidate prior object and IR steps in a new build")
    arm.set_defaults(action=lambda args: print(tune_survey.freeze(
        args.name, args.archive, reuse_steps=args.reuse_steps)))
    check = commands.add_parser(
        "verify", help=f"replay an execution report against the {tune_trials.DEFAULT_IMPROVEMENT_PCT}%% target")
    check.add_argument("report", type=Path)
    check.add_argument("--target", required=True)
    check.add_argument("--recheck", type=Path, help="fresh pairs of the suspected losses in this report")
    check.set_defaults(action=verify)
    total = commands.add_parser("cumulative", help="compare one baseline and one integrated revision")
    total.add_argument("reports", type=Path, nargs="+")
    total.add_argument("--recheck", type=Path, action="append", default=[],
                       help="fresh pairs of the suspected losses in one of the reports, repeatable")
    total.set_defaults(action=summarize)
    args = parser.parse_args(argv)
    args.action(args)


if __name__ == "__main__":
    main()
