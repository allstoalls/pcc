"""Whole upstream releases under projects/: one version each, without Git history.

    python -I scripts/pinned_releases.py pin DIRECTORY SOURCE...  (development only)
    python -I scripts/pinned_releases.py check [DIRECTORY...]

SOURCE is a clone of the tag when the RELEASES entry names a Git tree, and else
each official archive in order. A tag archive is not enough: it can lack the
test suite and holds rewritten line endings. The official archives are used
where the release combines several repositories. Every file is copied unchanged. pcc-source-lock.json
records the origin, the files left out and one digest over all others, built
from their Git blob IDs. `check` recomputes it from the bytes on disk and
indexed_digest() from the Git index, which needs no file to be checked out.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[1]
PROJECTS = ROOT / "projects"
ADDED = ("PCC-README.md", "pcc-source-lock.json")
# These would act on this repository: Git would rewrite pinned bytes, and a
# coding agent would follow another project's working instructions.
# A lower-case agents.md also applies on case-insensitive filesystems.
OMITTED = (".gitattributes", "AGENTS.md", "agents.md", "CLAUDE.md")

RELEASES = {
    "asyncpg-0.32.0": {
        "languages": ["Cython", "C", "Python"], "repository": "https://github.com/MagicStack/asyncpg",
        "version": "0.32.0", "license": "Apache-2.0",
        "archives": [("https://files.pythonhosted.org/packages/80/4e/59dc964f962f09e3ed472e5d2d3ba670a41a2be25080dc62ab3db507ff5e/asyncpg-0.32.0.tar.gz",
                      "45e64e56714d888330b884aad1dfb363d0bf43fb343e3d1a8968525f3bade478")],
        "prebuilt": [],
    },
    "rpds-py-2026.12.2": {
        "languages": ["Rust", "Python"], "repository": "https://github.com/crate-py/rpds",
        "version": "2026.12.2", "license": "MIT",
        "archives": [("https://files.pythonhosted.org/packages/df/04/a77c9b884034402146cfca306ee4d350f2d42551f21a4b8a31a51755f740/rpds_py-2026.12.2.tar.gz",
                      "25ef24f80492d603a231817ccbbb31c89807cc871b4cc092f326eb16d2682f81")],
        "prebuilt": [],
    },
    "jiter-0.19.0": {
        "languages": ["Rust", "Python"], "repository": "https://github.com/pydantic/jiter",
        "version": "0.19.0", "license": "MIT",
        "archives": [("https://files.pythonhosted.org/packages/67/de/8dfd06a2153d8ab6a83a8ca8f8ae3ff860ce2fe324ee6a5d05294b621c2a/jiter-0.19.0.tar.gz",
                      "ba3064f8be276d7cfb83c2fb85c858be533da2c2f80f9b048c3781b45a57a195")],
        "prebuilt": [],
    },
    "pydantic-core-2.50.5": {
        "languages": ["Rust", "Python"], "repository": "https://github.com/pydantic/pydantic",
        "version": "2.50.5", "license": "MIT",
        "archives": [("https://files.pythonhosted.org/packages/fb/63/0ceb815a7762576027ce388544c573d440574f95afb1302a2496b96db548/pydantic_core-2.50.5.tar.gz",
                      "1e740886083ff95530d694e6a3f09ed914bcf92a496d16acd307c6c3484fc36d")],
        "prebuilt": [],
    },
    "grpcio-1.86.1": {
        "languages": ["Cython", "C++", "C", "Python"], "repository": "https://github.com/grpc/grpc",
        "version": "1.86.1", "license": "Apache-2.0",
        "archives": [("https://files.pythonhosted.org/packages/2a/74/da73092a5af63c4b799df7c4062f6523b1a0a934fccdede1cbc2c0445a31/grpcio-1.86.1.tar.gz",
                      "46458eb6eb1e12552f14fd6ef2d69cab1829828072553d41feb0ba4ec0128ce8")],
        "prebuilt": [],
    },
    "ftlc-0.6.3": {
        "languages": ["C++", "C"], "repository": "https://github.com/rysana-os/ftlc", "tag": "0.6.3",
        "revision": "3a914e2e60a86c6627d2d1d6909faa0cd95097d5",
        "license": "MIT with runtime exception (see LICENSE); ts/ is MIT with Apache-2.0 parts (see ts/NOTICE.md)",
        "git_tree": "c708b96d25416bffb2f52a6df0e9df72cdc62fa2",
        "prebuilt": [],
    },
    "spark-4.3.0": {
        "languages": ["Scala", "Java"], "repository": "https://github.com/apache/spark", "tag": "v4.3.0",
        "revision": "98bc0212c94705434471627068f41e374ccab143", "license": "Apache-2.0",
        "git_tree": "c6ca2cbb4353ddf93bcd929054295a8bbed5fc46",
        "prebuilt": [],
    },
    "ChezScheme-10.4.1": {
        "languages": ["Scheme"], "repository": "https://github.com/cisco/ChezScheme", "tag": "v10.4.1",
        "revision": "e95a7efbafa2cf3bd5343ea542e6bc909a7ab2c4", "license": "Apache-2.0",
        "archives": [("https://github.com/cisco/ChezScheme/releases/download/v10.4.1/csv10.4.1.tar.gz",
                      "2e74952db7bc177f0c3602e2217a341ba677d733eec4cd7726418c3a4e1ef308")],
        "prebuilt": ["boot/pb/petite.boot", "boot/pb/scheme.boot"],
    },
    "ocaml-5.5.2": {
        "languages": ["OCaml"], "repository": "https://github.com/ocaml/ocaml", "tag": "5.5.2",
        "revision": "c7b6787eb4c2b4a89e2c190e7ffdfa25082d1a6d",
        "license": "LGPL-2.1-only WITH OCaml-LGPL-linking-exception",
        "git_tree": "acea951313bf04a55b51797aeb7b105da7775c0f",
        "prebuilt": ["boot/ocamlc", "boot/ocamllex"],
    },
    "scryer-prolog-0.10.0": {
        "languages": ["Prolog", "Rust"], "repository": "https://github.com/mthom/scryer-prolog", "tag": "v0.10.0",
        "revision": "e7ac3ae0f75724ec038417a775bd6fc26fb011fa", "license": "BSD-3-Clause",
        "git_tree": "70309e24e3e669b532cfaaadd2de1579855d0488",
        "prebuilt": [],
    },
    "ghc-9.14.2": {
        "languages": ["Haskell"], "repository": "https://github.com/ghc/ghc", "tag": "ghc-9.14.2-release",
        "revision": "4639fd4387874d24e236db0ed3ed9e8642455677", "license": "BSD-3-Clause",
        "archives": [("https://downloads.haskell.org/ghc/9.14.2/ghc-9.14.2-src.tar.xz",
                      "1cefc8d44479043590e2a1d6d7693f71ba6a77fa99df0e0530717a0fe370c7b4"),
                     ("https://downloads.haskell.org/ghc/9.14.2/ghc-9.14.2-testsuite.tar.xz",
                      "0a561c1f0113d0dd2f61e3633e2d1b5bfb47ad06e499bedf63810827dc1cfdda")],
        # The release ships the Haskell that alex and happy generate from these.
        "replaced_by_generated_source": [
            "compiler/GHC/Cmm/Lexer.x", "compiler/GHC/Cmm/Parser.y", "compiler/GHC/Parser.y",
            "compiler/GHC/Parser/HaddockLex.x", "compiler/GHC/Parser/Lexer.x", "compiler/GHC/Parser/Lexer/String.x",
            "utils/genprimopcode/Lexer.x", "utils/genprimopcode/Parser.y"],
        "prebuilt": ["testsuite/tests/ghci/linking/dyn/bin_impl_gcc/ASimpL.dll",
                     "testsuite/tests/ghci/linking/dyn/bin_impl_gcc/libASx.dll.a"],
    },
}


def blob_id(value):
    return hashlib.sha1(b"blob %d\0" % len(value) + value).hexdigest()


def digest(blobs):
    """One SHA-256 over {path: Git blob ID}, in path order."""
    lines = "".join(blobs[name] + " " + name + "\n" for name in sorted(blobs))
    return hashlib.sha256(lines.encode("utf-8")).hexdigest()


def archive_members(path):
    """Yield (path below the top directory, executable, bytes) of one archive."""
    with tarfile.open(path) as tar:
        for member in tar:
            if member.isdir():
                continue
            member = tarfile.data_filter(member, "/nonexistent-pcc-destination")
            name = PurePosixPath(*PurePosixPath(member.name).parts[1:]).as_posix()
            if name.rsplit("/", 1)[-1] in OMITTED:
                yield name, False, None
                continue
            if not (member.isfile() or member.islnk()):
                raise ValueError("unexpected archive member type: " + member.name)
            yield name, bool((member.mode or 0) & 0o100), tar.extractfile(member).read()


def clone_members(path, tree):
    """Yield the same triples from the objects of a clone, never from its worktree."""
    git = ["git", "-C", str(path)]
    listing = subprocess.run([*git, "ls-tree", "-r", "-z", tree], check=True, capture_output=True).stdout
    rows = []
    for entry in listing.decode("utf-8").split("\0")[:-1]:
        meta, name = entry.split("\t", 1)
        mode, kind, identity = meta.split()
        if kind == "commit" or name.rsplit("/", 1)[-1] in OMITTED:
            yield name, False, None
        elif mode in ("100644", "100755"):
            rows.append((name, mode == "100755", identity))
        else:
            raise ValueError("unexpected tree entry: " + entry)
    request = "".join(identity + "\n" for _, _, identity in rows).encode()
    objects = subprocess.run([*git, "cat-file", "--batch"], input=request, check=True, capture_output=True).stdout
    offset = 0
    for name, executable, identity in rows:
        end = objects.index(b"\n", offset)
        found, kind, size = objects[offset:end].decode().split()
        value = objects[end + 1:end + 1 + int(size)]
        if (found, kind) != (identity, "blob") or blob_id(value) != identity:
            raise ValueError("clone object differs: " + name)
        offset = end + 2 + int(size)
        yield name, executable, value


def pin(directory, sources):
    release, output = RELEASES[directory], PROJECTS / directory
    if "git_tree" in release:
        members = [clone_members(Path(sources[0]), release["git_tree"])]
    else:
        for source, (_, expected) in zip(sources, release["archives"], strict=True):
            with open(source, "rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                    raise ValueError("archive SHA-256 differs: " + str(source))
        members = [archive_members(source) for source in sources]
    blobs, omitted, total = {}, [], 0
    for group in members:
        for name, executable, value in group:
            if value is None:
                omitted.append(name)
                continue
            if name in blobs or name in ADDED:
                raise ValueError("path comes from two sources: " + name)
            target = output / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(value)
            target.chmod(0o755 if executable else 0o644)
            blobs[name], total = blob_id(value), total + len(value)
    lock = {"schema_version": 1, "kind": "whole-release", "directory": directory,
            **{key: value for key, value in release.items() if key != "archives"},
            "archives": [{"url": url, "sha256": value} for url, value in release.get("archives", [])],
            "omitted": sorted(omitted), "files": len(blobs), "total_bytes": total, "digest": digest(blobs)}
    (output / "pcc-source-lock.json").write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
    return lock


def load_lock(directory):
    return json.loads((PROJECTS / directory / "pcc-source-lock.json").read_text(encoding="utf-8"))


def disk_blobs(root):
    return {path.relative_to(root).as_posix(): blob_id(path.read_bytes())
            for path in root.rglob("*") if path.is_file() and path.relative_to(root).as_posix() not in ADDED}


def indexed_blobs(directory):
    raw = subprocess.run(["git", "ls-files", "-s", "-z", "--", "projects/" + directory], cwd=ROOT, check=True,
                         capture_output=True).stdout.decode("utf-8")
    prefix, blobs = "projects/" + directory + "/", {}
    for entry in raw.split("\0")[:-1]:
        meta, name = entry.split("\t", 1)
        if name.removeprefix(prefix) not in ADDED:
            blobs[name.removeprefix(prefix)] = meta.split()[1]
    return blobs


def main(arguments):
    if arguments[:1] == ["pin"] and len(arguments) >= 3:
        print(json.dumps(pin(arguments[1], arguments[2:]), indent=2))
        return 0
    if arguments[:1] != ["check"]:
        print(__doc__, file=sys.stderr)
        return 2
    failed = [name for name in arguments[1:] or RELEASES
              if digest(disk_blobs(PROJECTS / name)) != load_lock(name)["digest"]]
    print("changed: " + ", ".join(failed) if failed else "all pinned bytes match")
    return bool(failed)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
