"""Host process-pool implementations, excluded from native import closure.

The public module supplies its current dependency objects and follow-up helper
at each call so its existing host monkeypatch seams remain usable. No import
back into that module is needed.
"""


# A fresh Stage1 controller is the sole sidecar writer. The exclusive first
# open also refuses a stale file or an unexpected second controller.
_ADMISSION_LOG_OWNERS = {}


def append_stage1_admission(path, line, *, os):
    owner = os.getpid()
    identity = _ADMISSION_LOG_OWNERS.get(path)
    if identity is not None and identity[0] != owner:
        raise RuntimeError("Stage1 admission log owner changed")
    if identity is not None:
        current = os.stat(path, follow_symlinks=False)
        if (current.st_dev, current.st_ino) != identity[1:3]:
            raise RuntimeError("Stage1 admission log changed")
    with open(path, "x" if identity is None else "a", encoding="utf-8", newline="\n") as stream:
        current = os.fstat(stream.fileno())
        if identity is not None and (current.st_dev, current.st_ino) != identity[1:3]:
            raise RuntimeError("Stage1 admission log changed")
        sequence = 0 if identity is None else identity[3]
        stream.write(line.rstrip("\n") + " owner_pid=" + str(owner)
                     + " record_seq=" + str(sequence) + "\n")
    _ADMISSION_LOG_OWNERS[path] = (owner, current.st_dev, current.st_ino, sequence + 1)


def start_worker(argv, env, *, subprocess, sys):
    """Start one worker in its own process group."""
    from pcc.frontends.python.worker_process_fork_server import compiler_environment, fork_worker

    worker = None if sys.platform == "win32" else fork_worker(argv, env)
    if worker is not None:
        return worker
    if list(argv[1:3]) == ["-m", "pcc"]:
        env = compiler_environment(env)
    if sys.platform == "win32":
        return subprocess.Popen(argv, env=env, creationflags=512)
    return subprocess.Popen(argv, env=env, process_group=0)


def _signal_group(process, number, *, os, subprocess, sys):
    process.poll()
    try:
        if sys.platform == "win32":
            if process.returncode is None:
                process.kill() if number == 9 else process.terminate()
        else:
            os.killpg(process.pid, number)
    except ProcessLookupError:
        pass
    except PermissionError:
        # Darwin reports EPERM for a group containing only zombies. The
        # leader has ended then: reap it, or wait for its server to report
        # it, before treating the group as a live worker we could not stop.
        if process.poll() is None:
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                pass
        if process.returncode is None:
            raise


def _wait_for_exit(active, *, sys, time):
    """Give the workers 10 ms, or less when one of them says that it ends."""
    if sys.platform != "win32":
        from pcc.frontends.python.worker_process_fork_server import wait_for_exit

        if wait_for_exit([process for _index, process in active], 0.01):
            return
    time.sleep(0.01)


def host_pool(specs, width, *, os, subprocess, sys, time, finished=None):
    """CPython's standard process API implements the host platform boundary.

    ``finished(index)`` hears of each worker that ended well."""
    active = []
    next_index = 0

    try:
        while next_index < len(specs) or active:
            pending = []
            for index, process in active:
                result = process.poll()
                if result is None:
                    pending.append((index, process))
                else:
                    _signal_group(process, 9, os=os, subprocess=subprocess, sys=sys)
                    if result:
                        return ((index + 1) << 32) | (result & 4294967295)
                    if finished is not None:
                        finished(index)
            active = pending
            while next_index < len(specs) and len(active) < width:
                argv, env_vector = specs[next_index]
                env = dict(item.split("=", 1) for item in env_vector)
                try:
                    process = start_worker(argv, env, subprocess=subprocess, sys=sys)
                except OSError:
                    return ((next_index + 1) << 32) | 127
                active.append((next_index, process))
                next_index += 1
            if active:
                _wait_for_exit(active, sys=sys, time=time)
    finally:
        if active:
            for _index, process in active:
                _signal_group(process, 15, os=os, subprocess=subprocess, sys=sys)
            time.sleep(0.2)
            for _index, process in active:
                _signal_group(process, 9, os=os, subprocess=subprocess, sys=sys)
                process.wait(timeout=2)
    return 0


def host_weighted_pool(
    specs, reservations, width, budget, *, os, subprocess, sys, time,
):
    active = []
    pending = list(range(len(specs)))
    available = budget

    try:
        while pending or active:
            survivors = []
            for index, process in active:
                result = process.poll()
                if result is None:
                    survivors.append((index, process))
                    continue
                _signal_group(process, 9, os=os, subprocess=subprocess, sys=sys)
                available += reservations[index]
                if result:
                    return ((index + 1) << 32) | (result & 4294967295)
            active = survivors
            while pending and len(active) < width:
                selected = next(
                    (index for index in pending
                     if reservations[index] <= available or not active),
                    None,
                )
                if selected is None:
                    break
                pending.remove(selected)
                argv, env_vector = specs[selected]
                env = dict(item.split("=", 1) for item in env_vector)
                try:
                    process = start_worker(argv, env, subprocess=subprocess, sys=sys)
                except OSError:
                    return ((selected + 1) << 32) | 127
                active.append((selected, process))
                available -= reservations[selected]
            if active:
                _wait_for_exit(active, sys=sys, time=time)
    finally:
        for _index, process in active:
            _signal_group(process, 15, os=os, subprocess=subprocess, sys=sys)
        if active:
            time.sleep(0.2)
        for _index, process in active:
            _signal_group(process, 9, os=os, subprocess=subprocess, sys=sys)
            process.wait(timeout=2)
    return 0


def host_chained_pool(
    specs, reservations, followups, followup_paths, floor, width, budget, *,
    os, subprocess, sys, time, followup_reservation,
):
    count = len(specs)
    weights = list(reservations) + [0] * count
    ready = list(range(count))
    followup_ready = []
    active = []
    available = budget
    completed = 0

    try:
        while completed < 2 * count:
            survivors = []
            for index, process in active:
                result = process.poll()
                if result is None:
                    survivors.append((index, process))
                    continue
                _signal_group(process, 9, os=os, subprocess=subprocess, sys=sys)
                available += weights[index]
                completed += 1
                if result:
                    return ((index + 1) << 32) | (result & 4294967295)
                if index < count:
                    try:
                        weights[count + index] = followup_reservation(
                            followup_paths[index], floor,
                        )
                    except OSError:
                        return ((count + index + 1) << 32) | 127
                    followup_ready.append(count + index)
            active = survivors
            while len(active) < width:
                # Same order as the native pool: the next fitting primary,
                # then the lowest-index ready follow-up that fits.
                selected = next(
                    (index for index in ready
                     if weights[index] <= available or not active),
                    None,
                )
                if selected is None:
                    selected = next(
                        (index for index in sorted(followup_ready)
                         if weights[index] <= available or not active),
                        None,
                    )
                if selected is None:
                    break
                if selected < count:
                    ready.remove(selected)
                else:
                    followup_ready.remove(selected)
                spec = specs[selected] if selected < count else followups[selected - count]
                argv, env_vector = spec
                env = dict(item.split("=", 1) for item in env_vector)
                try:
                    process = start_worker(argv, env, subprocess=subprocess, sys=sys)
                except OSError:
                    return ((selected + 1) << 32) | 127
                active.append((selected, process))
                available -= weights[selected]
            if active:
                _wait_for_exit(active, sys=sys, time=time)
    finally:
        for _index, process in active:
            _signal_group(process, 15, os=os, subprocess=subprocess, sys=sys)
        if active:
            time.sleep(0.2)
        for _index, process in active:
            _signal_group(process, 9, os=os, subprocess=subprocess, sys=sys)
            process.wait(timeout=2)
    return 0
