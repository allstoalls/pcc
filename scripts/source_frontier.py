#!/usr/bin/env python3
"""Parse every source file of a language's target project and record the first blockers.

    python scripts/source_frontier.py ocaml            # compare with the record
    python scripts/source_frontier.py ocaml --write    # replace the record
    python scripts/source_frontier.py ocaml PATH ...   # only these files

The record is tests/<language>/source_frontier.json. It lists the files that do
not parse yet, each with the position, code and message of its first blocker.
A file that parses is only counted: parsing proves nothing about typing or code
generation, and this script does neither.
"""
import argparse
import collections
from concurrent.futures import ProcessPoolExecutor
import importlib
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# language: (directory under the repository, or under $PCC_NODE_SOURCE_ROOT, file patterns)
TARGETS = {
    "scheme": ("projects/ChezScheme-10.4.1", ("**/*.ss", "**/*.sls", "**/*.ms", "s/*.def")),
    "ocaml": ("projects/ocaml-5.5.2/stdlib", ("**/*.ml", "**/*.mli")),
    "prolog": ("projects/scryer-prolog-0.10.0/src", ("**/*.pl",)),
    "haskell": ("projects/ghc-9.14.2/libraries/ghc-internal/src", ("**/*.hs", "**/*.hs-boot")),
    "typescript": (None, ("semantics/tag-runtime/**/*.ts",)),
}
NODE_CHECKOUTS = (os.environ.get("PCC_NODE_SOURCE_ROOT"), ROOT.parent / "pcc-node", ROOT.parents[1] / "pcc-node")


def project_root(language):
    """The directory with the target's sources, or None when pcc-node is not checked out."""
    directory, patterns = TARGETS[language]
    if directory is not None:
        return ROOT / directory
    for candidate in NODE_CHECKOUTS:
        if candidate and any(True for _ in Path(candidate).glob(patterns[0])):
            return Path(candidate)
    return None


def sources(language):
    root = project_root(language)
    if root is None:
        return []
    return sorted({path.relative_to(root).as_posix() for pattern in TARGETS[language][1]
                   for path in root.glob(pattern) if path.is_file()})


class PrologLibraries:
    """The text of a file that a Prolog file imports: its operators change how the importer reads."""

    def __init__(self, path):
        self.root = project_root("prolog")
        self.directory = (self.root / path).parent

    def get(self, specification):
        if specification.startswith("library("):
            found = self.root / "lib" / (specification[len("library("):-1] + ".pl")
        else:
            found = self.directory / (specification + ".pl")
        return found.read_text(encoding="utf-8") if found.is_file() else None


def options(language, path):
    """What a parser needs to know from outside the file."""
    return {"libraries": PrologLibraries(path)} if language == "prolog" else {}


def blocker(language, path):
    """(path, None) for a file that parses, else (path, [position, code, message])."""
    from pcc.frontends.source_tree import SourceError
    parse_source = importlib.import_module("pcc.frontends." + language).parse_source
    raw = (project_root(language) / path).read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    try:
        parse_source(text, path, **options(language, path))
    except SourceError as error:
        where = f"{error.position.line}:{error.position.column}"
        return path, [where, error.code, str(error).removeprefix(f"{error.position}: ")]
    return path, None


def frontier(language, paths=None, jobs=4):
    names = sources(language) if paths is None else list(paths)
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        found = dict(pool.map(blocker, [language] * len(names), names, chunksize=8))
    return {"language": language, "files": len(names),
            "blocked": {name: found[name] for name in names if found[name] is not None}}


def record_path(language):
    return ROOT / "tests" / language / "source_frontier.json"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("language", choices=sorted(TARGETS))
    parser.add_argument("paths", nargs="*")
    parser.add_argument("--write", action="store_true", help="replace the record")
    parser.add_argument("--jobs", type=int, default=4)
    arguments = parser.parse_args(argv)
    if project_root(arguments.language) is None:
        parser.error("no pcc-node checkout found; set PCC_NODE_SOURCE_ROOT")
    if arguments.write and arguments.paths:
        parser.error("--write records the whole project, not single files")
    started = time.monotonic()
    result = frontier(arguments.language, arguments.paths or None, arguments.jobs)
    blocked = result["blocked"]
    print(f"{arguments.language}: {result['files'] - len(blocked)} of {result['files']} files parse "
          f"({time.monotonic() - started:.1f} s)")
    reasons = collections.Counter((code or "error", message) for _, code, message in blocked.values())
    for (code, message), count in reasons.most_common(12):
        example = next(name for name, item in blocked.items() if (item[1] or "error", item[2]) == (code, message))
        print(f"  {count:4} {code}: {message[:110]}  [{example}:{blocked[example][0]}]")
    if arguments.write:
        record_path(arguments.language).write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n",
                                                 encoding="utf-8")
        return 0
    if arguments.paths:
        return 1 if blocked else 0
    recorded = json.loads(record_path(arguments.language).read_text(encoding="utf-8"))
    if recorded != result:
        moved = sorted(name for name in {*blocked, *recorded["blocked"]}
                       if blocked.get(name) != recorded["blocked"].get(name))
        print(f"differs from {record_path(arguments.language).relative_to(ROOT)}: " + ", ".join(moved[:10]))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
