"""Host semantics of the asynchronous protocol workloads."""

import pytest

from benchmarks.python.features import async_protocols as protocols


def test_async_protocol_results(capsys):
    for n in (0, 1, 2, 3, 7, 64, 256, 1024):
        series = n * (n + 1) // 2
        expected = {
            "core.async.await": series,
            "core.async.suspend": series + n,
            "core.async.for": series,
            "core.async.generator": series,
            # Each cycle exits normally, suppresses KeyError, then propagates ValueError.
            "core.async.with": series + 2 * n + (n + 1) // 3 + n // 3,
            "core.async.generator-send-close": series + 3 * n,
            "core.async.throw": series + n,
            "core.async.close": series + n,
        }
        assert protocols.CASES.keys() == expected.keys()
        for name, (operation, expected_64) in protocols.CASES.items():
            result = operation(n)
            assert type(result) is int and result == expected[name], (name, n)
            if n == 64:
                assert result == expected_64, name
    assert capsys.readouterr() == ("", "")


def test_suspended_await_and_generator_cleanup_use_the_sent_values():
    pending = protocols._suspend(2)
    assert pending.send(None) == 1
    assert pending.send(17) == 2
    with pytest.raises(StopIteration) as done:
        pending.send(25)
    assert done.value.value == 42

    pending = protocols._send_and_close(1)
    assert pending.send(None) == 1
    with pytest.raises(StopIteration) as done:
        pending.send(40)
    assert done.value.value == 42
