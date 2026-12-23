"""Malformed JSON remains a ValueError and a recoverable C cache miss."""
from pathlib import Path

import pytest

from tests.python.owned_json import owned_json


@pytest.mark.parametrize("source", ["{", "{ ", "{1: 2}", '{"a": 1,}'])
def test_owned_json_decode_error_is_a_value_error(source):
    json = owned_json()
    with pytest.raises(ValueError) as caught:
        json.loads(source)
    assert isinstance(caught.value, json.JSONDecodeError)


def test_malformed_compile_cache_is_a_miss(tmp_path):
    from pcc.frontends.c.evaluator.c_evaluator import _compile_cache_path, _load_compiled_artifact

    key = "ab" + "0" * 62
    path = Path(_compile_cache_path(str(tmp_path), key))
    path.parent.mkdir(parents=True)
    path.write_text("{", encoding="utf-8")
    assert _load_compiled_artifact(str(tmp_path), key) is None
