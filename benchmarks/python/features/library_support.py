"""Bindings imported by the context manager and local shadowing cases."""
import contextlib
from string import Template


def describe(template):
    return len(template.template)


@contextlib.contextmanager
def phase(events, *, value=1):
    try:
        yield value
    except KeyError:
        events.append(value)
    finally:
        events.append(2)


def plain(value):
    yield value
