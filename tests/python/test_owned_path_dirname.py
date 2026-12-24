"""dirname of pcc's path modules.

The host runs both of pcc's path modules. These are host checks, not native
Windows execution or bootstrap qualification.
"""

import ntpath
import posixpath

import pytest

from tests.python.test_owned_path_basename import PATHS
from tests.host_stdlib_ports import load_path_module


WINDOWS_ORIGIN = r"D:\a\pcc\pcc\pcc\tools\runtime_archive_provenance.py"


@pytest.mark.parametrize("oracle", (posixpath, ntpath), ids=("posix", "windows"))
@pytest.mark.parametrize("path", PATHS + (WINDOWS_ORIGIN,))
def test_dirname_matches_target_lexical_oracle(oracle, path):
    module = load_path_module(oracle.__name__)
    assert module.dirname(path) == oracle.dirname(path)
    assert module.dirname(path.encode()) == oracle.dirname(path.encode())


@pytest.mark.parametrize("oracle", (posixpath, ntpath), ids=("posix", "windows"))
def test_dirname_converts_a_path_object_once(oracle):
    module = load_path_module(oracle.__name__)
    events = []

    class PathValue:
        def __fspath__(self):
            events.append("fspath")
            return WINDOWS_ORIGIN

        def __str__(self):
            raise AssertionError("unexpected stringification")

    assert module.dirname(PathValue()) == oracle.dirname(WINDOWS_ORIGIN)
    assert events == ["fspath"]
    failure = LookupError("original path failure")

    class FailingPath:
        def __fspath__(self):
            raise failure

    with pytest.raises(LookupError) as caught:
        module.dirname(FailingPath())
    assert caught.value is failure
