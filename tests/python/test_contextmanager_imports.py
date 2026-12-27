"""An import inside a function binds the decorated value, as at module level."""
from __future__ import annotations

import pytest

from pcc.frontends.python.pipeline_context import build_closed_world_context
from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime


SCOPES = '''from contextlib import contextmanager
import contextlib


@contextmanager
def saved(log, *, on=True):
    log.append("enter" if on else "off")
    try:
        yield len(log)
    except KeyError as exc:
        log.append(str(exc))
    finally:
        log.append("leave")


@contextlib.contextmanager
def renamed(log):
    with saved(log, on=False) as value:
        yield value


class Session:
    @contextmanager
    def opened(self, log):
        log.append("method")
        try:
            yield self
        finally:
            log.append("closed")


def ordinary():
    yield 1
'''
PROGRAM = '''def by_name(log):
    from scopes import saved
    with saved(log) as value:
        log.append(value)


def aliased(log, marker):
    from scopes import saved as scope
    with scope(log, on=isinstance(marker, str)) as value:
        log.append(value)
        raise KeyError("handled")


def qualified(log):
    import scopes
    with scopes.renamed(log) as value:
        log.append(value)
    session = scopes.Session()
    with session.opened(log) as current:
        log.append(current is session)


def main():
    log = []
    by_name(log)
    aliased(log, 1)
    qualified(log)
    print(log)
    from scopes import ordinary
    try:
        with ordinary():
            print("unreachable")
    except TypeError:
        print("plain generator rejected")


main()
'''


@pytest.mark.parametrize("full", (False, True))
def test_context_manager_exports_are_factories(tmp_path, full):
    provider = tmp_path / "scopes.py"
    provider.write_text(SCOPES, encoding="utf-8")
    _, exports, _ = build_closed_world_context(
        [str(provider)], ["scopes"], lift_indices={0} if full else set(),
    )
    for name in ("saved", "renamed"):
        row = exports["scopes"][name]
        assert row["semantic_decorator"] is True and row["needs_object"] is True
    assert not exports["scopes"]["ordinary"].get("semantic_decorator")


@pytest.mark.integration
def test_local_import_calls_the_bound_factory(
    tmp_path, capfd, request, python_program_compiler, explicit_owned_runtime,
):
    (tmp_path / "scopes.py").write_text(SCOPES, encoding="utf-8")
    expected = (
        "['enter', 1, 'leave', 'off', 4, \"'handled'\", 'leave', 'off', 8, 'leave', 'method', True, 'closed']\n"
        "plain generator rejected\n"
    )
    assert_owned_program(
        PROGRAM, expected, tmp_path, python_program_compiler,
        request.node.callspec.params["python_program_compiler"], explicit_owned_runtime, capfd,
        provenance_probe="2",
    )
