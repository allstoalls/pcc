"""Inspect immutable optimizer states and import a bounded Python scorer."""

from __future__ import annotations

import ast
from dataclasses import asdict

from pcc.ir.eqsat.certificate import admitted, certificate, check
from pcc.ir.structured.effects import permits
from pcc.ir.structured.uses import uses
from scripts import pcc_optimization_plan as plan
from scripts import pcc_optimization_rules as rules
from scripts.pcc_optimization_opportunities import require
from scripts.pcc_optimization_trials import digest
from . import engine, learn


def read_policy(source):
    """Admit the same program grammar used by mutations, with no Python execution."""
    require(len(source) <= 4096, "rank source too large")
    parsed = ast.parse(source)
    header = ast.parse(learn.policy_text(engine.compile_score(engine.SECOND)))
    require(len(parsed.body) == 2 and isinstance(parsed.body[1], ast.FunctionDef)
            and len(parsed.body[1].body) == 1
            and isinstance(parsed.body[1].body[0], ast.Return), "expected a single rank expression")
    expr = parsed.body[1].body[0].value
    parsed.body[1].body = header.body[1].body
    require(ast.dump(parsed) == ast.dump(header), "wrong rank signature or imports")
    require(expr is not None and sum(1 for _ in ast.walk(expr)) <= 48, "invalid rank body")

    def convert(node):
        if isinstance(node, ast.Name) and node.id in engine.FEATURES:
            return node.id
        require(isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult)),
                "rank accepts only feature arithmetic")
        op = {ast.Add: "add", ast.Sub: "sub", ast.Mult: "mul"}[type(node.op)]
        return [op, convert(node.left), convert(node.right)]

    tree = convert(expr)
    raw = engine.compile_score(tree)
    projected = rules.project(source, "rank")
    require(check(raw, projected, certificate(raw)), "rank projection mismatch")
    return tree


def describe(fn, target):
    """Only the proven scalar subset has no resource or object obligations."""
    require(admitted(fn), "cannot describe effects outside the proof domain")
    return dict(identity=digest(asdict(fn)), definitions=[asdict(op) for op in fn.operations],
                uses=uses(fn), blocks=[asdict(block) for block in fn.body()],
                movable=[i for i, op in enumerate(fn.operations) if permits("move", op.opcode)],
                resources=[], cost=engine.work(fn, target))


def inspect(state, scorer):
    """Enumerate training-style forks on a supplied task without altering selection."""
    winner, info = engine.choose(state, scorer)
    forks = []
    if info["trace"]:
        for action, features, _ in info["trace"][0]["options"]:
            branch, record = engine.choose(state, scorer, force_first=action)
            require(check(state.original, branch, state.proof), "fork certificate rejected")
            forks.append(dict(action=action, features=dict(zip(engine.FEATURES, features, strict=True)),
                              cost=record["cost"], second_cost=record["second_cost"],
                              selected=record["selected"], output=digest(asdict(branch))))
    return dict(original=describe(state.original, state.target),
                stock=describe(state.incumbent, state.target),
                winner=describe(winner, state.target), proof=asdict(state.proof), forks=forks)


def refine(source, scorer, target):
    """Apply the frozen optimizer to an external successor's own decision code."""
    tree = read_policy(source)
    reduced, receipt = engine.improve_scorer(tree, scorer, target)
    code = learn.policy_text(reduced)
    raw = engine.compile_score(tree)
    emitted = rules.project(code, "rank")
    require(check(raw, emitted, certificate(raw)), "emitted rank changed meaning")
    return code, dict(**receipt, emitted=engine.work(emitted, target),
                      input_sha256=plan._sha(source.encode()), output_sha256=plan._sha(code.encode()))
