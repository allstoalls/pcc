"""Workers of a native compiler that are copies of one prepared process.

A native compiler runs its own program once for every module, and each of
these processes started the runtime and ran the first lines of the compiler's
modules again before it read its work. A command that will compile makes a
*template* first: a copy of itself, from before it has read any of the
program. With the first worker the template imports what workers use, and it
then copies itself for each of them, so that a worker begins with the state
that a new process has after its imports.

The copy is a child of the command and not of the template
(``pcc_posix_fork_beside``), in a process group of its own: the command waits
for it, measures it and stops it as it does every worker. The template ends
with the command. A request it cannot answer starts a new process, and so
does a worker that needs another environment than the command began with. The
memory guard of a bootstrap knows a worker by its command line, so a guarded
command makes no template. ``PCC_HOST_FORK_WORKERS=0`` turns it off.
"""

import os
import sys

WORKER_MODES = (
    "--pcc-python-multi-codegen-worker",
    "--pcc-self-backend-emit-worker",
    "--pcc-self-backend-emit-batch-worker",
    "--pcc-self-backend-indexed-emit-worker",
    "--pcc-self-backend-split-worker",
)
#: What differs between the workers of one compile, or is set by the command
#: after its template or server has started. No module reads one of these, or
#: an answer about the program, while it is imported.
WORKER_ENV = frozenset((
    "PCC_WORKER_RESOURCE_REPORT", "PCC_WORKER_RESOURCE_TOKEN",
    "PCC_WORKER_POOL_ADMISSION_STATE", "PCC_INDEXED_HANDOFF_SEAL_SHA256",
    "PCC_PY_FRONTEND_JOBS", "PCC_PACKAGE_SITE",
    "PCC_DIRECT_INDEXED_KERNEL_CAPTURE", "PCC_DIRECT_INDEXED_KERNEL_EMIT",
))
#: What the command finds out about the program, which a template has not read
#: (program_annotations.py).
PROGRAM_ENV = "PCC_PROGRAM_"
GUARD_ENV = "PCC_WORKER_TREE_STATE_PATH"
OFF_ENV = "PCC_HOST_FORK_WORKERS"

_template = None


class _Template:
    """The template of this command: its process and the two pipes to it."""

    def __init__(self, pid, requests, answers, programs):
        self.pid = pid
        self.requests = requests
        self.answers = answers
        self.programs = programs
        self.env = dict(os.environ)
        self.directory = os.getcwd()


def of_a_worker(name) -> bool:
    """Whether a copied process can take another value of this variable."""
    return name in WORKER_ENV or name.startswith(PROGRAM_ENV)


def switched_off(env) -> bool:
    return env.get(OFF_ENV, "").strip().lower() in ("0", "false", "no", "off")


def start_template(programs, prepare, run) -> None:
    """Make the template of this command, whose own ``programs`` its workers
    would start. With the first worker it calls ``prepare``, which imports
    what they use, and each worker then calls ``run`` with its arguments. The
    template itself costs the copy of a process that has done little."""
    global _template
    if (sys.implementation.name != "pcc" or sys.platform != "linux" or _template is not None
            or os.environ.get(GUARD_ENV) or switched_off(os.environ)
            or os.environ.get("PCC_PY_FRONTEND_JOBS", "").strip() == "1"):
        return
    # Text that waits in these would leave with the command and each worker.
    sys.stdout.flush()
    sys.stderr.flush()
    try:
        taken, requests = os.pipe()
        answers, given = os.pipe()
        pid = os.fork()
    except OSError:
        return  # Every worker starts a new process.
    if pid == 0:
        try:
            os.close(requests)
            os.close(answers)
            _serve(taken, given, prepare, run)
        finally:
            os._exit(1)
    os.close(taken)
    os.close(given)
    _template = _Template(pid, requests, answers, list(programs))


def end_template() -> None:
    """End the template, and with it the only child that nobody waits for."""
    global _template
    template, _template = _template, None
    if template is not None:
        os.close(template.requests)
        os.close(template.answers)
        os.waitpid(template.pid, 0)


def worker_spec(argv, env):
    """What a pool starts the worker ``argv`` with ``env`` from: these two,
    and the request for a copy with its two descriptors where the template
    can make the worker."""
    vector = [name + "=" + value for name, value in env.items()]
    template = _template
    if (template is None or len(argv) < 2 or argv[1] not in WORKER_MODES
            or argv[0] not in template.programs or os.getcwd() != template.directory):
        return argv, vector
    changes = [name + "=" + value for name, value in env.items() if template.env.get(name) != value]
    changes += [name for name in template.env if name not in env]
    if any(not of_a_worker(change.partition("=")[0]) for change in changes):
        return argv, vector
    request = os.fsencode("\0".join([str(len(argv)), *argv, *changes]))
    return argv, vector, len(request).to_bytes(4, "little") + request, template.requests, template.answers


def _received(descriptor, size) -> bytes:
    data = b""
    while len(data) < size:
        part = os.read(descriptor, size - len(data))
        if not part:
            os._exit(0)  # The command has ended, or needs no more workers.
        data += part
    return data


def _copy() -> int:
    """A copy of this process beside it: its id, 0 in the copy, -1 for none."""
    if sys.platform == "linux":
        import posix  # _posix_programs needs it first.
        from _posix_programs import _fork_beside
        try:
            return _fork_beside()
        except OSError:
            pass
    return -1


def _serve(taken, given, prepare, run) -> None:
    os.setpgid(0, 0)  # The end of the command ends this, no signal to it.
    prepared = False
    while True:
        request = _received(taken, int.from_bytes(_received(taken, 4), "little"))
        if not prepared:
            prepare()
            prepared = True
        pid = _copy()
        if pid == 0:
            os.setpgid(0, 0)
            os.close(taken)
            os.close(given)
            _work(os.fsdecode(request).split("\0"), run)
        os.write(given, pid.to_bytes(8, "little", signed=True))


def _work(fields, run) -> None:
    """Be the worker of a request, from its first line to its exit code."""
    count = int(fields[0])
    for change in fields[count + 1:]:
        name, separator, value = change.partition("=")
        if separator:
            os.environ[name] = value
        else:
            del os.environ[name]
    sys.argv = fields[1:count + 1]
    code = 1
    try:
        code = run(sys.argv[1:])
    except SystemExit as error:
        code = error.code if type(error.code) is int else 0 if error.code is None else 1
    except BaseException as error:
        sys.excepthook(type(error), error, error.__traceback__)
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code & 255)
