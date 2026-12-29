"""Small host processes exercise package capture and separate-session cleanup."""

from __future__ import annotations

import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import textwrap
import time

import pytest

from scripts import run_process_tree_sample as sampler
from tests.python import process_timeout


pytestmark = [
    pytest.mark.pcc_gate(probe=lambda: os.name == "posix"),
    pytest.mark.xdist_group("package-process-timeout"),
]


def _handlers():
    return {sig: signal.getsignal(sig) for sig in (signal.SIGINT, signal.SIGTERM)}


def test_package_process_capture_preserves_success_and_nonzero(tmp_path):
    before = _handlers()
    for returncode in (0, 7):
        evidence = tmp_path / str(returncode)
        command = [
            sys.executable, "-c",
            "import os, sys; print(os.getcwd()); print(os.environ['PACKAGE_TOKEN']); "
            "print(sys.argv[1]); print('stderr marker', file=sys.stderr); "
            "sys.exit(int(sys.argv[2]))",
            "literal argument with spaces", str(returncode),
        ]
        environment = dict(os.environ, PACKAGE_TOKEN="unchanged environment")
        result = process_timeout.run_process_tree_timeout(
            command, evidence=evidence, timeout=3, cwd=tmp_path, env=environment,
        )
        assert result.args == command
        assert result.returncode == returncode
        assert result.stdout.splitlines() == [
            str(tmp_path), "unchanged environment", "literal argument with spaces",
        ]
        assert result.stderr == "stderr marker\n"
        assert (evidence / "stdout.log").read_text() == result.stdout
        assert (evidence / "stderr.log").read_text() == result.stderr
        receipt = json.loads((evidence / "result.json").read_text())
        assert receipt["returncode"] == returncode
        assert receipt["cleanup_errors"] == []
    assert _handlers() == before


def test_package_process_timeout_cleans_separate_session_and_retains_output(tmp_path):
    before = _handlers()
    descendant = textwrap.dedent("""
        import json, os, signal, sys, time
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        print('descendant stdout', flush=True)
        print('descendant stderr', file=sys.stderr, flush=True)
        with open(sys.argv[1], 'w') as stream:
            json.dump({'pid': os.getpid(), 'pgid': os.getpgrp()}, stream)
        time.sleep(10)
    """)
    command = [sys.executable, "-c", textwrap.dedent(f"""
        import json, os, subprocess, sys, time
        child = subprocess.Popen(
            [sys.executable, '-c', {descendant!r}, sys.argv[1]],
            start_new_session=True,
        )
        print('parent stdout', flush=True)
        print('parent stderr', file=sys.stderr, flush=True)
        with open(sys.argv[2], 'w') as stream:
            json.dump({{'pid': os.getpid(), 'pgid': os.getpgrp()}}, stream)
        child.wait()
    """), str(tmp_path / "descendant.json"), str(tmp_path / "parent.json")]
    evidence = tmp_path / "timeout"
    started = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired) as raised:
        process_timeout.run_process_tree_timeout(
            command, evidence=evidence, timeout=1, check=True,
        )
    assert time.monotonic() - started < 6
    assert raised.value.cmd == command
    assert raised.value.timeout == 1
    assert b"parent stdout\n" in raised.value.output
    assert b"descendant stdout\n" in raised.value.output
    assert b"parent stderr\n" in raised.value.stderr
    assert b"descendant stderr\n" in raised.value.stderr
    assert (evidence / "stdout.log").read_bytes() == raised.value.output
    assert (evidence / "stderr.log").read_bytes() == raised.value.stderr
    parent = json.loads((tmp_path / "parent.json").read_text())
    child = json.loads((tmp_path / "descendant.json").read_text())
    assert parent["pgid"] != child["pgid"] == child["pid"]
    # The helper must stop both processes before returning. An orphan may
    # remain a zombie until the OS reaps it; that is no longer a live worker.
    for pid in (parent["pid"], child["pid"]):
        if sampler._process_identity(pid) is not None:
            states = sampler._termination_process_states(0.25)
            assert states is not None
            assert pid not in states or states[pid].startswith("Z")
    receipt = json.loads((evidence / "result.json").read_text())
    assert receipt["status"] == "TIMEOUT"
    assert receipt["timeout_s"] == 1
    assert receipt["cleanup_errors"] == []
    assert _handlers() == before


@pytest.mark.parametrize("stream", ["stdout", "stderr"])
def test_package_process_output_limit_is_bounded_and_fails(tmp_path, stream):
    evidence = tmp_path / "overflow"
    descriptor = 1 if stream == "stdout" else 2
    with pytest.raises(RuntimeError, match="exceeded 4096 captured bytes"):
        process_timeout.run_process_tree_timeout(
            [sys.executable, "-c", f"import os, time; os.write({descriptor}, b'x' * 131072); time.sleep(10)"],
            evidence=evidence, timeout=3, max_output_bytes=4096,
        )
    assert (evidence / (stream + ".log")).stat().st_size == 4096
    receipt = json.loads((evidence / "result.json").read_text())
    assert receipt["status"] == "FAILED"
    assert receipt["max_output_bytes_per_stream"] == 4096
    assert all(size <= 4096 for size in receipt["captured_bytes"].values())


@pytest.mark.parametrize("error", [RuntimeError("original failure"), KeyboardInterrupt()])
def test_package_process_cleanup_error_does_not_mask_original(tmp_path, monkeypatch, error):
    before = _handlers()
    observe = sampler._owned_process_pids
    terminate = sampler._terminate_owned_processes
    injected = False

    def observe_once(*args):
        nonlocal injected
        if not injected:
            injected = True
            raise error
        return observe(*args)

    def terminate_then_fail(*args):
        terminate(*args)
        raise RuntimeError("cleanup reporting failed")

    monkeypatch.setattr(sampler, "_owned_process_pids", observe_once)
    monkeypatch.setattr(sampler, "_terminate_owned_processes", terminate_then_fail)
    evidence = tmp_path / "original-error"
    with pytest.raises(type(error)) as raised:
        process_timeout.run_process_tree_timeout(
            [sys.executable, "-c", "import time; time.sleep(10)"],
            evidence=evidence, timeout=3,
        )
    assert raised.value is error
    receipt = json.loads((evidence / "result.json").read_text())
    assert receipt["status"] == "FAILED"
    assert receipt["cleanup_errors"] == ["RuntimeError: cleanup reporting failed"]
    assert _handlers() == before


def test_package_process_check_preserves_called_process_error(tmp_path):
    with pytest.raises(subprocess.CalledProcessError) as raised:
        process_timeout.run_process_tree_timeout(
            [sys.executable, "-c", "import sys; print('bad plan'); print('failure detail', file=sys.stderr); sys.exit(9)"],
            evidence=tmp_path / "nonzero", timeout=3, check=True,
        )
    assert raised.value.returncode == 9
    assert raised.value.stdout == "bad plan\n"
    assert raised.value.stderr == "failure detail\n"


def _fake_tree_process(monkeypatch):
    """Real capture pipes, no child and no real PID/signal targets."""
    class Process:
        pid = 424242
        returncode = None

        def __init__(self):
            self.writers = []
            for name in ("stdout", "stderr"):
                reader, writer = os.pipe()
                setattr(self, name, os.fdopen(reader, "rb"))
                self.writers.append(writer)

        def poll(self):
            return self.returncode

    process = Process()

    def terminate(*_args):
        for writer in process.writers:
            os.close(writer)
        process.writers.clear()
        process.returncode = -signal.SIGTERM

    monkeypatch.setattr(process_timeout.subprocess, "Popen", lambda *args, **kwargs: process)
    monkeypatch.setattr(sampler, "_process_identity", lambda _pid: sampler._ProcessIdentity(424242, 0, (1, 0)))
    monkeypatch.setattr(sampler, "_termination_process_states", lambda _timeout: {})
    monkeypatch.setattr(sampler, "_owned_process_pids", lambda *_args: set())
    monkeypatch.setattr(sampler, "_terminate_owned_processes", terminate)
    return process


def test_package_deadline_expiring_during_telemetry_is_timeout(tmp_path, monkeypatch):
    _fake_tree_process(monkeypatch)
    clock = [10.0]
    observations = []

    def observe(timeout):
        observations.append(timeout)
        if len(observations) == 1:
            clock[0] += timeout
            return None
        return {}

    monkeypatch.setattr(sampler, "_termination_process_states", observe)
    with monkeypatch.context() as timing:
        timing.setattr(time, "monotonic", lambda: clock[0])
        with pytest.raises(subprocess.TimeoutExpired) as raised:
            process_timeout.run_process_tree_timeout(
                ["fake-owned-child"], evidence=tmp_path / "deadline", timeout=0.125,
            )
    assert observations[0] == 0.125
    assert raised.value.timeout == 0.125
    assert raised.value.output == raised.value.stderr == b""


def test_a_command_may_end_before_its_first_reading(tmp_path, monkeypatch):
    read = sampler._process_identity
    waited = []

    def read_late(pid):
        if not waited:
            waited.append(os.waitid(os.P_PID, pid, os.WEXITED | os.WNOWAIT))
        return read(pid)

    monkeypatch.setattr(sampler, "_process_identity", read_late)
    result = process_timeout.run_process_tree_timeout(
        [sys.executable, "-c", "print('done'); raise SystemExit(7)"], evidence=tmp_path / "short", timeout=30)
    assert waited and (result.returncode, result.stdout) == (7, "done\n")


@pytest.mark.parametrize("missed, fails", [(3, False), (1000, True)])
def test_only_a_lasting_loss_of_process_readings_fails(tmp_path, monkeypatch, missed, fails):
    process = _fake_tree_process(monkeypatch)
    clock = [10.0]
    readings = []

    def observe(timeout):
        readings.append(timeout)
        clock[0] += timeout
        if len(readings) <= missed:
            return None
        process.returncode = 0
        for writer in process.writers:
            os.close(writer)
        process.writers.clear()
        return {}

    monkeypatch.setattr(sampler, "_termination_process_states", observe)
    with monkeypatch.context() as timing:
        timing.setattr(time, "monotonic", lambda: clock[0])
        run = lambda: process_timeout.run_process_tree_timeout(
            ["fake-owned-child"], evidence=tmp_path / "readings", timeout=60)
        if fails:
            with pytest.raises(RuntimeError, match="cannot observe the owned package process tree"):
                run()
            # The cleanup takes one more reading.
            assert len(readings) == process_timeout._UNOBSERVED_SECONDS / 0.25 + 1
        else:
            assert run().returncode == 0
            assert len(readings) == missed + 2


@pytest.mark.parametrize("kind", ["pipe", "log"])
@pytest.mark.parametrize("error", [
    subprocess.TimeoutExpired(["fake-owned-child"], 3), KeyboardInterrupt(), SystemExit(143),
])
def test_package_teardown_errors_preserve_original_and_attempt_both_streams(
    tmp_path, monkeypatch, kind, error,
):
    process = _fake_tree_process(monkeypatch)
    closed = []
    before = _handlers()

    class BrokenClose:
        def __init__(self, wrapped, name):
            self.wrapped = wrapped
            self.name = name

        def __getattr__(self, name):
            return getattr(self.wrapped, name)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            self.close()

        def close(self):
            self.wrapped.close()
            closed.append(self.name)
            raise OSError(f"{self.name} close failed")

    if kind == "pipe":
        for name in ("stdout", "stderr"):
            setattr(process, name, BrokenClose(getattr(process, name), name))
    else:
        original_open = Path.open

        def open_log(path, *args, **kwargs):
            stream = original_open(path, *args, **kwargs)
            return BrokenClose(stream, path.stem) if path.suffix == ".log" else stream

        monkeypatch.setattr(Path, "open", open_log)

    first = True

    def observe(*_args):
        nonlocal first
        if first:
            first = False
            raise error
        return set()

    monkeypatch.setattr(sampler, "_owned_process_pids", observe)
    evidence = tmp_path / "teardown"
    with pytest.raises(type(error)) as raised:
        process_timeout.run_process_tree_timeout(
            ["fake-owned-child"], evidence=evidence, timeout=3,
        )
    assert raised.value is error
    assert sorted(closed) == ["stderr", "stdout"]
    assert _handlers() == before
    receipt = json.loads((evidence / "result.json").read_text())
    assert receipt["cleanup_errors"]
    assert receipt["error"].startswith(type(error).__name__ + ":")


@pytest.mark.parametrize("launcher", ("route", "route-thread", "functools", "argparse"))
def test_compiler_deadline_stops_detached_worker_and_keeps_causal_output(
    launcher, tmp_path, monkeypatch,
):
    from tests import pcc1_route as route
    from tests.python import test_native_functools_partial, test_py_stdlib_argparse

    child_path = tmp_path / "child.py"
    parent_path = tmp_path / "uv"
    identity_path = tmp_path / "child.json"
    child_out = b"child stdout: caf\xc3\xa9\r\n"
    child_err = b"child stderr\r\xff\n"
    parent_out, parent_err = b"parent stdout\r\n", b"parent stderr\r"
    child_path.write_text(textwrap.dedent(f"""\
        import json, os, signal, sys, time
        sys.path.insert(0, {str(Path(__file__).resolve().parents[2])!r})
        from scripts import run_process_tree_sample as sampler
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        birth = sampler._process_identity(os.getpid())
        with open({str(identity_path) + ".tmp"!r}, 'w') as stream:
            json.dump([os.getpid(), os.getsid(0), birth.start_time], stream)
        os.replace({str(identity_path) + ".tmp"!r}, {str(identity_path)!r})
        sys.stdout.buffer.write({child_out!r})
        sys.stdout.buffer.flush()
        sys.stderr.buffer.write({child_err!r})
        sys.stderr.buffer.flush()
        time.sleep(60)
    """))
    parent_path.write_text(f"#!{sys.executable}\n" + textwrap.dedent(f"""\
        import subprocess, sys, time
        subprocess.Popen([sys.executable, {str(child_path)!r}], start_new_session=True)
        sys.stdout.buffer.write({parent_out!r})
        sys.stdout.buffer.flush()
        sys.stderr.buffer.write({parent_err!r})
        sys.stderr.buffer.flush()
        time.sleep(60)
    """))
    parent_path.chmod(0o755)
    real_runner = process_timeout.run_process_tree_timeout
    deadline = 1.0
    before = _handlers()

    def short_test_timeout(command, **kwargs):
        # The production command, timeout, and capture contract must not
        # change. Only this controlled fixture shortens the deadline.
        assert kwargs["timeout"] == {"functools": 300, "argparse": 420}[launcher]
        assert command[:6] == ["uv", "run", "pcc", "--backend", "self", "--ir-scaffold=on"]
        assert kwargs["kernel_states"] and kwargs["evidence"] is None
        return real_runner(command, **{**kwargs, "timeout": deadline})

    if launcher.startswith("route"):
        # The real compiler seam must not start ps or any other external
        # command to observe descendants, even during timeout cleanup.
        def forbidden(*_args, **_kwargs):
            pytest.fail("routed compiler cleanup ran an external process")

        monkeypatch.setattr(subprocess, "Popen", forbidden)
        def route_invoke():
            return route._run_compiler(
                [sys.executable, str(parent_path)], env=dict(os.environ), timeout=deadline,
            )

        def invoke():
            if launcher == "route-thread":
                from concurrent.futures import ThreadPoolExecutor

                with ThreadPoolExecutor(max_workers=1) as worker:
                    return worker.submit(route_invoke).result(6)
            return route_invoke()
    else:
        module = (test_native_functools_partial if launcher == "functools"
                  else test_py_stdlib_argparse)
        monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ.get("PATH", ""))
        monkeypatch.setattr(module, "run_process_tree_timeout", short_test_timeout)
        invoke = lambda: module._run_pcc_program(tmp_path, "pass\n")

    started = time.monotonic()
    try:
        with pytest.raises(subprocess.TimeoutExpired) as raised:
            invoke()
        assert raised.value.timeout == deadline
        assert time.monotonic() - started < 6
        assert parent_out in raised.value.output
        assert child_out in raised.value.output
        assert parent_err in raised.value.stderr
        assert child_err in raised.value.stderr
        pid, session, start_time = json.loads(identity_path.read_text())
        assert pid == session
        current = sampler._process_identity(pid)
        states = sampler._kernel_process_states(0.25)
        assert states is not None
        assert (current is None or current.start_time != tuple(start_time)
                or pid not in states or states[pid].startswith("Z"))
        assert _handlers() == before
        assert not getattr(raised.value, "__notes__", [])
    finally:
        # A regression must not leave this test's detached child alive.
        if identity_path.exists():
            pid, session, start_time = json.loads(identity_path.read_text())
            birth = sampler._process_identity(pid)
            if (birth is not None and birth.session_id == session == pid
                    and birth.start_time == tuple(start_time)):
                sampler._signal_owned_pid(pid, birth, signal.SIGKILL)


@pytest.mark.parametrize("returncode", (0, 7))
@pytest.mark.parametrize("background", (False, True))
def test_routed_compiler_tree_capture_preserves_normal_exit_without_external_tools(
    returncode, background, monkeypatch,
):
    from tests import pcc1_route as route

    def forbidden(*_args, **_kwargs):
        pytest.fail("routed compiler telemetry ran an external process")

    raw_stdout = b"out: caf\xc3\xa9\r\nsecond\rthird\n"
    raw_stderr = b"diagnostic: \xe2\x80\x94\r\nsecond\rthird\n"
    command = [
        sys.executable, "-c",
        "import sys;sys.stdout.buffer.write(" + repr(raw_stdout)
        + ");sys.stderr.buffer.write(" + repr(raw_stderr) + ");sys.exit(" + str(returncode) + ")",
    ]
    reference = subprocess.run(command, text=True, capture_output=True, timeout=2)
    assert (reference.returncode, reference.stdout, reference.stderr) == (
        returncode, "out: café\nsecond\nthird\n", "diagnostic: —\nsecond\nthird\n",
    )
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    if background:
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=1) as worker:
            result = worker.submit(route._run_compiler, command, env=dict(os.environ), timeout=2).result(4)
    else:
        result = route._run_compiler(command, env=dict(os.environ), timeout=2)
    assert result.args == command
    assert (result.returncode, result.stdout, result.stderr) == (
        reference.returncode, reference.stdout, reference.stderr,
    )


@pytest.mark.parametrize("launcher", ("functools", "argparse"))
@pytest.mark.parametrize("returncode", (0, 7))
def test_uv_compiler_wrappers_preserve_subprocess_text_capture(
    launcher, returncode, tmp_path, monkeypatch,
):
    from tests.python import test_native_functools_partial, test_py_stdlib_argparse

    raw_out = b"compiler: caf\xc3\xa9\r\nsecond\rthird\n"
    raw_err = b"diagnostic: \xe2\x80\x94\r\nsecond\rthird\n"
    uv_path = tmp_path / "uv"
    app_source = f'#!{sys.executable}\nprint("compiled app")\n'
    uv_path.write_text(f"#!{sys.executable}\n" + textwrap.dedent(f"""\
        import sys
        from pathlib import Path
        output = Path(sys.argv[sys.argv.index('-o') + 1])
        output.write_text({app_source!r})
        output.chmod(0o755)
        sys.stdout.buffer.write({raw_out!r})
        sys.stderr.buffer.write({raw_err!r})
        sys.exit({returncode})
    """))
    uv_path.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ.get("PATH", ""))
    original = process_timeout.run_process_tree_timeout
    module = (test_native_functools_partial if launcher == "functools"
              else test_py_stdlib_argparse)
    observed = []

    def record(command, **kwargs):
        result = original(command, **kwargs)
        assert kwargs["timeout"] == {"functools": 300, "argparse": 420}[launcher]
        observed.append((result.returncode, result.stdout, result.stderr))
        return result

    monkeypatch.setattr(module, "run_process_tree_timeout", record)
    if returncode:
        with pytest.raises(AssertionError, match="diagnostic: —"):
            module._run_pcc_program(tmp_path, "pass\n")
    else:
        assert module._run_pcc_program(tmp_path, "pass\n") == "compiled app\n"
    assert observed == [(returncode, "compiler: café\nsecond\nthird\n",
                         "diagnostic: —\nsecond\nthird\n")]


@pytest.mark.parametrize("encoding,errors", (("latin-1", "strict"), ("utf-8", "replace"), ("utf-8", "strict")))
def test_routed_compiler_capture_keeps_popen_encoding_and_error_policy(encoding, errors):
    from tests import pcc1_route as route

    command = [sys.executable, "-c", "import os;os.write(1,b'\\xff\\r\\n')"]
    options = {"encoding": encoding, "errors": errors}
    if encoding == "utf-8" and errors == "strict":
        with pytest.raises(UnicodeDecodeError):
            subprocess.run(command, text=True, capture_output=True, timeout=2, **options)
        with pytest.raises(UnicodeDecodeError):
            route._run_compiler(command, env=dict(os.environ), timeout=2, **options)
    else:
        reference = subprocess.run(command, text=True, capture_output=True, timeout=2, **options)
        result = route._run_compiler(command, env=dict(os.environ), timeout=2, **options)
        assert (result.returncode, result.stdout, result.stderr) == (
            reference.returncode, reference.stdout, reference.stderr,
        )
