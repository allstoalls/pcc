"""docs/repository-map.md routes agents to every tracked area of the tree.

A session that cannot find an area (for example the upstream sources in
``projects/``) reports it missing. Every tracked top-level directory, each
subdirectory of ``pcc/``, ``pcc/frontends/``, ``tests/`` and ``scripts/``, each
top-level ``pcc/`` module and each ``projects/`` entry must be named in the map,
and every path the map names under those roots must still exist.
"""

import re
import subprocess
from pathlib import Path


def _repo_root():
    current = Path(__file__).resolve().parent
    while current != current.parent:
        if (current / "AGENTS.md").exists():
            return current
        current = current.parent
    raise AssertionError("AGENTS.md not found above " + __file__)


ROOT = _repo_root()
MAP = ROOT / "docs" / "repository-map.md"
CHECKED_ROOTS = ("pcc/", "tests/", "scripts/", "projects/")


def _tracked():
    result = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True,
                            timeout=60, check=True)
    return [path for path in result.stdout.decode("utf-8", "surrogateescape").split("\0") if path]


def _named(text):
    return {token.rstrip("/") for token in re.findall(r"`([^`\s]+)`", text)}


def _required(paths):
    required = set()
    for path in paths:
        parts = path.split("/")
        if len(parts) > 1:
            required.add(parts[0])
        if parts[0] in ("pcc", "tests", "scripts") and len(parts) > 2:
            required.add("/".join(parts[:2]))
        if parts[:2] == ["pcc", "frontends"] and len(parts) > 3:
            required.add("/".join(parts[:3]))
        if parts[0] == "pcc" and len(parts) == 2 and parts[1].endswith(".py"):
            required.add(path)
        if parts[0] == "projects" and len(parts) >= 2 and parts[1] != ".gitattributes":
            required.add("/".join(parts[:2]))
    return required


def test_map_names_every_tracked_area():
    named = _named(MAP.read_text(encoding="utf-8"))
    missing = sorted(_required(_tracked()) - named)
    assert not missing, "add to docs/repository-map.md: " + ", ".join(missing)


def test_map_paths_exist():
    stale = sorted(
        token for token in _named(MAP.read_text(encoding="utf-8"))
        if token.startswith(CHECKED_ROOTS) and "*" not in token and not (ROOT / token).exists()
    )
    assert not stale, "docs/repository-map.md names missing paths: " + ", ".join(stale)


def test_agent_guide_routes_to_the_map_and_projects():
    guide = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert "(docs/repository-map.md)" in guide
    assert "`projects/`" in guide
