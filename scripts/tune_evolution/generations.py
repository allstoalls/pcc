"""Ten generations with an independent challenge and one untouched endpoint test."""

from __future__ import annotations

import json
from pathlib import Path
import platform
import secrets
import sys
from types import SimpleNamespace

from benchmarks import bench_pcc_tune_policy as compiler
from benchmarks import bench_pcc_user as user
from scripts import pcc_expression_trials as timing
from scripts import pcc_optimization_feedback as feedback
from scripts import pcc_optimization_plan as plan
from scripts import pcc_optimization_trials as trials, worthwhile
from scripts.pcc_optimization_opportunities import require
from . import campaign, corpus, duel, engine, learn


ROUNDS = 10
BATCH = 96
FINAL = 128
SCHEMA = "pcc.tune.generations.v1"


def _read(path):
    return json.loads(path.read_bytes())


def history():
    """Reserve old programs using the two historical recipes, never their scores."""
    excluded = []
    for version in ("estimated", "emitted"):
        recipe = _read(plan.ROOT / f"benchmarks/results/tune-408-{version}/recipe.json")
        a = corpus.generate(None, recipe["training_seed"], recipe["training_size"])
        b = corpus.generate(None, recipe["holdout_seed"], recipe["holdout_size"],
                            holdout=True, exclude=a)
        excluded.extend(a + b)
    return excluded


def manifest(excluded):
    return dict(schema=SCHEMA, implementation=campaign.implementation(),
                drivers=feedback.sources(compiler.__file__, user.__file__, timing.__file__,
                                         trials.host.__file__),
                target=plan.TARGET, python=list(sys.version_info[:3]), platform=platform.platform(),
                initial=engine.SECOND, generations=ROUNDS, training=BATCH, blind=BATCH,
                endpoint=FINAL, prior_programs=len(excluded),
                prior_digest=trials.digest([(x.shape, x.polynomial) for x in excluded]),
                pairs=duel.PAIRS, iterations=duel.ITERATIONS, scales=duel.SCALES,
                cpu_limit_pct=duel.CPU_PERCENT, rss_limit_pct=duel.RSS_PERCENT,
                minimum_gain_pct=worthwhile.COUNT_PCT)


def _draw(folder, count, excluded, *, blind, seed):
    ids = corpus.generate(folder, seed, count, holdout=blind, exclude=excluded)
    cases = corpus.load(folder, plan.TARGET, exclude=excluded)
    require([corpus.Fingerprint(c.shape, c.polynomial) for c in cases] == ids,
            "generated identities changed")
    excluded.extend(ids)
    return cases


def _headroom(records, observations):
    """Percent of the parent's cost that the best known plan of every program would save.

    A ranking chooses for all programs at once. None of those tried can save
    more than taking the cheapest result found for each program separately.
    """
    parent, *others = ({row["name"]: row["cost"] for row in record["evidence"]["rows"]} for record in records)
    best = dict(parent)
    for costs in others:
        best = {name: min(cost, costs[name]) for name, cost in best.items()}
    for program in observations:
        best[program["name"]] = min(best[program["name"]], *(price for _, _, price in program["options"]))
    return 100 * (1 - sum(best.values()) / sum(parent.values()))


def _fit(folder, training, parent):
    """One generation is one tournament of mutations of its actual parent."""
    history, _ = learn.learn(training, plan.TARGET, 1, initial=parent["policy"])
    campaign.save(folder / "search.json", history)
    records = history["search"]["trials"]
    # Even on a training plateau test the best challenger in shadow mode.
    # Rejection on training remains binding regardless of the blind outcome.
    index = min(range(1, len(records)), key=lambda i: records[i]["cost"], default=0)
    trial = records[index]
    scorer, _ = engine.improve_scorer(trial["policy"], engine.compile_score(parent["policy"]),
                                      plan.TARGET)
    challenger = dict(policy=trial["policy"], code=learn.policy_text(scorer))
    data = dict(trials=len(records) - 1, proposal=index, base=records[0]["cost"],
                trial=trial["cost"], replay_sha256=trials.sha(folder / "search.json"),
                forks=len(history["learning"][0]["observations"]),
                headroom_pct=_headroom(records, history["learning"][0]["observations"]),
                reused=sum(t["evidence"]["reused"] for t in records),
                opportunities=len(training) * (len(records) - 1))
    return challenger, data


def _freeze(folder, policy, binding):
    folder.mkdir()
    code = folder / "rank.py"
    code.write_text(policy["code"])
    record = dict(schema=campaign.SCHEMA, target=plan.TARGET, policy=policy["policy"],
                  code_sha256=trials.sha(code), generation=binding)
    campaign.save(folder / "frozen.json", record)
    seal = trials.sha(folder / "frozen.json")
    _, scorer = campaign.frozen(folder, seal, portable=True)
    return seal, scorer


def _seed(previous, field):
    seed = secrets.token_hex(16) if previous is None else previous[field]
    require(isinstance(seed, str) and len(seed) == 32
            and all(v in "0123456789abcdef" for v in seed), "invalid seed")
    return seed


def _match(folder, number, base, excluded, chain, previous, *, last=None):
    folder.mkdir()
    final = last is not None
    training_seed, evidence = None, None
    if final:
        challenger = last
    else:
        training_seed = _seed(previous, "training_seed")
        campaign.save(folder / "training-seed.json", dict(seed=training_seed, parent=chain))
        tasks = _draw(folder / "training", BATCH, excluded, blind=False, seed=training_seed)
        challenger, evidence = _fit(folder, tasks, base)
        if evidence["headroom_pct"] < worthwhile.COUNT_PCT:
            return dict(number=number, decision="stopped", search=evidence), None

    # Both policies, input identities and the entire search are immutable
    # before either drawing a blind seed or opening a saved one for replay.
    binding = dict(number=number, chain=chain, training_seed=training_seed, search=evidence)
    seals, scorers = {}, {}
    for arm, policy in (("base", base), ("trial", challenger)):
        seals[arm], scorers[arm] = _freeze(folder / arm, policy, binding)
    campaign.save(folder / "sealed.json", dict(**binding, seals=seals))
    seal = trials.sha(folder / "sealed.json")
    if previous is not None:
        require(previous["seal"] == seal, "different policies before blind evaluation")
    seed = _seed(previous, "blind_seed")
    campaign.save(folder / "opened.json", dict(seal=seal, seed=seed))
    held = _draw(folder / "blind", FINAL if final else BATCH, excluded, blind=True, seed=seed)
    comparison, outputs = learn.compare(held, scorers["trial"], opponent=scorers["base"])
    campaign.save(folder / "blind.json", comparison)
    changes = comparison["versus_fixed"]
    codes = dict(base=base["code"], trial=challenger["code"])
    old = None if previous is None else previous["duel"]
    result = duel.assess(folder, number, held, outputs, codes, scorers, changes["delta"], old)
    veto = list(result["veto"])
    if evidence and evidence["trial"] >= evidence["base"]:
        veto.append("no_training_gain")
    kept = base if veto else challenger
    decision = ("endpoint" if final else ("retain" if veto else "promote"))
    row = dict(**binding, base=base, trial=challenger, seals=seals, seal=seal, blind_seed=seed,
               blind_sha256=trials.sha(folder / "blind.json"), changes=changes,
               duel=result, veto=veto, decision=decision,
               retained=None if final else trials.digest(kept))
    if previous is not None:
        feedback.check_replay(row, previous, f"generation {number}")
    campaign.save(folder / "result.json", row)
    return row, kept


def _verified_report(path, seal):
    require(seal and trials.sha(path) == seal, "generations receipt changed")
    report = _read(path)
    require(len(report["rounds"]) == ROUNDS, "incomplete generations")
    return report


def _show(row):
    info = row["duel"]["summary"][duel.LARGEST]["instructions"]
    print(json.dumps(dict(number=row["number"], decision=row["decision"], veto=row["veto"],
                          changes=row["changes"], count=info["change_pct"],
                          noise=info["control_noise_pct"], seal=row["seal"])), flush=True)


def run(folder, *, replay=None, seal=None):
    require((replay is None) == (seal is None), "pair replay with a seal")
    prior = _verified_report(replay, seal) if replay else None
    trials.check_outer_lock()
    folder.mkdir()
    with trials.performance_lock():
        excluded = history()
        config = manifest(excluded)
    if prior is not None:
        feedback.check_replay(config, prior["config"], "implementation or protocol")
    campaign.save(folder / "protocol.json", config)
    chain = trials.digest(config)
    parent = dict(policy=engine.SECOND, code=learn.policy_text(engine.compile_score(engine.SECOND)))
    records = []
    for i in range(1, ROUNDS + 1):
        previous = prior["rounds"][i - 1] if prior is not None else None
        with trials.performance_lock():
            row, parent = _match(folder / f"generation-{i:02d}", i, parent, excluded, chain,
                                 previous)
        if parent is None:
            campaign.save(folder / "stopped.json", dict(config=config, rounds=records, stopped=row,
                                                        reason="ceiling_below_minimum"))
            print(f"The best known plan of every program saves {row['search']['headroom_pct']:.2f}%, less than "
                  f"{worthwhile.COUNT_PCT}%. Generation {i} opened no blind input.", flush=True)
            return None
        if i == 1:
            first = parent
        chain = trials.digest(row)
        records.append(row)
        _show(row)

    # A separate cohort never votes on promotion. Both winners stay frozen.
    with trials.performance_lock():
        final, _ = _match(folder / "endpoint", ROUNDS + 1, first, excluded, chain,
                          prior["endpoint"] if prior else None, last=parent)
    _show(final)
    seeds = [r[field] for r in records for field in ("training_seed", "blind_seed")]
    seeds.append(final["blind_seed"])
    require(len(set(seeds)) == len(seeds), "seed reused")
    total = len(excluded)
    require(total == len({c.shape for c in excluded}) == len({c.polynomial for c in excluded}),
            "repeated workload")
    require(config == manifest(excluded[:config["prior_programs"]]), "inputs changed")
    report = dict(config=config, rounds=records, endpoint=final, total_unique=total)
    if prior is not None:
        feedback.check_replay(report, prior, "league")
    campaign.save(folder / "report.json", report)
    digest = trials.sha(folder / "report.json")
    print(json.dumps(dict(seal=digest, fresh=total - config["prior_programs"],
                          promotions=[r["number"] for r in records if not r["veto"]],
                          endpoint_veto=final["veto"])), flush=True)
    return report


def _clock(args):
    """An independently admitted time trial. Regenerate only from the frozen endpoint."""
    trials.check_outer_lock()
    record = _verified_report(args.folder / "report.json", args.seal)
    row = record["endpoint"]
    root = args.folder / "endpoint"
    with trials.performance_lock():
        require(record["config"] == manifest(history()), "timing implementation changed")
        scorers = {arm: campaign.frozen(root / arm, row["seals"][arm], portable=True)[1]
                   for arm in ("base", "trial")}
        cases = corpus.load(root / "blind", plan.TARGET)
        result, outputs = learn.compare(cases, scorers["trial"], opponent=scorers["base"])
        require(plan._sha((feedback.canonical(result) + "\n").encode()) == row["blind_sha256"],
                "endpoint programs changed")
        images, binaries = duel.build(cases, outputs)
        feedback.check_replay(images, row["duel"]["images"], "timing images")
    if images["base"] == images["trial"]:
        print("Identical images. There is no execution-time difference to qualify.")
        return
    inputs = dict(seal=args.seal, target=plan.TARGET,
                  arms={a: {k: obj["sha256"] for k, obj in data.items()}
                        for a, data in images.items()},
                  answers={k: trials.digest([row["blind_sha256"], duel.ITERATIONS * scale])
                           for k, scale in duel.SCALES.items()})
    options = SimpleNamespace(case="expression", workers=1, factor="generation-10-vs-1",
                              pairs=duel.PAIRS, rounds=duel.ITERATIONS, replay=None,
                              output=args.output, timeout=args.timeout)
    result = timing.measure_images(options, inputs, binaries)
    if (args.output / "report.json").exists():
        feedback.check_replay(result, trials.audit(_read(args.output / "report.json")), "clock")
    print(json.dumps(result))


def _main(args):
    require(sys.platform == "darwin" and platform.machine() == "arm64",
            "native generation comparisons require Darwin arm64")
    require(sys.implementation.name == "cpython" and sys.version_info[:3] == (3, 15, 3),
            "use CPython 3.15.3")
    if args.action_name == "time-final":
        return _clock(args)
    run(args.folder.resolve(), replay=args.replay, seal=args.seal)


def register(actions):
    command = actions.add_parser("generations", help="judge ten generations and the two endpoints")
    command.add_argument("folder", type=Path)
    command.add_argument("--replay", type=Path, help="reconstruct a sealed report in a new folder")
    command.add_argument("--seal")
    command.set_defaults(action=_main)
    time = actions.add_parser("time-final", help="time the sealed endpoint under host admission")
    time.add_argument("folder", type=Path)
    time.add_argument("--seal", required=True)
    time.add_argument("--output", type=Path, required=True)
    time.add_argument("--timeout", type=int, default=180)
    time.set_defaults(action=_main)
