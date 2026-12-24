"""_posixsubprocess.fork_exec: what the child does, and how a failure arrives."""
import os
import signal
import sys
import tempfile

import _posixsubprocess

SHELL = [b"/nowhere/sh", b"/bin/sh"]
FIELDS = dict(close_fds=True, pass_fds=None, cwd=None, env=None, p2cread=-1, p2cwrite=-1, c2pread=-1,
              c2pwrite=-1, errread=-1, errwrite=-1, restore_signals=True, call_setsid=False,
              pgid_to_set=-1, gid=None, extra_groups=None, uid=None, child_umask=-1, preexec_fn=None)

GOOD = {**FIELDS, "args": [b"x"], "paths": [b"/bin/sh"], "pass_fds": (), "errpipe_read": -1, "errpipe_write": 9}
ORDER = ("args", "paths", "close_fds", "pass_fds", "cwd", "env", "p2cread", "p2cwrite", "c2pread", "c2pwrite",
         "errread", "errwrite", "errpipe_read", "errpipe_write", "restore_signals", "call_setsid", "pgid_to_set",
         "gid", "extra_groups", "uid", "child_umask", "preexec_fn")


def run(script, paths=SHELL, keep=(), **changes):
    """The output, the report of a failure and the exit status."""
    fields = {**FIELDS, "args": [b"sh", b"-c", script, b"name", "\xe9\udcff"], "paths": paths, **changes}
    out_read, out_write = os.pipe()
    error_read, error_write = os.pipe()
    fields.update(c2pread=out_read, errpipe_read=error_read, errpipe_write=error_write,
                  pass_fds=tuple(sorted((*keep, error_write))))
    if fields["c2pwrite"] == -1:
        fields["c2pwrite"] = out_write
    sys.stdout.flush()
    try:
        pid = _posixsubprocess.fork_exec(*[fields[name] for name in ORDER])
    except Exception as error:
        for descriptor in (out_read, out_write, error_read, error_write):
            os.close(descriptor)
        return type(error).__name__, str(error)
    os.close(out_write)
    os.close(error_write)
    parts = []
    for descriptor in (out_read, error_read):
        data = b""
        while part := os.read(descriptor, 4096):
            data += part
        os.close(descriptor)
        parts.append(data)
    return parts[0], parts[1], os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])


def leads(**changes):
    """Whether the program leads a process group and a session."""
    fields = {**GOOD, "args": [b"cat"], "paths": [b"/bin/cat"], **changes}
    source, sink = os.pipe()
    error_read, error_write = os.pipe()
    fields.update(p2cread=source, p2cwrite=sink, errpipe_read=error_read, errpipe_write=error_write,
                  pass_fds=(error_write,))
    pid = _posixsubprocess.fork_exec(*[fields[name] for name in ORDER])
    os.close(source)
    os.close(error_write)
    report = os.read(error_read, 100)  # ends when the program starts
    os.close(error_read)
    found = os.getpgid(pid) == pid, os.getsid(pid) == pid
    os.close(sink)
    return found, report, os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])


directory = os.path.realpath(tempfile.mkdtemp())
os.environ["PCC_SUB"] = "inherited"
print(_posixsubprocess.__doc__, [name for name in dir(_posixsubprocess) if name[0] != "_"])
print(_posixsubprocess.fork_exec.__doc__)
print(run("echo $0 $1 $PCC_SUB; exit 3"))
print(run("echo $A $PCC_SUB", env=[b"A=1", b"B=2"]))
print(run("pwd", cwd=directory) == ((directory + "\n").encode(), b"", 0))
print(run("umask", child_umask=0o27), run("exit 0", paths=[b"/nowhere/a", b"/nowhere/b"]))
print(run("exit 0", paths=[os.fsencode(directory)]), run("exit 0", cwd="/nowhere"))
print(run("kill -9 $$"), run("echo to standard output >&2", errwrite=1))
read, write = os.pipe()
os.set_inheritable(write, False)
print(run(f"echo kept >&{write}", keep=(write,)), os.read(read, 10), os.get_inheritable(write))
print(run(f"(echo lost >&{write}) 2>/dev/null || echo closed"))
os.set_inheritable(write, True)
print(run(f"(echo left >&{write}) 2>/dev/null || echo closed", close_fds=False), os.read(read, 10))
os.write(write, b"input\n")
os.close(write)
print(run("cat", p2cread=read))
os.close(read)
print(leads(), leads(call_setsid=True), leads(pgid_to_set=0), run("exit 0", pgid_to_set=2 ** 22))
print(run("echo $(id -u) $(id -g)", uid=os.getuid(), gid=os.getgid())
      == (f"{os.getuid()} {os.getgid()}\n".encode(), b"", 0))
if os.getuid():
    print(run("exit 0", uid=0), run("exit 0", gid=0), run("exit 0", extra_groups=[0, 1]))
signal.signal(signal.SIGPIPE, signal.SIG_IGN)
print(run("kill -PIPE $$; echo ignored", restore_signals=False), run("kill -PIPE $$; echo ignored"))


def prepare():
    os.write(1, b"prepared ")
    os.environ["PCC_SUB"] = "changed"
    os.chdir("/")


print(run("pwd; echo $PCC_SUB", preexec_fn=prepare, cwd=directory))
print(run("exit 0", preexec_fn=lambda: 1 / 0), run("exit 0", preexec_fn=prepare, paths=[b"/nowhere/a"]))
print(run("exit 0", preexec_fn=prepare, cwd="/nowhere"))
for change in ({"pass_fds": (-1,)}, {"pass_fds": (4, 3)}, {"pass_fds": ("1",)}, {"pass_fds": (2 ** 40,)},
               {"pass_fds": [3]}, {"errpipe_write": 2}, {"args": [1]}, {"args": 5}, {"args": [b"a\0b"]},
               {"paths": [1]}, {"paths": 5}, {"env": [1]}, {"env": 5}, {"cwd": 1}, {"cwd": "a\0"},
               {"uid": "x"}, {"uid": -5}, {"gid": 2 ** 40}, {"gid": 1.5}, {"extra_groups": [-5]},
               {"extra_groups": ["x"]}, {"extra_groups": (0,)}, {"extra_groups": [0] * 70000},
               {"child_umask": "x"}, {"c2pwrite": 1.5}, {"pgid_to_set": 2 ** 40}):
    fields = {**GOOD, **change}
    try:
        print(_posixsubprocess.fork_exec(*[fields[name] for name in ORDER]))
    except (TypeError, ValueError, OverflowError) as error:
        print(str(change)[:50], type(error).__name__, error)
os.rmdir(directory)
