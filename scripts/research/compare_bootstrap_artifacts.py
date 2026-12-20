"""Find the earliest observed difference in retained bootstrap artifacts.

Read only. The caller must freeze the same source, settings and module order.
An indexed build often leaves empty LLVM text placeholders. They give no
evidence about the IR. A different object alone cannot identify which pass
caused a difference. Execution always has its own CPython comparison.
"""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re


_PHASES = (
    ("ast", "fe/ast/module_{}.json", True),
    ("typed-ir", "objects/module_{}.pre.ll", False),
    ("ir", "objects/module_{}.ll", False),
    ("indexed-ir", "objects/module_{}.pidx", False),
    ("assembly", "objects/module_{}.s", False),
    ("object", "objects/module_{}.direct.pco", True),
)


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _first_offset(left, right):
    """Bound the temporary memory even for a whole compiler image."""
    offset = 0
    with left.open("rb") as a, right.open("rb") as b:
        while True:
            x, y = a.read(65536), b.read(65536)
            if x != y:
                for i in range(min(len(x), len(y))):
                    if x[i] != y[i]:
                        return offset + i
                return offset + min(len(x), len(y))
            if not x:
                raise ValueError("artifacts changed during comparison")
            offset += len(x)


def _compare_files(paths):
    hashes = {arm: _digest(p) if p.is_file() and p.stat().st_size else None
              for arm, p in paths.items()}
    if None in hashes.values():
        return {"kind": "missing-or-empty", "sha256": hashes}
    # Check the duplicate host first. A nondeterministic baseline cannot
    # establish a native compiler regression.
    for arm in ("control", "native"):
        if arm in hashes and hashes["host"] != hashes[arm]:
            return {"kind": arm + "-difference", "sha256": hashes,
                    "offset": _first_offset(paths["host"], paths[arm])}
    return None


def compare_modules(host, native, count, control=None):
    """Attribute each module once and keep missing artifacts distinct."""
    if count < 1:
        raise ValueError("expected a positive module count")
    roots = {"host": Path(host), "native": Path(native)}
    if control is not None:
        roots["control"] = Path(control)
    if len({p.resolve() for p in roots.values()}) != len(roots):
        raise ValueError("need distinct capture directories")
    for root in roots.values():
        for _, pattern, _ in _PHASES:
            for file in root.glob(pattern.format("*")):
                match = re.fullmatch(r"module_(0|[1-9][0-9]*)", file.name.split(".")[0])
                if not match or int(match[1]) >= count:
                    raise ValueError(f"unexpected module artifact {file}")
    compared = Counter()
    differences = []
    for number in range(count):
        for phase, pattern, required in _PHASES:
            paths = {arm: root / pattern.format(number) for arm, root in roots.items()}
            if not required and not any(p.is_file() and p.stat().st_size for p in paths.values()):
                continue
            problem = _compare_files(paths)
            if problem:
                differences.append({"module": number, "phase": phase, **problem})
                break
            compared[phase] += 1
    return {"modules": count, "host_control": control is not None,
            "matching": dict(compared), "first_differences": differences}


def _execution(directory):
    receipt = json.loads((directory / "result.json").read_bytes())
    code = receipt["returncode"]
    if receipt["status"] != "COMPLETE" or type(code) is not int:
        raise ValueError(f"incomplete run in {directory}")
    return {"returncode": code, "stdout": _digest(directory / "stdout"),
            "stderr": _digest(directory / "stderr")}


def compare_programs(root):
    """Compare compiler products and independently check both against CPython."""
    root = Path(root)
    rows = (root / "observations.jsonl").read_text(encoding="utf-8").splitlines()
    if not rows:
        raise ValueError("empty program corpus")
    directories = {p.name for p in root.iterdir() if p.is_dir() and re.match(r"^[0-9]+-", p.name)}
    differences = []
    seen = set()
    for index, line in enumerate(rows):
        item = json.loads(line)
        name = item["case"]
        if not re.fullmatch(r"[a-zA-Z0-9_.-]+", name) or name in seen:
            raise ValueError("invalid or duplicate case name")
        seen.add(name)
        case = root / f"{index}-{name}"
        directories.discard(case.name)
        if _digest(case / "program.py") != item["source"]:
            raise ValueError(f"source changed in {name}")
        products = {}
        for arm in ("pcc0", "pcc1"):
            products[arm] = case / (arm + ".out")
            if _execution(case / arm)["returncode"] or _digest(products[arm]) != item[arm]:
                raise ValueError(f"failed compile or changed executable in {name}/{arm}")
        product = _compare_files({"host": products["pcc0"], "native": products["pcc1"]})
        oracle = _execution(case / "cpython")
        if oracle["returncode"] != item["status"]:
            raise ValueError(f"reference status changed in {name}")
        failing = [arm for arm in products if _execution(case / (arm + "-exec")) != oracle]
        if product or failing:
            differences.append({"case": name, "phase": "executable" if product else "execution",
                                "product": product, "differs_from_cpython": failing})
    if directories:
        raise ValueError("programs without observations: " + ", ".join(sorted(directories)))
    return {"programs": len(rows), "first_differences": differences}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", type=Path)
    parser.add_argument("--native", type=Path)
    parser.add_argument("--control", type=Path)
    parser.add_argument("--modules", type=int)
    parser.add_argument("--programs", type=Path)
    args = parser.parse_args(argv)
    report = {}
    if any(x is not None for x in (args.host, args.native, args.control, args.modules)):
        if not args.host or not args.native or not args.modules:
            parser.error("supply --host, --native and --modules together")
        report["closure"] = compare_modules(args.host, args.native, args.modules, args.control)
    if args.programs:
        report["corpus"] = compare_programs(args.programs)
    if not report:
        parser.error("select module captures or --programs")
    print(json.dumps(report, indent=2))
    return int(any(section["first_differences"] for section in report.values()))


if __name__ == "__main__":
    raise SystemExit(main())
