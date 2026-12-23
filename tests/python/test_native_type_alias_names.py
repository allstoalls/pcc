"""A module's type alias is the type its annotations name.

``State = dict[...]`` is that module's ``State`` even when another module of
the program, here ``re._parser``, defines a class named ``State``. The parallel
frontend binds every class whose name is unique in the program under its bare
name; an annotation must still read the module's own alias, in the module that
defines it and in a module that imports it. A name imported from ``typing`` is
that typing form in the same way: ``Root: TypeAlias = Path`` stays an alias
when another module defines a class named ``TypeAlias``, as ``ast`` does. Each
program prints the same in CPython and compiled with pcc's self backend.
"""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap

_FILES = {
    "pkg/__init__.py": "",
    "pkg/places.py": """
        class Path:
            def __init__(self, root):
                self.root = root

            def __hash__(self):
                return hash(self.root)

            def __eq__(self, other):
                return isinstance(other, Path) and other.root == self.root
    """,
    "pkg/flow.py": """
        from __future__ import annotations

        from collections.abc import Hashable

        from .places import Path

        State = dict[Hashable, set[Path]]


        def clone(state: State) -> State:
            return {root: set(paths) for root, paths in state.items()}


        def join(states: list[State]) -> State | None:
            if not states:
                return None
            result = clone(states[0])
            for state in states[1:]:
                for root, paths in state.items():
                    result.setdefault(root, set()).update(paths)
            return result
    """,
    "pkg/consumer.py": """
        from .flow import State, clone


        def grow(state: State, root: str) -> State:
            result = clone(state)
            result.setdefault(root, set())
            return result
    """,
    "pkg/syntax.py": """
        class TypeAlias:
            kind = "statement"
    """,
    "pkg/names.py": """
        from typing import TypeAlias

        from .places import Path

        Root: TypeAlias = Path


        def make(name: str) -> Root:
            return Path(name)
    """,
    "main.py": """
        import re
        from pkg.consumer import grow
        from pkg.flow import clone, join
        from pkg.names import make
        from pkg.places import Path
        from pkg.syntax import TypeAlias

        s = {"a": {Path("x")}}
        joined = join([s, {"b": {Path("y")}}])
        print(len(clone(s)["a"]), sorted(joined), len(joined["a"]), join([]))
        print(sorted(grow(s, "c")), type(grow(s, "d")).__name__)
        print(make("z") == Path("z"), TypeAlias.kind)
        print(re.compile("a+").match("aab").group(), type(re.compile("b")).__name__)
    """,
}


def test_module_alias_wins_over_a_class_of_another_module(tmp_path, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    for name, text in _FILES.items():
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")
    main = tmp_path / "main.py"
    expected = subprocess.run(
        [sys.executable, "-E", "-s", "-W", "ignore", str(main)],
        capture_output=True, text=True, timeout=120, cwd=tmp_path,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    # Only the parallel frontend preloads the program's classes by bare name.
    monkeypatch.setenv("PCC_PY_FRONTEND_JOBS", "4")
    binary = tmp_path / "main.out"
    compile_python(str(main), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120, cwd=tmp_path,
        env={**os.environ, "PATH": "/nonexistent"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    assert native.stdout.splitlines() == expected.stdout.splitlines()
