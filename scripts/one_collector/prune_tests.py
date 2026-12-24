"""Find the tests that exist only for what the one-collector work removed.

A test is dead when its own source, or a module-level name it uses, names a
removed runtime symbol or word, a deleted runtime module, or selects one of
collectors 1-4. A file whose tests are all dead is deleted; in a mixed file
only the dead tests go.

    prune_tests.py report | apply
"""
from __future__ import annotations

import ast
from hashlib import sha256
import io
import json
import re
import sys
import tokenize
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
(REPO / "build" / "one-collector").mkdir(parents=True, exist_ok=True)
RETAINED = Path(__file__).with_name("retained_controls.json")
removed = json.load(open(Path(__file__).with_name("removed.json")))
NAMES = set(removed["symbols"]) | set(removed["globals"]) | {m for m in removed["modules"]}
IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
SELECT = re.compile(
    r"""PCC_GC_BACKEND["']?\s*[:=,]\s*["']?[1-4]\b|"""
    r"""pcc_gc_set_backend|gc_backend\s*=\s*[1-4]\b|backend\s*(?:==|in)\s*\(?[1-4]\b"""
)


def dead_text(text: str) -> bool:
    if SELECT.search(text):
        return True
    return not NAMES.isdisjoint(IDENT.findall(text))


def segment(lines, node) -> str:
    first = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])
    return "".join(lines[first - 1:node.end_lineno])


def control_fingerprint(source, node):
    """Bind a reviewed reader/control to the test and its local code and data."""
    tree = ast.parse(source)
    bindings = {}
    selected = {}
    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bindings[stmt.name] = stmt
        elif isinstance(stmt, (ast.Assign, ast.AnnAssign, ast.Import, ast.ImportFrom)):
            for part in ast.walk(stmt):
                if isinstance(part, ast.Name) and isinstance(part.ctx, ast.Store):
                    bindings[part.id] = stmt
                if isinstance(part, ast.alias):
                    bindings[part.asname or part.name.split(".")[0]] = stmt
        elif not (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant)):
            # Module initialization also applies to this test.
            selected[stmt.lineno] = stmt
    pending = [node, *selected.values()]
    visited = set()
    while pending:
        stmt = pending.pop()
        if stmt.lineno in visited:
            continue
        visited.add(stmt.lineno)
        selected[stmt.lineno] = stmt
        for part in ast.walk(stmt):
            if isinstance(part, ast.Name):
                name = part.id
            elif isinstance(part, ast.arg):
                name = part.arg
            else:
                continue
            if name in bindings:
                pending.append(bindings[name])
    content = "\n".join(ast.dump(selected[line]) for line in sorted(selected))
    return sha256(content.encode()).hexdigest()


def dependency_lines(source, tree):
    """Keep executable text (including embedded fixtures) at its original lines.

    A migration note or an assertion forbidding an old ABI in emitted IR
    does not call that ABI. The right operand of a negative assertion can
    still perform an obsolete operation and must remain visible.
    """
    lines = source.splitlines(keepends=True)
    if not dead_text(source):
        return lines
    # AST columns count UTF-8 bytes; tokenizer columns count characters.
    rows = [bytearray(line.encode("utf-8")) for line in lines]

    def mask(start, left, end, right):
        for line in range(start - 1, end):
            row = rows[line]
            lo = left if line == start - 1 else 0
            hi = right if line == end - 1 else len(row.rstrip(b"\r\n"))
            row[lo:hi] = b" " * (hi - lo)

    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type == tokenize.COMMENT:
            row, col = token.start
            left = len(lines[row - 1][:col].encode("utf-8"))
            mask(row, left, row, left + len(token.string.encode("utf-8")))
    for node in ast.walk(tree):
        literal = None
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if ast.get_docstring(node, clean=False) is not None:
                literal = node.body[0].value
        elif isinstance(node, ast.Assert):
            expr = node.test
            if (isinstance(expr, ast.Compare) and len(expr.ops) == 1
                    and isinstance(expr.ops[0], ast.NotIn)
                    and isinstance(expr.left, ast.Constant) and isinstance(expr.left.value, str)):
                literal = expr.left
        if literal is not None:
            mask(literal.lineno, literal.col_offset, literal.end_lineno, literal.end_col_offset)
    return [row.decode("utf-8") for row in rows]


def classify(path: Path):
    source = path.read_text(encoding="utf-8", errors="replace")
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    lines = source.splitlines(keepends=True)
    executable = dependency_lines(source, tree)
    # module-level names whose definition is dead (one level of use)
    dead_names = set()
    module_dead = False
    for statement in tree.body:
        text = segment(executable, statement)
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if not statement.name.startswith(("test_", "Test")) and dead_text(text):
                dead_names.add(statement.name)
        elif isinstance(statement, (ast.Assign, ast.AnnAssign)):
            if dead_text(text):
                targets = statement.targets if isinstance(statement, ast.Assign) else [statement.target]
                for target in targets:
                    for name in ast.walk(target):
                        if isinstance(name, ast.Name):
                            dead_names.add(name.id)
        elif isinstance(statement, (ast.Expr, ast.If, ast.Try, ast.With, ast.For)):
            if dead_text(text) and not (isinstance(statement, ast.Expr)
                                         and isinstance(statement.value, ast.Constant)):
                module_dead = True
    # close over helpers that use dead helpers
    changed = True
    while changed:
        changed = False
        for statement in tree.body:
            if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if statement.name in dead_names or statement.name.startswith(("test_", "Test")):
                    continue
                used = {n.id for n in ast.walk(statement) if isinstance(n, ast.Name)}
                if used & dead_names:
                    dead_names.add(statement.name)
                    changed = True
    tests = []
    for statement in tree.body:
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)) and statement.name.startswith("test_"):
            text = segment(executable, statement)
            used = {n.id for n in ast.walk(statement) if isinstance(n, ast.Name)}
            tests.append((statement, module_dead or dead_text(text) or bool(used & dead_names)))
        elif isinstance(statement, ast.ClassDef) and statement.name.startswith("Test"):
            text = segment(executable, statement)
            used = {n.id for n in ast.walk(statement) if isinstance(n, ast.Name)}
            tests.append((statement, module_dead or dead_text(text) or bool(used & dead_names)))
    return source, lines, tests, dead_names, module_dead


def main(argv) -> int:
    apply = len(argv) > 0 and argv[0] == "apply"
    whole, partial, helpers = [], [], []
    reviews = json.loads(RETAINED.read_text())
    retained = {}
    changed_reviews = []
    for path in sorted((REPO / "tests").rglob("*.py")):
        result = classify(path)
        if result is None:
            continue
        source, lines, tests, dead_names, module_dead = result
        if not tests:
            # a helper module: dead when its own text is
            if dead_text(source) and path.name not in ("conftest.py", "__init__.py"):
                helpers.append(path)
            continue
        dead = []
        for node, flagged in tests:
            if not flagged:
                continue
            identity = f"{path.relative_to(REPO).as_posix()}::{node.name}"
            review = reviews.get(identity)
            if review and review["fingerprint"] == control_fingerprint(source, node):
                retained[identity] = review["reason"]
            else:
                dead.append(node)
                if review:
                    changed_reviews.append(identity)
        if not dead:
            continue
        if len(dead) == len(tests):
            whole.append(path)
        else:
            partial.append((path, dead, len(tests)))
    print("test files to delete:", len(whole))
    print("test files losing some tests:", len(partial), "tests:", sum(len(d) for _p, d, _n in partial))
    print("helper modules naming removed things (not touched):", len(helpers))
    print("retained historical-input and negative controls:", len(retained))
    json.dump({"whole": [p.relative_to(REPO).as_posix() for p in whole],
               "partial": {p.relative_to(REPO).as_posix(): [t.name for t in d] for p, d, _n in partial},
               "helpers": [p.relative_to(REPO).as_posix() for p in helpers],
               "retained_controls": retained, "changed_reviews": changed_reviews},
              open(REPO / "build/one-collector/prune.json", "w"), indent=1)
    if not apply:
        return 0
    if changed_reviews:
        raise SystemExit("changed compatibility controls require review before applying the candidate list")
    for path in whole:
        path.unlink()
    for path, dead, _count in partial:
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        for node in sorted(dead, key=lambda n: n.lineno, reverse=True):
            first = min([node.lineno] + [d.lineno for d in node.decorator_list])
            del lines[first - 1:node.end_lineno]
            index = first - 1
            while (index < len(lines) and index >= 2 and lines[index].strip() == ""
                   and lines[index - 1].strip() == "" and lines[index - 2].strip() == ""):
                del lines[index]
        text = "".join(lines).rstrip("\n") + "\n"
        path.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
