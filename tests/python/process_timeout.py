from __future__ import annotations

import os
import selectors
import signal
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path


_REAL_POPEN = subprocess.Popen
# How long the process table may stay unreadable before ownership is lost.
_UNOBSERVED_SECONDS = 5.0


class _CaptureInterrupt:
    """Defer the first OS interruption only while consumed bytes are retained."""

    def __init__(self):
        self.retaining = False
        self.cleaning = False
        self.pending: BaseException | None = None

    def handle(self, signum, _frame):
        if self.cleaning or self.pending is not None:
            return
        self.pending = (KeyboardInterrupt() if signum == signal.SIGINT
                        else SystemExit(128 + signum))
        if not self.retaining:
            raise self.pending

    @contextmanager
    def retain(self):
        self.retaining = True
        try:
            yield
        finally:
            self.retaining = False
        if self.pending is not None and not self.cleaning:
            raise self.pending


class _GroupPipeCapture:
    """Resume POSIX pipe capture after a deadline or an OS interruption.

    Popen.communicate() can lose a chunk if its caller raises a signal
    exception after os.read() consumes the bytes but before it saves them.
    Read the two output pipes ourselves when the main thread installs signal
    handlers. Their data is retained once, before propagating that signal.
    Non-main-thread and simulated processes keep the original communicate().
    """

    def __init__(self, proc: subprocess.Popen[str], interrupt: _CaptureInterrupt):
        self.proc = proc
        self.interrupt = interrupt
        self.chunks = {pipe: [] for pipe in (proc.stdout, proc.stderr)
                       if pipe is not None}

    def communicate(self, timeout=None):
        deadline = None if timeout is None else time.monotonic() + timeout

        def remaining():
            return None if deadline is None else max(0.0, deadline - time.monotonic())

        def expired():
            raise subprocess.TimeoutExpired(
                self.proc.args, timeout,
                output=self._bytes(self.proc.stdout), stderr=self._bytes(self.proc.stderr),
            )

        with selectors.DefaultSelector() as selector:
            for pipe in self.chunks:
                if not pipe.closed:
                    selector.register(pipe, selectors.EVENT_READ)
            while selector.get_map():
                wait = remaining()
                if wait == 0:
                    expired()
                events = selector.select(wait)
                if remaining() == 0:
                    expired()
                for key, _events in events:
                    with self.interrupt.retain():
                        data = os.read(key.fd, 32768)
                        if data:
                            self.chunks[key.fileobj].append(data)
                    if not data:
                        selector.unregister(key.fileobj)
                        key.fileobj.close()
        try:
            self.proc.wait(timeout=remaining())
        except subprocess.TimeoutExpired:
            expired()
        return self._text(self.proc.stdout), self._text(self.proc.stderr)

    def _bytes(self, pipe):
        return None if pipe is None else b"".join(self.chunks[pipe])

    def _text(self, pipe):
        data = self._bytes(pipe)
        if data is None:
            return None
        return data.decode(pipe.encoding, pipe.errors).replace("\r\n", "\n").replace("\r", "\n")


def _kill_process_group(proc: subprocess.Popen[str], sig: int) -> None:
    try:
        os.killpg(proc.pid, sig)
    except ProcessLookupError:
        pass
    except PermissionError:
        # The group leader can be reaped before a later cleanup signal.
        # Treat EPERM as benign only after the owned parent is observably gone;
        # a live process must still surface it.
        if proc.poll() is None:
            raise


def _finish_after_process_group_kill(
    proc: subprocess.Popen[str],
    *,
    cmd: Sequence[str],
    timeout: float,
    reason: str,
    capture: _GroupPipeCapture | None = None,
) -> subprocess.CompletedProcess[str]:
    communicate = proc.communicate if capture is None else capture.communicate
    _kill_process_group(proc, signal.SIGTERM)
    try:
        stdout, stderr = communicate(timeout=2.0)
    except subprocess.TimeoutExpired:
        _kill_process_group(proc, signal.SIGKILL)
        stdout, stderr = communicate()
    stderr = (stderr or "") + (
        f"\n[{reason}] killed process group for {' '.join(cmd)} "
        f"after {timeout:.1f}s\n"
    )
    return subprocess.CompletedProcess(
        list(cmd), 124, stdout=stdout or "", stderr=stderr
    )


def run_process_group_timeout(
    cmd: Sequence[str],
    *,
    env: Mapping[str, str] | None = None,
    timeout: float,
    cwd: str | Path | None = None,
    stderr_path: str | Path | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run a captured command whose process group is killed at the timeout.

    With ``stderr_path`` the child's stderr goes straight into that file while
    it runs, so a caller killed by an outer deadline still leaves the partial
    output on disk. The file then also receives the timeout/interrupt note,
    and the result's ``stderr`` is read back from it.
    """
    if stderr_path is None:
        return _run_process_group(cmd, env=env, timeout=timeout, cwd=cwd,
                                  stderr_sink=subprocess.PIPE)
    path = Path(stderr_path)
    with open(path, "wb") as sink:
        result = _run_process_group(cmd, env=env, timeout=timeout, cwd=cwd,
                                    stderr_sink=sink)
    if result.stderr:
        with open(path, "a", encoding="utf-8") as sink:
            sink.write(result.stderr)
    return subprocess.CompletedProcess(
        result.args, result.returncode, stdout=result.stdout,
        stderr=path.read_text(encoding="utf-8", errors="replace"),
    )


def _run_process_group(
    cmd: Sequence[str],
    *,
    env: Mapping[str, str] | None,
    timeout: float,
    cwd: str | Path | None,
    stderr_sink,
) -> subprocess.CompletedProcess[str]:
    if os.name != "posix":
        return subprocess.run(
            list(cmd),
            stdout=subprocess.PIPE,
            stderr=stderr_sink,
            text=True,
            # Decode child output as UTF-8 explicitly: pcc/clang emit UTF-8
            # diagnostics (em-dashes etc.). Relying on the parent locale makes
            # this crash with UnicodeDecodeError under LC_ALL=C. errors=replace
            # keeps a stray non-UTF-8 byte from masking the real exit status.
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=dict(env) if env is not None else None,
            cwd=str(cwd) if cwd is not None else None,
        )

    proc = subprocess.Popen(
        list(cmd),
        stdout=subprocess.PIPE,
        stderr=stderr_sink,
        text=True,
        # See note above: UTF-8 child output must not be decoded with the
        # parent's (possibly ascii, under LC_ALL=C) locale.
        encoding="utf-8",
        errors="replace",
        env=dict(env) if env is not None else None,
        cwd=str(cwd) if cwd is not None else None,
        start_new_session=True,
    )
    old_handlers: dict[int, object] = {}
    interrupt = _CaptureInterrupt()
    capture = None

    try:
        if threading_is_main_thread():
            if isinstance(proc, _REAL_POPEN):
                capture = _GroupPipeCapture(proc, interrupt)
            for signum in (signal.SIGINT, signal.SIGTERM):
                old_handlers[signum] = signal.getsignal(signum)
                signal.signal(signum, interrupt.handle)
        communicate = proc.communicate if capture is None else capture.communicate
        stdout, stderr = communicate(timeout=timeout)
        return subprocess.CompletedProcess(
            list(cmd), proc.returncode, stdout=stdout, stderr=stderr
        )
    except BaseException as error:
        # One cleanup owner, including when a second signal arrives while
        # retaining the descendant's output. The first failure stays primary.
        interrupt.cleaning = True
        timed_out = isinstance(error, subprocess.TimeoutExpired)
        try:
            result = _finish_after_process_group_kill(
                proc,
                cmd=cmd,
                timeout=timeout,
                reason="TIMEOUT" if timed_out else "INTERRUPT",
                capture=capture,
            )
        except BaseException as cleanup_error:
            # Never claim a completed cleanup when signaling or draining fails.
            # Keep both failures, with the command's original reason primary.
            warning = (
                "Process-group cleanup failed; owned children may still be running: "
                f"{type(cleanup_error).__name__}: {cleanup_error}"
            )
            error.add_note(warning)
            # Integer SystemExit codes suppress traceback/notes. Surface the
            # cleanup warning even when the original failure is that exit.
            try:
                sys.stderr.write(warning + "\n")
                sys.stderr.flush()
            except BaseException:
                pass  # A broken capture sink must not replace either failure.
            raise error from cleanup_error
        if timed_out:
            return result
        # The caller never receives this result. Preserve the drained evidence
        # in its captured streams before propagating the original exception.
        for stream, output in ((sys.stdout, result.stdout), (sys.stderr, result.stderr)):
            try:
                stream.write(output)
                stream.flush()
            except BaseException:
                # A broken capture sink must neither replace the interruption
                # nor prevent the other stream from being published.
                pass
        raise
    finally:
        for signum, old_handler in old_handlers.items():
            signal.signal(signum, old_handler)


def threading_is_main_thread() -> bool:
    try:
        import threading
    except ImportError:  # pragma: no cover
        return False
    return threading.current_thread() is threading.main_thread()


def _launched_identity(process, sampler):
    """The identity of a process that was started in a session of its own."""
    identity = sampler._process_identity(process.pid)
    if identity is None and sys.platform == "darwin":
        # Darwin describes no process that has ended, and a short command can
        # end first. It stays uncollected here, so its number is still its own.
        ended = os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOWAIT | os.WNOHANG)
        if ended is not None:
            return sampler._ProcessIdentity(process.pid, os.getpid(), (0, 0))
    return identity


def run_process_tree_timeout(
    cmd: Sequence[str],
    *,
    evidence: Path | None,
    timeout: float,
    env: Mapping[str, str] | None = None,
    cwd: str | Path | None = None,
    check: bool = False,
    text: bool = True,
    capture_output: bool = True,
    max_output_bytes: int | None = 1024 * 1024,
    started_process=None,
    kernel_states: bool = False,
) -> subprocess.CompletedProcess[str]:
    """Capture a package command without abandoning its POSIX descendants.

    Reuse the sampler's kernel birth identities and bounded TERM/KILL cleanup;
    nested native workers create their own sessions, beyond a root killpg().
    Each stream is retained on disk up to the explicit byte limit. Overflow
    fails instead of returning truncated output as a successful package plan.
    Windows retains subprocess.run's existing behavior; this is a POSIX fix.

    A routed compiler may supply an already-owned, newly session-isolated
    Popen and kernel-only telemetry (its tests forbid external processes).
    With evidence=None and max_output_bytes=None capture has the original
    in-memory subprocess semantics, including TimeoutExpired byte streams.
    """
    if not text or not capture_output:
        raise ValueError("process-tree capture requires text=True, capture_output=True")
    if timeout <= 0 or (max_output_bytes is not None and max_output_bytes <= 0):
        raise ValueError("timeout and output limit must be positive")
    if os.name != "posix":
        if started_process is not None or kernel_states:
            raise ValueError("already-started process-tree capture requires POSIX")
        return subprocess.run(
            list(cmd), check=check, text=True, capture_output=True,
            timeout=timeout, env=env, cwd=cwd,
        )

    import contextlib
    import json

    from scripts import run_process_tree_sample as sampler

    if evidence is not None:
        evidence = Path(evidence)
        evidence.mkdir(parents=True, exist_ok=False)
    streams = ("stdout", "stderr")
    # In-memory compiler callers formerly used subprocess.run(text=True).
    # Keep their process encoding, errors and universal-newline translation;
    # durable package evidence deliberately retains its UTF-8-replace format.
    preserve_text = evidence is None and max_output_bytes is None
    text_decoders = {}
    output_paths = ({name: evidence / (name + ".log") for name in streams}
                    if evidence is not None else {})
    observed = {}
    process = started_process
    read_states = sampler._kernel_process_states if kernel_states else sampler._termination_process_states
    error = None
    cleanup_errors = []
    old_handlers = {}
    outputs = {name: bytearray() for name in streams}
    started = time.monotonic()
    deadline = started + timeout

    interrupt = _CaptureInterrupt()

    try:
        with contextlib.ExitStack() as stack:
            logs = {name: stack.enter_context(path.open("xb")) for name, path in output_paths.items()}
            selector = stack.enter_context(selectors.DefaultSelector())

            def drain(wait):
                # At most one chunk per ready stream: noisy children cannot starve
                # the work deadline or descendant discovery.
                for key, _events in selector.select(wait):
                    with interrupt.retain():
                        chunk = os.read(key.fd, 65536)
                        if chunk:
                            name = key.data
                            retained = (chunk if max_output_bytes is None else
                                        chunk[:max_output_bytes - len(outputs[name])])
                            if name in logs:
                                logs[name].write(retained)
                                logs[name].flush()
                            outputs[name].extend(retained)
                            if len(retained) != len(chunk):
                                raise RuntimeError(f"{name} exceeded {max_output_bytes} captured bytes")
                    if not chunk:
                        selector.unregister(key.fileobj)

            try:
                main_thread = threading_is_main_thread()
                if not main_thread and started_process is None:
                    raise RuntimeError("process-tree timeout must run on the main thread")
                if process is None:
                    process = subprocess.Popen(
                        list(cmd), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                        env=dict(env) if env is not None else None,
                        cwd=str(cwd) if cwd is not None else None,
                        start_new_session=True,
                        text=preserve_text,
                    )
                identity = _launched_identity(process, sampler)
                if identity is None or identity.session_id != process.pid:
                    raise RuntimeError("cannot identify the launched process's owned session")
                observed[process.pid] = identity
                for name in streams:
                    pipe = getattr(process, name)
                    if preserve_text:
                        text_decoders[name] = (pipe.encoding, pipe.errors)
                    os.set_blocking(pipe.fileno(), False)
                    selector.register(pipe, selectors.EVENT_READ, name)
                if main_thread:
                    for signum in (signal.SIGINT, signal.SIGTERM):
                        old_handlers[signum] = signal.getsignal(signum)
                        signal.signal(signum, interrupt.handle)
                seen = time.monotonic()
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise subprocess.TimeoutExpired(list(cmd), timeout)
                    states = read_states(min(0.25, remaining))
                    if states is None:
                        if time.monotonic() >= deadline:
                            raise subprocess.TimeoutExpired(list(cmd), timeout)
                        if time.monotonic() - seen >= _UNOBSERVED_SECONDS:
                            raise RuntimeError("cannot observe the owned package process tree")
                        # A busy machine can miss one reading. Do not poll: that
                        # would reap the root before its descendants are known.
                        drain(0.05)
                        continue
                    seen = time.monotonic()
                    # Discover before poll() reaps the root and before any signal.
                    sampler._owned_process_pids(observed, states)
                    drain(0)
                    if process.poll() is not None:
                        break
                    drain(min(0.05, max(0.0, deadline - time.monotonic())))
            except BaseException as exc:
                error = exc
            finally:
                # Finish the same bounded cleanup even after a second interrupt.
                interrupt.cleaning = True
                for signum in old_handlers:
                    try:
                        signal.signal(signum, signal.SIG_IGN)
                    except BaseException as exc:
                        cleanup_errors.append(f"{type(exc).__name__}: {exc}")
                try:
                    if process is not None:
                        try:
                            if kernel_states:
                                sampler._terminate_owned_processes(process, observed, read_states=read_states)
                            else:
                                sampler._terminate_owned_processes(process, observed)
                            # A final SIGKILL is asynchronous. Verify the
                            # detached workers actually stopped, within the
                            # same bounded 250ms observation budget.
                            verified = False
                            verify_deadline = time.monotonic() + 0.25
                            while True:
                                remaining = verify_deadline - time.monotonic()
                                if remaining <= 0:
                                    break
                                states = read_states(remaining)
                                if states is not None and not any(
                                    not states[pid].startswith("Z")
                                    for pid in sampler._owned_process_pids(observed, states)
                                ):
                                    verified = True
                                    break
                                time.sleep(min(0.01, max(0.0, verify_deadline - time.monotonic())))
                            if not verified:
                                raise RuntimeError("owned package process cleanup is unverified")
                        except BaseException as exc:
                            cleanup_errors.append(f"{type(exc).__name__}: {exc}")
                        drain_deadline = time.monotonic() + 0.25
                        try:
                            while selector.get_map() and time.monotonic() < drain_deadline:
                                drain(min(0.05, max(0.0, drain_deadline - time.monotonic())))
                            if selector.get_map():
                                raise RuntimeError("package output pipes did not reach EOF")
                        except BaseException as exc:
                            cleanup_errors.append(f"{type(exc).__name__}: {exc}")
                        for name in streams:
                            pipe = getattr(process, name)
                            if pipe is not None:
                                try:
                                    pipe.close()
                                except BaseException as exc:
                                    cleanup_errors.append(f"{type(exc).__name__}: {exc}")
                finally:
                    for signum, handler in old_handlers.items():
                        try:
                            signal.signal(signum, handler)
                        except BaseException as exc:
                            cleanup_errors.append(f"{type(exc).__name__}: {exc}")

    except BaseException as exc:
        # A log close/flush failure must not replace the command interruption.
        if error is None:
            error = exc
        else:
            cleanup_errors.append(f"{type(exc).__name__}: {exc}")

    def decoded(name):
        if preserve_text and error is None and not cleanup_errors:
            encoding, errors = text_decoders[name]
            return outputs[name].decode(encoding, errors).replace("\r\n", "\n").replace("\r", "\n")
        return outputs[name].decode("utf-8", "replace")

    # TimeoutExpired retains bytes regardless of text mode, even if output
    # is not valid in the text decoder. Decode strictly only on completion.
    try:
        stdout, stderr = (decoded(name) for name in streams)
    except UnicodeDecodeError as exc:
        if error is None:
            error = exc
        stdout, stderr = (outputs[name].decode("utf-8", "replace") for name in streams)
    if isinstance(error, subprocess.TimeoutExpired):
        # subprocess.run retains byte output on TimeoutExpired even in text mode.
        error.output = bytes(outputs["stdout"])
        error.stderr = bytes(outputs["stderr"])
    if error is None and cleanup_errors:
        error = RuntimeError("; ".join(cleanup_errors))
    if error is None and check and process.returncode:
        error = subprocess.CalledProcessError(process.returncode, list(cmd), stdout, stderr)
    receipt = {
        "command": list(cmd), "cwd": str(Path(cwd or os.getcwd()).resolve()),
        "timeout_s": timeout, "elapsed_s": time.monotonic() - started,
        "returncode": process.returncode if process is not None else None,
        "status": "TIMEOUT" if isinstance(error, subprocess.TimeoutExpired)
        else "FAILED" if error is not None else "COMPLETE",
        "error": type(error).__name__ + ": " + str(error) if error is not None else None,
        "cleanup_errors": cleanup_errors,
        "max_output_bytes_per_stream": max_output_bytes,
        "captured_bytes": {name: len(value) for name, value in outputs.items()},
        "artifacts": {name: str(path) for name, path in output_paths.items()},
    }
    if evidence is not None:
        try:
            (evidence / "result.json").write_text(json.dumps(receipt, indent=2) + "\n")
        except BaseException as exc:
            if error is None:
                error = exc
            else:
                error.add_note(f"Could not save process receipt: {exc}")
    if error is not None:
        if evidence is not None:
            error.add_note(f"Process artifacts: {evidence}; cleanup errors: {cleanup_errors}")
        elif cleanup_errors:
            error.add_note(f"Process cleanup errors: {cleanup_errors}")
        raise error
    return subprocess.CompletedProcess(list(cmd), process.returncode, stdout, stderr)
