"""Freeze a learned optimizer before creating or loading its test programs."""

from __future__ import annotations

import json
from pathlib import Path
import secrets

from pcc.ir.eqsat.certificate import certificate, check
from pcc.ir.structured.cpu import lower_cpu
from scripts import paired_verdict
from scripts import pcc_optimization_feedback as feedback
from scripts import pcc_optimization_plan as plan
from scripts import pcc_optimization_rules as rules
from scripts import pcc_optimization_trials as trials
from scripts.pcc_optimization_opportunities import require

from . import corpus, engine, lab, learn


SCHEMA = "pcc.optimizer.evolution.v2"


def implementation():
    return dict(compiler=plan._compiler_digest(), driver=feedback.sources(
        trials.__file__, paired_verdict.__file__, rules.__file__, plan.ROOT / "scripts/pcc_tune.py",
        *sorted(Path(__file__).parent.glob("*.py"))))


def save(path, record):
    with path.open("x", encoding="utf-8") as stream:
        stream.write(feedback.canonical(record) + "\n")


def _read(path):
    return json.loads(path.read_bytes())


def _prepare(folder, count, source, exclude=None, *, recorded_seed=None):
    if source is None:
        # A new, independent seed for each cohort. No development process has
        # access to the later test seed or to its files.
        seed = secrets.token_hex(16) if recorded_seed is None else recorded_seed
        corpus.generate(folder, seed, count, holdout=exclude is not None, exclude=exclude or ())
        return seed
    folder.mkdir()
    for path in sorted(source.glob("*.py")):
        (folder / path.name).write_bytes(path.read_bytes())
    return None


def _brief(evaluation):
    return dict(summaries=evaluation["summaries"], versus_fixed=evaluation["versus_fixed"])


def _lineage(search):
    return [search["trials"][h["selected"]]["cost"] for h in search["history"]]


def train(folder, *, count, rounds, source=None, target=plan.TARGET, parent=None,
          parent_seal=None, recorded_seed=None, initial_rank=None):
    require((parent is None) == (parent_seal is None), "parent and parent seal must be paired")
    require(parent is None or initial_rank is None, "use either a parent or an initial rank")
    initial = engine.SECOND
    if initial_rank is not None:
        initial = lab.read_policy(initial_rank)
    if parent is not None:
        # Keep only code. In particular no score or holdout data from the
        # previous experiment enters the new optimization.
        previous, _ = frozen(parent, parent_seal, portable=True)
        initial = previous["policy"]
    folder.mkdir(parents=True)
    seed = _prepare(folder / "training", count, source, recorded_seed=recorded_seed)
    tasks = corpus.load(folder / "training", target)
    fitting, scorer = learn.learn(tasks, target, rounds, initial=initial)
    search = fitting["search"]
    selected = search["trials"][search["selected"]]
    result, _ = learn.compare(tasks, scorer)
    save(folder / "training.json", dict(fitting=fitting, results=result))
    code = learn.policy_text(scorer)
    (folder / "rank.py").write_text(code)
    freeze = dict(schema=SCHEMA, implementation=implementation(), target=target,
                  seed=seed, rounds=rounds, training=[t.identity() for t in tasks],
                  initial=initial, parent=parent_seal,
                  search_sha256=trials.sha(folder / "training.json"), policy=selected["policy"],
                  code_sha256=trials.sha(folder / "rank.py"), selection=search["selected"],
                  trajectory=_lineage(search),
                  summary=_brief(result))
    save(folder / "frozen.json", freeze)
    seal = trials.sha(folder / "frozen.json")
    return dict(seal=seal, policy=freeze["policy"], trajectory=freeze["trajectory"],
                proposals=len(search["trials"]) - 1, **freeze["summary"])


def frozen(folder, seal, *, portable=False):
    require(trials.sha(folder / "frozen.json") == seal, "frozen optimizer digest differs")
    record = _read(folder / "frozen.json")
    require(record["schema"] == SCHEMA, "unexpected optimizer schema")
    if not portable:
        require(record["implementation"] == implementation(), "compiler or optimizer changed")
    code = folder / "rank.py"
    require(record["code_sha256"] == trials.sha(code), "generated scorer changed")
    raw = engine.compile_score(record["policy"])
    compiled = rules.project(code.read_text(), "rank")
    require(check(raw, compiled, certificate(raw)), "invalid generated scoring program")
    return record, compiled


def _training(folder, record):
    require(trials.sha(folder / "training.json") == record["search_sha256"],
            "training record changed")
    train_cases = corpus.load(folder / "training", record["target"])
    feedback.check_replay([p.identity() for p in train_cases], record["training"], "training")
    return train_cases


def judge(folder, seal, *, count, source=None, recorded_seed=None):
    record, scorer = frozen(folder, seal)
    training = _training(folder, record)
    # Spend the one evaluation slot before reading any external test file.
    # An interrupted or invalid evaluation is retained and cannot be retried
    # with a different test set under the same experiment.
    save(folder / "opened.json", dict(seal=seal, external=source is not None))
    seed = _prepare(folder / "holdout", count, source, training, recorded_seed=recorded_seed)
    held = corpus.load(folder / "holdout", record["target"], exclude=training)
    evaluation, _ = learn.compare(held, scorer)
    report = dict(seal=seal, seed=seed, results=evaluation)
    save(folder / "holdout.json", report)
    if record["seed"] and seed and record["parent"] is None:
        origin = {} if record["initial"] == engine.SECOND else {"initial": record["initial"]}
        save(folder / "recipe.json", dict(**origin, schema=SCHEMA, seal=seal, target=record["target"],
            training_seed=record["seed"], holdout_seed=seed, rounds=record["rounds"],
            training_size=len(training), holdout_size=len(held),
            holdout_sha256=trials.sha(folder / "holdout.json")))
    return dict(holdout_sha256=trials.sha(folder / "holdout.json"), **_brief(evaluation))


def reproduce(folder, seal, recipe):
    """Recompute a published generated run. It is no longer a blind trial."""
    require(recipe["schema"] == SCHEMA and recipe["seal"] == seal, "wrong experiment")
    seeds = [recipe[key] for key in ("training_seed", "holdout_seed")]
    require(all(isinstance(seed, str) and len(seed) == 32 for seed in seeds)
            and seeds[0] != seeds[1], "invalid seeds")
    start = learn.policy_text(engine.compile_score(recipe["initial"])) if "initial" in recipe else None
    result = train(folder, count=recipe["training_size"], rounds=recipe["rounds"], initial_rank=start,
                   target=recipe["target"], recorded_seed=seeds[0])
    require(result["seal"] == seal, "reconstructed selection differs")
    observed = judge(folder, seal, count=recipe["holdout_size"], recorded_seed=seeds[1])
    feedback.check_replay(_read(folder / "recipe.json"), recipe, "generated experiment")
    return observed


def replay(folder, seal):
    """Repeat search and compare every winner, loser and both input batches."""
    record, scorer = frozen(folder, seal)
    training = _training(folder, record)
    target = record["target"]
    history = _read(folder / "training.json")
    fit, rebuilt = learn.learn(training, target, record["rounds"], initial=record["initial"],
                               replay=history["fitting"])
    search = fit["search"]
    require(search["selected"] == record["selection"]
            and search["trials"][record["selection"]]["policy"] == record["policy"]
            and _lineage(search) == record["trajectory"]
            and learn.policy_text(rebuilt) == (folder / "rank.py").read_text(), "winner differs")
    held = corpus.load(folder / "holdout", target, exclude=training)
    test = _read(folder / "holdout.json")
    feedback.check_replay(dict(seal=seal, external=test["seed"] is None),
                          _read(folder / "opened.json"), "opening")
    require(test["seal"] == seal, "holdout belongs to another selection")
    feedback.check_replay(_brief(history["results"]), record["summary"], "training summary")
    outputs = {}
    for label, cases, evidence in (("training", training, history), ("holdout", held, test)):
        result, arms = learn.compare(cases, scorer)
        feedback.check_replay(result, evidence["results"], label)
        outputs[label] = (cases, arms)
    return outputs


def _run(args):
    folder, action = args.folder, args.action_name
    if action == "train":
        result = train(folder, source=args.source, rounds=args.rounds, count=args.count,
                       parent=args.parent, parent_seal=args.parent_seal,
                       initial_rank=args.initial_rank.read_text() if args.initial_rank else None)
    elif action == "judge":
        result = judge(folder, args.seal, count=args.count, source=args.source)
    elif action == "reproduce":
        result = reproduce(folder, args.seal, _read(args.recipe))
    elif action == "refine":
        record, scorer = frozen(folder, args.seal, portable=True)
        code, result = lab.refine(args.program.read_text(), scorer, record["target"])
        with args.output.open("x") as f:
            f.write(code)
    elif action == "apply":
        record, scorer = frozen(folder, args.seal, portable=True)
        case = corpus.parse(args.program.name, args.program.read_text(), record["target"])
        optimized, trace = engine.choose(case.state, scorer)
        if args.emit_ir:
            with args.emit_ir.open("x") as f:
                f.write(str(lower_cpu(optimized, record["target"])))
        result = dict(stock=engine.work(case.state.incumbent, record["target"]), **trace)
        if args.inspect:
            result["inspection"] = lab.inspect(case.state, scorer)
    elif action == "replay":
        outputs = replay(folder, args.seal)
        result = {label: len(row[0]) for label, row in outputs.items()}
    else:
        from . import native
        result = native.run(args, replay(folder, args.seal))
    print(json.dumps(result, indent=2))


def register(commands):
    from . import generations

    cmd = commands.add_parser("evolve", help="learn a checked optimizer on a sealed corpus")
    actions = cmd.add_subparsers(dest="action_name", required=True)
    generations.register(actions)
    for name in ("train", "judge", "replay", "apply", "refine", "measure", "audit", "reproduce"):
        sub = actions.add_parser(name)
        sub.add_argument("folder", type=Path)
        if name == "train":
            sub.add_argument("--rounds", type=int, default=6)
            sub.add_argument("--parent", type=Path)
            sub.add_argument("--parent-seal")
            sub.add_argument("--initial-rank", type=Path, help="bounded Python scoring program")
        else:
            sub.add_argument("--seal", required=True, help="SHA-256 printed at the end of training")
        if name in ("train", "judge"):
            sub.add_argument("--source", type=Path, help="directory of independent typed Python files")
            sub.add_argument("--count", type=int, default=64)
        if name == "reproduce":
            sub.add_argument("--recipe", type=Path, required=True)
        if name in ("apply", "refine"):
            sub.add_argument("program", type=Path)
        if name == "refine":
            sub.add_argument("--output", type=Path, required=True)
        if name == "apply":
            sub.add_argument("--emit-ir", type=Path)
            sub.add_argument("--inspect", action="store_true", help="show proof, IR and first forks")
        if name in ("measure", "audit"):
            sub.add_argument("--iterations", type=int, default=1 << 15)
            sub.add_argument("--pairs", type=int, default=5)
        sub.set_defaults(action=_run)
