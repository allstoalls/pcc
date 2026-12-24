"""Host-only evidence and cleanup controls for the captured-process helper."""

from __future__ import annotations

import io
import os
from pathlib import Path
import signal
import subprocess
import sys
import textwrap

import pytest

from tests.python import process_timeout


pytestmark = pytest.mark.pcc_gate(probe=lambda: os.name == "posix")

_ROOT = Path(__file__).resolve().parents[2]
_STDOUT = "child stdout: caf\u00e9\n"
_STDERR = "child stderr: \u2014 diagnostic\n"


def _handlers():
    return {sig: signal.getsignal(sig) for sig in (signal.SIGINT, signal.SIGTERM)}


def _fake_process(monkeypatch, outcomes):
    class Process:
        pid = 12345
        returncode = -signal.SIGTERM

        def __init__(self):
            self.timeouts = []
            self.signals = []
            self.outcomes = iter(outcomes)

        def communicate(self, timeout=None):
            self.timeouts.append(timeout)
            outcome = next(self.outcomes)
            if callable(outcome):
                outcome = outcome()
            if isinstance(outcome, BaseException):
                raise outcome
            return outcome

    proc = Process()
    monkeypatch.setattr(process_timeout.subprocess, "Popen", lambda *args, **kwargs: proc)
    monkeypatch.setattr(
        process_timeout, "_kill_process_group", lambda proc, sig: proc.signals.append(sig)
    )
    return proc


@pytest.mark.parametrize(
    "error", [KeyboardInterrupt(), SystemExit(143), RuntimeError("communicate failed")],
    ids=["keyboard-interrupt", "system-exit", "ordinary-error"],
)
def test_interrupted_output_is_captured_before_reraising(monkeypatch, capsys, error):
    before = _handlers()
    proc = _fake_process(monkeypatch, [error, (_STDOUT, _STDERR)])

    with pytest.raises(type(error)) as raised:
        process_timeout.run_process_group_timeout(["owned-child"], timeout=9)

    assert raised.value is error
    assert _handlers() == before
    assert proc.timeouts == [9, 2.0]
    assert proc.signals == [signal.SIGTERM]
    captured = capsys.readouterr()
    assert captured.out == _STDOUT
    assert captured.err == _STDERR + (
        "\n[INTERRUPT] killed process group for owned-child after 9.0s\n"
    )


@pytest.mark.parametrize("stream_name", ["stdout", "stderr"])
@pytest.mark.parametrize("operation", ["write", "flush"])
@pytest.mark.parametrize(
    "error, publication_error",
    [
        (KeyboardInterrupt(), BrokenPipeError("capture closed")),
        (SystemExit(143), KeyboardInterrupt()),
        (RuntimeError("communicate failed"), SystemExit(99)),
    ],
    ids=["keyboard-interrupt", "system-exit", "ordinary-error"],
)
def test_capture_failure_preserves_original_exception_and_other_stream(
    monkeypatch, capsys, stream_name, operation, error, publication_error
):
    class BrokenStream(io.StringIO):
        def write(self, text):
            if operation == "write":
                raise publication_error
            return super().write(text)

        def flush(self):
            if operation == "flush":
                raise publication_error
            return super().flush()

    before = _handlers()
    proc = _fake_process(monkeypatch, [error, (_STDOUT, _STDERR)])
    with monkeypatch.context() as capture_patch:
        capture_patch.setattr(sys, stream_name, BrokenStream())
        with pytest.raises(type(error)) as raised:
            process_timeout.run_process_group_timeout(["owned-child"], timeout=9)

    assert raised.value is error
    assert _handlers() == before
    assert proc.signals == [signal.SIGTERM]
    captured = capsys.readouterr()
    if stream_name == "stdout":
        assert captured.out == ""
        assert captured.err == _STDERR + (
            "\n[INTERRUPT] killed process group for owned-child after 9.0s\n"
        )
    else:
        assert captured.out == _STDOUT
        assert captured.err == ""


@pytest.mark.parametrize("returncode", [0, 7], ids=["success", "failure"])
def test_normal_return_does_not_publish_captured_output(capsys, returncode):
    before = _handlers()
    result = process_timeout.run_process_group_timeout(
        [
            sys.executable, "-c",
            f"import sys; print({_STDOUT!r}, end=''); "
            f"print({_STDERR!r}, end='', file=sys.stderr); sys.exit({returncode})",
        ],
        timeout=10,
    )

    assert result.returncode == returncode
    assert result.stdout == _STDOUT
    assert result.stderr == _STDERR
    assert _handlers() == before
    assert capsys.readouterr() == ("", "")


def test_timeout_return_does_not_publish_captured_output(monkeypatch, capsys):
    before = _handlers()
    proc = _fake_process(
        monkeypatch, [subprocess.TimeoutExpired(["owned-child"], 9), (_STDOUT, _STDERR)]
    )
    result = process_timeout.run_process_group_timeout(["owned-child"], timeout=9)

    assert result.returncode == 124
    assert result.stdout == _STDOUT
    assert result.stderr == _STDERR + (
        "\n[TIMEOUT] killed process group for owned-child after 9.0s\n"
    )
    assert proc.timeouts == [9, 2.0]
    assert proc.signals == [signal.SIGTERM]
    assert _handlers() == before
    assert capsys.readouterr() == ("", "")


def test_interruption_keeps_evidence_after_sigkill_escalation(monkeypatch, capsys):
    error = KeyboardInterrupt()
    before = _handlers()
    proc = _fake_process(
        monkeypatch,
        [error, subprocess.TimeoutExpired(["owned-child"], 2), (_STDOUT, _STDERR)],
    )
    with pytest.raises(KeyboardInterrupt) as raised:
        process_timeout.run_process_group_timeout(["owned-child"], timeout=9)

    assert raised.value is error
    assert proc.timeouts == [9, 2.0, None]
    assert proc.signals == [signal.SIGTERM, signal.SIGKILL]
    assert _handlers() == before
    captured = capsys.readouterr()
    assert captured.out == _STDOUT
    assert captured.err == _STDERR + (
        "\n[INTERRUPT] killed process group for owned-child after 9.0s\n"
    )


@pytest.mark.parametrize(
    "error",
    [
        subprocess.TimeoutExpired(["owned-child"], 9, output=b"partial stdout"),
        KeyboardInterrupt(),
        SystemExit(143),
        RuntimeError("communicate failed"),
    ],
    ids=["timeout", "keyboard-interrupt", "system-exit", "ordinary-error"],
)
@pytest.mark.parametrize("stage", ["term", "kill", "drain", "drain-after-kill"])
def test_cleanup_failure_preserves_original_exception(monkeypatch, capsys, error, stage):
    before = _handlers()
    cleanup_error = PermissionError(1, "Operation not permitted")
    outcomes = [error]
    if stage in ("kill", "drain-after-kill"):
        outcomes.append(subprocess.TimeoutExpired(["owned-child"], 2))
    if stage in ("drain", "drain-after-kill"):
        cleanup_error = OSError("capture failed")
        outcomes.append(cleanup_error)
    proc = _fake_process(monkeypatch, outcomes)

    def kill_group(proc, sig):
        proc.signals.append(sig)
        if stage == "term" or (stage == "kill" and sig == signal.SIGKILL):
            raise cleanup_error

    monkeypatch.setattr(process_timeout, "_kill_process_group", kill_group)
    with pytest.raises(type(error)) as raised:
        process_timeout.run_process_group_timeout(["owned-child"], timeout=9)

    assert raised.value is error
    assert error.__cause__ is cleanup_error
    warning = (
        "Process-group cleanup failed; owned children may still be running: "
        f"{type(cleanup_error).__name__}: {cleanup_error}"
    )
    assert error.__notes__[-1] == warning
    assert proc.signals == (
        [signal.SIGTERM, signal.SIGKILL]
        if stage in ("kill", "drain-after-kill") else [signal.SIGTERM]
    )
    expected_timeouts = [9] if stage == "term" else [9, 2.0]
    if stage == "drain-after-kill":
        expected_timeouts.append(None)
    assert proc.timeouts == expected_timeouts
    if isinstance(error, subprocess.TimeoutExpired):
        assert error.output == b"partial stdout"
        assert error.timeout == 9
    assert _handlers() == before
    assert capsys.readouterr() == ("", warning + "\n")


@pytest.mark.parametrize("signum", [signal.SIGINT, signal.SIGTERM])
@pytest.mark.parametrize("cleanup_fails", [False, True], ids=["cleaned", "denied"])
def test_signal_handler_preserves_interruption_and_has_one_cleanup_owner(
    monkeypatch, capsys, signum, cleanup_fails
):
    before = _handlers()

    def interrupt():
        # Invoke the installed handler directly, without sending an OS signal.
        signal.getsignal(signum)(signum, None)

    proc = _fake_process(monkeypatch, [interrupt, (_STDOUT, _STDERR)])
    cleanup_error = PermissionError(1, "Operation not permitted")

    def kill_group(proc, sig):
        proc.signals.append(sig)
        if cleanup_fails:
            raise cleanup_error

    monkeypatch.setattr(process_timeout, "_kill_process_group", kill_group)
    expected = KeyboardInterrupt if signum == signal.SIGINT else SystemExit
    with pytest.raises(expected) as raised:
        process_timeout.run_process_group_timeout(["owned-child"], timeout=9)

    if signum == signal.SIGTERM:
        assert raised.value.code == 128 + signum
    assert proc.signals == [signal.SIGTERM]
    assert _handlers() == before
    captured = capsys.readouterr()
    if cleanup_fails:
        assert raised.value.__cause__ is cleanup_error
        assert "owned children may still be running" in raised.value.__notes__[-1]
        assert proc.timeouts == [9]
        assert captured == ("", raised.value.__notes__[-1] + "\n")
    else:
        assert proc.timeouts == [9, 2.0]
        assert captured.out == _STDOUT
        assert captured.err == _STDERR + (
            "\n[INTERRUPT] killed process group for owned-child after 9.0s\n"
        )


@pytest.mark.parametrize("operation", ["write", "flush"])
@pytest.mark.parametrize(
    "error",
    [
        subprocess.TimeoutExpired(["owned-child"], 9),
        KeyboardInterrupt(),
        SystemExit(143),
        RuntimeError("communicate failed"),
    ],
    ids=["timeout", "keyboard-interrupt", "system-exit", "ordinary-error"],
)
def test_cleanup_warning_failure_preserves_original_exception(monkeypatch, error, operation):
    class BrokenStream(io.StringIO):
        def write(self, text):
            if operation == "write":
                raise BrokenPipeError("capture closed")
            return super().write(text)

        def flush(self):
            if operation == "flush":
                raise KeyboardInterrupt()
            return super().flush()

    before = _handlers()
    proc = _fake_process(monkeypatch, [error])
    cleanup_error = PermissionError(1, "Operation not permitted")

    def kill_group(proc, sig):
        proc.signals.append(sig)
        raise cleanup_error

    monkeypatch.setattr(process_timeout, "_kill_process_group", kill_group)
    with monkeypatch.context() as capture_patch:
        capture_patch.setattr(sys, "stderr", BrokenStream())
        with pytest.raises(type(error)) as raised:
            process_timeout.run_process_group_timeout(["owned-child"], timeout=9)

    assert raised.value is error
    assert error.__cause__ is cleanup_error
    assert "owned children may still be running" in error.__notes__[-1]
    assert proc.signals == [signal.SIGTERM]
    assert proc.timeouts == [9]
    assert _handlers() == before


def test_interruption_during_handler_installation_still_cleans_up(monkeypatch, capsys):
    before = _handlers()
    proc = _fake_process(monkeypatch, [(_STDOUT, _STDERR)])
    install = signal.signal
    interrupted = False

    def install_and_interrupt(signum, handler):
        nonlocal interrupted
        result = install(signum, handler)
        if signum == signal.SIGINT and not interrupted:
            interrupted = True
            handler(signum, None)
        return result

    monkeypatch.setattr(process_timeout.signal, "signal", install_and_interrupt)
    with pytest.raises(KeyboardInterrupt):
        process_timeout.run_process_group_timeout(["owned-child"], timeout=9)

    assert proc.signals == [signal.SIGTERM]
    assert proc.timeouts == [2.0]
    assert _handlers() == before
    captured = capsys.readouterr()
    assert captured.out == _STDOUT
    assert captured.err == _STDERR + (
        "\n[INTERRUPT] killed process group for owned-child after 9.0s\n"
    )


@pytest.mark.parametrize("signum", [signal.SIGINT, signal.SIGTERM])
def test_real_signal_preserves_output_exit_and_descendant_cleanup(tmp_path, signum):
    # The signal targets only this test's runner. All processes are tiny Python
    # children with finite lifetimes; no compiler or runtime is invoked.
    ready = tmp_path / "descendant.ready"
    descendant = textwrap.dedent(f"""
        import signal
        import time
        from pathlib import Path

        def terminate(signum, frame):
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            print("DESCENDANT_TERMINATED", flush=True)
            raise SystemExit(0)

        signal.signal(signal.SIGTERM, terminate)
        Path({str(ready)!r}).touch()
        time.sleep(8)
        raise SystemExit(73)
    """)
    child = tmp_path / "child.py"
    child.write_text(textwrap.dedent(f"""
        import os
        import signal
        import subprocess
        import sys
        import time
        from pathlib import Path

        descendant = subprocess.Popen([sys.executable, "-c", {descendant!r}])

        def terminate(signum, frame):
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            status = descendant.wait(timeout=2)
            print("DESCENDANT_REAPED:" + str(status), flush=True)
            raise SystemExit(0)

        signal.signal(signal.SIGTERM, terminate)
        deadline = time.monotonic() + 5
        while not Path({str(ready)!r}).exists():
            if time.monotonic() >= deadline:
                descendant.kill()
                descendant.wait()
                raise SystemExit(74)
            time.sleep(0.01)
        print({_STDOUT!r}, end="", flush=True)
        print({_STDERR!r}, end="", file=sys.stderr, flush=True)
        os.kill(os.getppid(), {int(signum)})
        time.sleep(8)
    """), encoding="utf-8")
    runner = textwrap.dedent(f"""
        import signal
        import sys
        sys.path.insert(0, {str(_ROOT)!r})
        from tests.python.process_timeout import run_process_group_timeout

        def previous_handler(signum, frame):
            raise AssertionError("previous handler called inside helper")

        for signum in (signal.SIGINT, signal.SIGTERM):
            signal.signal(signum, previous_handler)
        try:
            run_process_group_timeout([sys.executable, {str(child)!r}], timeout=10)
        finally:
            assert signal.getsignal(signal.SIGINT) is previous_handler
            assert signal.getsignal(signal.SIGTERM) is previous_handler
            print("HANDLERS_RESTORED", file=sys.stderr, flush=True)
        raise AssertionError("interruption returned normally")
    """)
    result = subprocess.run(
        [sys.executable, "-c", runner],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15,
    )

    if signum == signal.SIGINT:
        assert result.returncode in (-signal.SIGINT, 128 + signal.SIGINT), result.stderr
        assert "KeyboardInterrupt" in result.stderr
    else:
        assert result.returncode == 128 + signal.SIGTERM, result.stderr
    assert result.stdout.count(_STDOUT) == 1
    assert result.stdout.count("DESCENDANT_TERMINATED\n") == 1
    assert result.stdout.count("DESCENDANT_REAPED:0\n") == 1
    assert result.stderr.count(_STDERR) == 1
    assert result.stderr.count("[INTERRUPT] killed process group") == 1
    assert result.stderr.count("HANDLERS_RESTORED\n") == 1


def test_stderr_path_is_on_disk_while_the_child_runs(tmp_path):
    """An outer deadline can kill the caller mid-run; the file must already
    hold what the child printed, not only what a finished run returns."""
    import threading
    import time

    sink = tmp_path / "child.stderr"
    release = tmp_path / "release"
    script = textwrap.dedent(f"""
        import os, sys, time
        sys.stderr.write("started\\n")
        sys.stderr.flush()
        deadline = time.monotonic() + 30
        while not os.path.exists({str(release)!r}) and time.monotonic() < deadline:
            time.sleep(0.05)
    """)
    results = []
    worker = threading.Thread(target=lambda: results.append(
        process_timeout.run_process_group_timeout(
            [sys.executable, "-c", script], timeout=60, stderr_path=sink,
        )
    ))
    worker.start()
    seen = ""
    deadline = time.monotonic() + 30
    while not seen and time.monotonic() < deadline:
        seen = sink.read_text(encoding="utf-8") if sink.exists() else ""
        time.sleep(0.05)
    release.write_text("go", encoding="utf-8")
    worker.join(60)
    assert seen == "started\n"
    assert len(results) == 1 and results[0].returncode == 0
    assert results[0].stderr == "started\n"


def test_stderr_path_keeps_partial_output_and_the_timeout_note(tmp_path):
    sink = tmp_path / "child.stderr"
    script = (
        "import sys, time; sys.stdout.write('out'); sys.stdout.flush(); "
        "sys.stderr.write('partial \\u2014 line\\n'); sys.stderr.flush(); time.sleep(30)"
    )
    result = process_timeout.run_process_group_timeout(
        [sys.executable, "-c", script], timeout=1.0, stderr_path=sink,
        env=dict(os.environ, PYTHONIOENCODING="utf-8"),
    )
    text = sink.read_text(encoding="utf-8")
    assert result.returncode == 124
    assert result.stdout == "out"
    assert text.startswith("partial — line\n")
    assert "[TIMEOUT] killed process group" in text
    assert result.stderr == text


@pytest.mark.parametrize(("mode", "stream"), [
    ("group", "stdout"), ("group", "stderr"),
    ("tree", "stdout"), ("tree", "stderr"),
    ("group-file", "stdout"),
])
@pytest.mark.parametrize("signum", [signal.SIGINT, signal.SIGTERM])
@pytest.mark.parametrize("repeat_signal", [False, True], ids=["first-signal", "second-signal"])
def test_signal_after_real_pipe_read_retains_consumed_chunk(
    tmp_path, mode, stream, signum, repeat_signal,
):
    """Force a signal at the exact byte-consumption boundary, not by racing."""
    import json

    ready = tmp_path / "read-descendant.ready"
    evidence = tmp_path / "tree-evidence"
    stderr_file = tmp_path / "child.stderr"
    descendant = textwrap.dedent(f"""
        import signal
        import time
        from pathlib import Path

        def terminate(signum, frame):
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            print("READ_DESCENDANT_TERMINATED", flush=True)
            raise SystemExit(0)

        signal.signal(signal.SIGTERM, terminate)
        Path({str(ready)!r}).touch()
        time.sleep(8)
        raise SystemExit(73)
    """)
    child = tmp_path / "read-child.py"
    child.write_text(textwrap.dedent(f"""
        import os
        import signal
        import subprocess
        import sys
        import time
        from pathlib import Path

        descendant = subprocess.Popen([sys.executable, "-c", {descendant!r}],
                                       start_new_session={mode == "tree"!r})

        def terminate(signum, frame):
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            status = descendant.wait(timeout=2)
            print("READ_DESCENDANT_REAPED:" + str(status), flush=True)
            raise SystemExit(0)

        signal.signal(signal.SIGTERM, terminate)
        deadline = time.monotonic() + 5
        while not Path({str(ready)!r}).exists():
            if time.monotonic() >= deadline:
                descendant.kill()
                descendant.wait()
                raise SystemExit(74)
            time.sleep(0.01)
        messages = [(1, {_STDOUT.encode("utf-8")!r}), (2, {_STDERR.encode("utf-8")!r})]
        # The other stream has already been written when the signal read occurs.
        if {stream == "stdout"!r}:
            messages.reverse()
        for fd, data in messages:
            assert os.write(fd, data) == len(data)
        time.sleep(8)
        raise SystemExit(75)
    """), encoding="utf-8")
    marker = (_STDOUT if stream == "stdout" else _STDERR).encode("utf-8")
    runner = textwrap.dedent(f"""
        import os
        import signal
        import sys
        from pathlib import Path
        sys.path.insert(0, {str(_ROOT)!r})
        from tests.python.process_timeout import (
            run_process_group_timeout, run_process_tree_timeout,
        )

        def previous_handler(signum, frame):
            raise AssertionError("previous handler called inside helper")

        for signum in (signal.SIGINT, signal.SIGTERM):
            signal.signal(signum, previous_handler)

        original_read = os.read
        first = second = False

        def read_then_signal(fd, size):
            global first, second
            data = original_read(fd, size)
            if not first and {marker!r} in data:
                first = True
                print("SIGNAL_AFTER_CONSUMED_READ", file=sys.stderr, flush=True)
                os.kill(os.getpid(), {int(signum)})
            elif {repeat_signal!r} and first and not second and b"READ_DESCENDANT_TERMINATED" in data:
                second = True
                print("SECOND_SIGNAL_DURING_CLEANUP", file=sys.stderr, flush=True)
                os.kill(os.getpid(), {int(signal.SIGINT if signum == signal.SIGTERM else signal.SIGTERM)})
            return data

        # No fabricated bytes or simulated exception: signal only after the
        # kernel has returned the known bytes on the real captured pipe.
        os.read = read_then_signal
        try:
            command = [sys.executable, {str(child)!r}]
            if {mode == "tree"!r}:
                run_process_tree_timeout(command, timeout=10, evidence=Path({str(evidence)!r}))
            else:
                run_process_group_timeout(
                    command, timeout=10,
                    stderr_path=Path({str(stderr_file)!r}) if {mode == "group-file"!r} else None,
                )
        finally:
            os.read = original_read
            assert signal.getsignal(signal.SIGINT) is previous_handler
            assert signal.getsignal(signal.SIGTERM) is previous_handler
            print("HANDLERS_RESTORED", file=sys.stderr, flush=True)
        raise AssertionError("interruption returned normally")
    """)
    result = subprocess.run(
        [sys.executable, "-c", runner],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15,
    )
    if signum == signal.SIGINT:
        assert result.returncode in (-signal.SIGINT, 128 + signal.SIGINT), result.stderr
        assert "KeyboardInterrupt" in result.stderr
    else:
        assert result.returncode == 128 + signal.SIGTERM, result.stderr
    assert result.stderr.count("SIGNAL_AFTER_CONSUMED_READ\n") == 1
    assert result.stderr.count("SECOND_SIGNAL_DURING_CLEANUP\n") == int(repeat_signal)
    assert result.stderr.count("HANDLERS_RESTORED\n") == 1
    if mode == "tree":
        stdout = (evidence / "stdout.log").read_text(encoding="utf-8")
        stderr = (evidence / "stderr.log").read_text(encoding="utf-8")
        receipt = json.loads((evidence / "result.json").read_text(encoding="utf-8"))
        assert receipt["status"] == "FAILED"
        assert receipt["error"].startswith("KeyboardInterrupt:" if signum == signal.SIGINT else "SystemExit:")
        assert receipt["cleanup_errors"] == []
        assert receipt["captured_bytes"] == {
            "stdout": len(stdout.encode("utf-8")), "stderr": len(stderr.encode("utf-8")),
        }
    else:
        assert result.stderr.count("[INTERRUPT] killed process group") == 1
        stdout = result.stdout
        stderr = (stderr_file.read_text(encoding="utf-8")
                  if mode == "group-file" else result.stderr)
    assert stdout.count(_STDOUT) == 1
    assert stderr.count(_STDERR) == 1
    assert stdout.count("READ_DESCENDANT_TERMINATED\n") == 1
    assert stdout.count("READ_DESCENDANT_REAPED:0\n") == 1



@pytest.mark.parametrize("returncode", [0, 7])
@pytest.mark.parametrize("redirect", [False, True], ids=["both-pipes", "stderr-file"])
def test_group_capture_multichunk_text_matches_subprocess(tmp_path, returncode, redirect):
    # Cross the internal read size and split UTF-8 and CRLF across writes.
    # Both streams contain invalid UTF-8; the helper must preserve replace
    # and universal-newline semantics rather than independently decode chunks.
    script = textwrap.dedent("""
        import os, sys
        for fd in (1, 2):
            for data in (
                b"x" * 32767 + b"\\xc3", b"\\xa9\\r", b"\\n",
                b"\\xff\\r", b"y" * 100_000,
            ):
                while data:
                    data = data[os.write(fd, data):]
        sys.exit(int(sys.argv[1]))
    """)
    command = [sys.executable, "-c", script, str(returncode)]
    reference = subprocess.run(
        command, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=10,
    )
    actual = process_timeout.run_process_group_timeout(
        command, timeout=10, stderr_path=tmp_path / "stderr" if redirect else None,
    )
    assert (actual.args, actual.returncode, actual.stdout, actual.stderr) == (
        reference.args, returncode, reference.stdout, reference.stderr,
    )
    assert actual.stdout == actual.stderr == "x" * 32767 + "é\n�\n" + "y" * 100_000


def test_group_capture_sigkill_keeps_output_after_pipes_close():
    # The direct child closes both output pipes but remains alive and ignores
    # TERM. Waiting for its exit must respect the same original deadline, and
    # the TERM-to-KILL escalation has the existing two-second budget.
    import time

    script = textwrap.dedent("""
        import os, signal, time
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        os.write(1, b"before-close-out")
        os.write(2, b"before-close-err")
        os.close(1)
        os.close(2)
        time.sleep(8)
    """)
    started = time.monotonic()
    result = process_timeout.run_process_group_timeout(
        [sys.executable, "-c", script], timeout=1,
    )
    assert time.monotonic() - started < 6
    assert result.returncode == 124
    assert result.stdout == "before-close-out"
    assert result.stderr.startswith("before-close-err\n[TIMEOUT] killed process group")
    assert result.stderr.endswith("after 1.0s\n")
