"""Bounded, deterministic search for the offline PCC optimization tools.

The owner supplies a frozen input, an evaluator and a neighbourhood. Only
the current winner can propose the next changes. Evidence is data, never a
source of commands, source paths, policies or expected scores.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path


MAX_ROUNDS = 16
MAX_TRIALS_PER_ROUND = 8
SCHEMA = "pcc.optimization_feedback.v1"


@dataclass(frozen=True)
class Trial:
    """Minimize an exact, domain-specific integer cost. Keep outputs out of JSON."""

    cost: int
    evidence: dict
    output: object = None

    def __post_init__(self):
        if type(self.cost) is not int or self.cost < 0:
            raise ValueError("expected a nonnegative integer cost")


def canonical(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def sources(*paths):
    """Record both the common search and the implementation of this experiment."""
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (Path(__file__), *map(Path, paths))}


def check_replay(expected, recorded, label):
    if canonical(expected) != canonical(recorded):
        raise ValueError(f"feedback {label} mismatch")


def search(identity, initial, evaluate, propose, *, rounds, replay=None):
    """Evaluate every change against the same frozen inputs, never the last output.

    Policies must be JSON values. Proposal order breaks ties between strict
    improvements. An equal cost never replaces the incumbent. A failed
    legality or behavior check raises in the owner and aborts the search.
    """
    if type(rounds) is not int or not 1 <= rounds <= MAX_ROUNDS:
        raise ValueError(f"rounds must be between 1 and {MAX_ROUNDS}")
    inputs = dict(schema=SCHEMA, experiment=identity, rounds=rounds)
    if replay is not None:
        if not isinstance(replay, dict):
            raise ValueError("invalid feedback report")
        check_replay(inputs, replay.get("inputs"), "identity")

    seen = set()
    trials = []

    def record(policy):
        key = canonical(policy)
        if key in seen:
            return None
        seen.add(key)
        trial = evaluate(policy)
        trials.append(dict(policy=policy, cost=trial.cost, evidence=trial.evidence))
        return trial

    best = record(initial)
    selected = 0
    history = []
    stop = "round_limit"
    for _ in range(rounds):
        parent = selected
        first = len(trials)
        for index, option in enumerate(propose(trials[parent]["policy"], best.evidence)):
            if index >= MAX_TRIALS_PER_ROUND:
                raise ValueError("too many proposals in one round")
            trial = record(option)
            if trial is not None and trial.cost < best.cost:
                selected, best = len(trials) - 1, trial
        history.append(dict(parent=parent, candidates=list(range(first, len(trials))),
                            selected=selected))
        if parent == selected:
            stop = "exhausted" if first == len(trials) else "no_improvement"
            break

    report = dict(inputs=inputs, trials=trials, history=history, stop=stop, selected=selected)
    if replay is not None:
        check_replay(report, replay, "evidence")
    return report, best.output
