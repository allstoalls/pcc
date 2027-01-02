"""Learn a factor ranking program from opportunities the current program misses."""

from __future__ import annotations

from dataclasses import asdict

from pcc.ir.eqsat.certificate import check
from pcc.ir.structured.interpreter import execute
from scripts import pcc_optimization_feedback as feedback
from scripts.pcc_optimization_opportunities import require
from scripts.pcc_optimization_trials import digest
from .corpus import VECTORS, EDGES
from .engine import (FEATURES, MAX_POLICY_OPS, PARTITIONS, SECOND, choose, compile_score,
                     improve_scorer, score, work)


def policy_cost(scorer):
    return len(scorer.operations) - len(FEATURES)


def _unchanged(trace, scorer):
    """Identical choices keep the entire checked DAG, including its proof."""
    updated = []
    for step in trace:
        options = [(i, values, score(scorer, values)) for i, values, _ in step["options"]]
        chosen = max(options, key=lambda item: item[2])[0]
        if chosen != step["choice"]:
            return None
        updated.append(dict(choice=chosen, options=options))
    return updated


def _batch(programs, scorer, previous=None):
    rows = []
    reused = 0
    for index, case in enumerate(programs):
        # The previous rows are local to this search over immutable snapshots.
        # Never take a shortcut from a receipt or match only the first action.
        if previous is not None:
            row = previous[index]
            trace = _unchanged(row["trace"], scorer)
            if trace is not None:
                rows.append(dict(row, trace=trace))
                reused += 1
                continue
        result, info = choose(case.state, scorer)
        rows.append(dict(name=case.name, output=digest(asdict(result)), **info))
    return rows, reused


def _lessons(programs, scorer, rows):
    """Fork the first choice, finish each plan under the parent and roll back."""
    examples = []
    for case, row in zip(programs, rows, strict=True):
        if not row["trace"]:
            continue
        step = row["trace"][0]
        alternatives = []
        for index, features, _ in step["options"]:
            price = row["cost"]
            if index != step["choice"]:
                _, trial = choose(case.state, scorer, force_first=index)
                price = trial["cost"]
            alternatives.append((index, features, price))
        if len({price for _, _, price in alternatives}) > 1:
            examples.append(dict(name=case.name, original=row["cost"], options=alternatives))
    return examples


def _mutations(parent):
    # No training examples, costs, names or architecture constants are encoded
    # here. Generate new executable scoring expressions, not parameter presets.
    full = policy_cost(compile_score(parent)) >= MAX_POLICY_OPS
    for feature in FEATURES:
        yield feature
        if full:
            continue
        for op in ("add", "sub", "mul"):
            yield [op, parent, feature]
        yield ["sub", feature, parent]


def _shortlist(parent, examples):
    """Use observed regret to prioritize mutations, then retest from scratch."""
    by_behavior = {}
    for mutation in _mutations(parent):
        if mutation == parent:
            continue
        fn = compile_score(mutation)
        choices = []
        for example in examples:
            options = example["options"]
            chosen = max(options, key=lambda option: score(fn, option[1]))
            choices.append((chosen[0], chosen[2]))
        key = tuple(index for index, _ in choices)
        rank = (sum(price for _, price in choices), policy_cost(fn), feedback.canonical(mutation))
        if key not in by_behavior or rank < by_behavior[key][0]:
            by_behavior[key] = (rank, mutation)
    return [entry[1] for entry in sorted(by_behavior.values())[:feedback.MAX_TRIALS_PER_ROUND]]


def learn(programs, target, rounds, *, initial=SECOND, replay=None):
    """Each winner optimizes the code for its descendants. No holdout argument."""
    require(1 <= rounds <= 8, "one to eight generations supported")
    require(programs and all(case.state.target == target for case in programs), "target mismatch")
    identity = dict(target=target, training=[p.identity() for p in programs],
                    features=FEATURES, partitions=PARTITIONS)
    scorers = {}
    learning = []
    incumbent = compile_score(initial)
    previous = None

    def evaluate(tree):
        scorer, receipt = improve_scorer(tree, incumbent, target)
        rows, reused = _batch(programs, scorer, previous)
        scorers[feedback.canonical(tree)] = scorer
        return feedback.Trial(sum(row["cost"] for row in rows), dict(
            rows=rows, reused=reused, self_check=receipt, scorer=asdict(scorer)), scorer)

    def propose(parent, evidence):
        nonlocal incumbent, previous
        incumbent = scorers[feedback.canonical(parent)]
        previous = evidence["rows"]
        examples = _lessons(programs, incumbent, evidence["rows"])
        shortlist = _shortlist(parent, examples) if examples else []
        learning.append(dict(parent=parent, observations=examples, proposals=shortlist))
        return shortlist

    recorded = replay["search"] if replay is not None else None
    search, winner = feedback.search(identity, initial, evaluate, propose,
                                     rounds=rounds, replay=recorded)
    result = dict(search=search, learning=learning)
    if replay is not None:
        feedback.check_replay(result, replay, "lessons")
    return result, winner


def policy_text(scorer):
    """An inspectable Python policy compiled from the checked DAG."""
    values = []
    parameters = ", ".join(f"{name}: pcc.i64" for name in FEATURES)
    lines = ["import pcc", "", f"def rank({parameters}) -> pcc.i64:"]
    for index, op in enumerate(scorer.operations):
        if op.opcode == "arg":
            values.append(FEATURES[index])
        elif op.opcode == "const":
            values.append(str(op.value))
        else:
            a, b = op.operands
            sign = {"add": "+", "sub": "-", "mul": "*"}[op.opcode]
            values.append(f"({values[a]} {sign} {values[b]})")
    return "\n".join([*lines, "    return " + values[scorer.result], ""])


def compare(programs, scorer, *, opponent=None):
    """Use the same snapshot and partition cap for both search policies."""
    fixed = compile_score(SECOND) if opponent is None else opponent
    rows = []
    outputs = {key: [] for key in ("stock", "fixed", "learned")}
    for case in programs:
        state = case.state
        row = dict(input=case.identity(), stock=dict(cost=work(state.incumbent, state.target)))
        outputs["stock"].append(state.incumbent)
        for name, policy in (("fixed", fixed), ("learned", scorer)):
            fn, info = choose(state, policy)
            require(check(state.original, fn, state.proof), "final certificate rejected")
            require(all(execute(fn, args) == expected for args, expected in
                        zip(VECTORS + EDGES, case.answers, strict=True)), "incorrect " + name)
            outputs[name].append(fn)
            row[name] = dict(output=digest(asdict(fn)), **info)
        rows.append(row)
    summaries = {}
    for key in outputs:
        prices = [r[key]["cost"] for r in rows]
        summaries[key] = dict(cost=sum(prices), wins=sum(
            r[key]["cost"] < r["stock"]["cost"] for r in rows),
            partitions=sum(len(r[key].get(k, [])) for r in rows for k in ("trace", "first_trace")),
            scored=sum(len(step["options"]) for r in rows for k in ("trace", "first_trace")
                       for step in r[key].get(k, [])))
    summaries["learned"]["rank_arithmetic"] = policy_cost(scorer) * sum(
        len(step["options"]) for r in rows for step in r["learned"]["trace"])
    diff = [r["learned"]["cost"] - r["fixed"]["cost"] for r in rows]
    return dict(programs=rows, summaries=summaries, versus_fixed=dict(
        wins=sum(d < 0 for d in diff), losses=sum(d > 0 for d in diff),
        ties=diff.count(0), delta=sum(diff))), outputs
