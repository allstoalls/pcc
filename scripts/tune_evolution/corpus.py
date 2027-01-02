"""Fresh arithmetic Python workloads. No corpus generation reads an optimizer score."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from itertools import permutations
from pathlib import Path
import random

from pcc.ir.eqsat.certificate import MAX_DEFINITIONS, MAX_TREE, certificate
from pcc.ir.structured.interpreter import execute
from scripts.pcc_optimization_opportunities import require
from scripts.pcc_optimization_rules import project
from scripts.pcc_optimization_trials import digest
from .engine import Snapshot


HEADER = "import pcc\n\ndef kernel(a: pcc.i64, b: pcc.i64, c: pcc.i64, d: pcc.i64) -> pcc.i64:\n    return "
MASK = (1 << 64) - 1
# One period includes signed operands. Large values also exercise every
# intermediate wrap in the interpreter and the translation validator.
VECTORS = tuple((i - 128, ((3 * i) & 127) - 63, ((i >> 2) & 15) - 8,
                 ((i * 7) & 31) - 15) for i in range(256))
EDGES = ((0, 0, 0, 0), (-1, 1, -1, 1), (-(1 << 63), (1 << 63) - 1, 7, -3),
         ((1 << 63) - 1, 0, -(1 << 63), 2))


@dataclass(frozen=True)
class Program:
    name: str
    source: str
    shape: str
    polynomial: str
    state: Snapshot
    answers: tuple

    def identity(self):
        return dict(name=self.name, source=digest(self.source), shape=self.shape,
                    polynomial=self.polynomial, answers=digest(self.answers))


def _tree(node):
    if isinstance(node, ast.Name) and node.id in ("a", "b", "c", "d"):
        return "_"
    if isinstance(node, ast.Constant) and type(node.value) is int and 0 <= node.value < 1 << 63:
        return "#"
    require(isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Mult, ast.Add, ast.Sub)),
            "only pure add, sub and mul expressions over four arguments are supported")
    a, b = _tree(node.left), _tree(node.right)
    if not isinstance(node.op, ast.Sub):
        a, b = sorted((a, b))
    return type(node.op).__name__ + "(" + a + "," + b + ")"


def _polynomial(terms):
    # Detect the same function even under argument permutations, distributing
    # products, regrouping or cancellation.
    return digest(min(sorted((n, sorted(order[i] for i in indices)) for n, indices in terms)
                      for order in permutations(range(4))))


def parse(name, source, target):
    require(len(source) <= 4096, "program too large")
    # Never execute a source file. Compile only its checked expression to a
    # CPython reference lambda, with no imports, attributes or calls.
    module = ast.parse(source)
    require(len(module.body) == 2 and isinstance(module.body[0], ast.Import)
            and ast.unparse(module.body[0]) == "import pcc"
            and isinstance(module.body[1], ast.FunctionDef), "expected import pcc and one function")
    definition = module.body[1]
    arguments = definition.args
    require(not definition.decorator_list and not getattr(definition, "type_params", ())
            and not (arguments.defaults or arguments.kwonlyargs or arguments.kwarg
                     or arguments.posonlyargs or arguments.vararg)
            and len(arguments.args) == 4 and len(definition.body) == 1
            and isinstance(definition.body[0], ast.Return)
            and all(ann is not None and ast.unparse(ann) == "pcc.i64" for ann in
                    [definition.returns] + [a.annotation for a in arguments.args]),
            "expected a single four-argument pcc.i64 return")
    tree = definition.body[0].value
    names = {arg.arg: new for arg, new in zip(arguments.args, "abcd", strict=True)}
    require(len(names) == 4 and tree is not None, "missing value or duplicate argument")
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            require(node.id in names, "unknown input name")
            node.id = names[node.id]
    require(sum(1 for _ in ast.walk(tree)) <= 150, "expression too large")
    shape = digest(_tree(tree))
    reference = eval(compile("lambda a,b,c,d: " + ast.unparse(tree), "<reference>", "eval"),
                     {"__builtins__": {}})
    fn = project(source, definition.name)
    state = Snapshot.capture(fn, target)
    answers = tuple(reference(*args) & MASK for args in VECTORS + EDGES)
    for args, answer in zip(VECTORS + EDGES, answers):
        require(execute(fn, args) == execute(state.incumbent, args) == answer,
                "Python and PCC disagree on " + name)
    return Program(name, source, shape, _polynomial(state.proof.terms), state, answers)


def load(directory, target, *, exclude=()):
    paths = sorted(Path(directory).glob("*.py"))
    require(1 <= len(paths) <= 128, "expected 1 to 128 Python programs")
    shapes = {row.shape for row in exclude}
    polynomials = {row.polynomial for row in exclude}
    cases = []
    for path in paths:
        p = parse(path.name, path.read_text(), target)
        require(p.shape not in shapes and p.polynomial not in polynomials,
                "duplicate shape or algebraic equivalent: " + path.name)
        shapes.add(p.shape)
        polynomials.add(p.polynomial)
        cases.append(p)
    return tuple(cases)


@dataclass(frozen=True)
class Fingerprint:
    shape: str
    polynomial: str


def generate(folder, seed, count, *, holdout=False, exclude=()):
    """Discovery uses serial sums. Evaluation uses balanced sums of products,
    including some products of affine forms. Exclude by syntax and semantics
    only. There is no test of a candidate (or of profitability) here.
    """
    require(1 <= count <= 128, "invalid batch size")
    rng = random.Random(seed)
    if folder is not None:
        folder.mkdir()
    identities = []
    seen = {p.shape for p in exclude}
    equivalent = {p.polynomial for p in exclude}

    def combine(left, right):
        return "(" + left + rng.choice((" + ", " - ")) + right + ")"

    def product(n):
        atoms = [rng.choice("abcd") for _ in range(n)]
        if holdout and rng.randrange(5) == 0:
            atoms[0] = combine(atoms[0], rng.choice("abcd"))
        return "(" + " * ".join(atoms) + ")"

    def balanced(items):
        if len(items) == 1:
            return items[0]
        cut = len(items) // 2
        return combine(balanced(items[:cut]), balanced(items[cut:]))

    written = 0
    for _ in range(count * 64):
        lengths = [rng.randint(1 if not holdout else 2, 4) for _ in range(rng.randint(5, 9))]
        terms = [product(n) for n in lengths]
        if holdout:
            expr = balanced(terms)
        else:
            expr = terms[0]
            for term in terms[1:]:
                expr = combine(expr, term)
        tree = ast.parse(expr, mode="eval")
        shape = digest(_tree(tree.body))
        if shape in seen:
            continue
        source = HEADER + expr + "\n"
        # Reject inputs outside the published proof domain before selection.
        operators = [node.op for node in ast.walk(tree) if isinstance(node, ast.BinOp)]
        if (len(operators) + 4 > MAX_DEFINITIONS or
                1 + 2 * len(operators) + 2 * sum(isinstance(op, ast.Sub) for op in operators) > MAX_TREE):
            continue
        fn = project(source, "kernel")
        polynomial = _polynomial(certificate(fn).terms)
        if polynomial in equivalent:
            continue
        if folder is not None:
            (folder / f"program_{written:03d}.py").write_text(source)
        identities.append(Fingerprint(shape, polynomial))
        seen.add(shape)
        equivalent.add(polynomial)
        written += 1
        if written == count:
            return identities
    raise ValueError("no more distinct inputs")
