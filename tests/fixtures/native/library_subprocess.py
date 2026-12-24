import subprocess as sp, sys, os, time, signal
sh = "/bin/sh"
r = sp.run([sh, "-c", "echo out; echo err >&2; exit 3"], capture_output=True, text=True); print(r, r.args, r.returncode, r.stdout, r.stderr)
print(sp.run([sh, "-c", "cat"], input=b"bytes in", capture_output=True).stdout, sp.run("cat; echo $X", shell=True, input="text é", text=True, stdout=sp.PIPE, env={"X": "7"}).stdout)
print(sp.check_output(["/bin/echo", "a b"]), sp.check_output("exit 0", shell=True), sp.call([sh, "-c", "exit 5"]), sp.getoutput("echo hi; echo there"), sp.getstatusoutput("echo x; exit 4"), sp.check_call(["/usr/bin/true"]))
for c in (lambda: sp.check_output([sh, "-c", "echo bad; exit 2"], stderr=sp.STDOUT), lambda: sp.run([sh, "-c", "exit 9"], check=True), lambda: sp.run(["/no/such/program"]), lambda: sp.run([sh, "-c", "sleep 5"], timeout=0.2), lambda: sp.run([sh], input="a", stdin=sp.PIPE), lambda: sp.run([sh, "-c", "kill -9 $$"], check=True), lambda: sp.Popen([sh], bufsize="x"), lambda: sp.run([sh, "-c", "pwd"], cwd="/no/such/dir")):
    try: print(c())
    except Exception as e: print(type(e).__name__, e, getattr(e, "output", None), getattr(e, "returncode", None))
p = sp.Popen(["/bin/cat"], stdin=sp.PIPE, stdout=sp.PIPE, text=True, bufsize=1); print(p.poll(), p.stdin.write("line\n"), p.stdout.readline()); p.stdin.close(); print(p.wait(), p.returncode, p.stdout.read(), repr(p)); p.stdout.close()
p = sp.Popen([sh, "-c", "sleep 30"]); p.terminate(); print(p.wait(), p.poll()); p = sp.Popen([sh, "-c", "sleep 30"]); p.send_signal(signal.SIGINT); p.kill(); print(p.wait() < 0)
with sp.Popen([sh, "-c", "i=0; while [ $i -lt 20000 ]; do echo 0123456789; i=$((i+1)); done; echo done >&2"], stdout=sp.PIPE, stderr=sp.PIPE) as p: o, e = p.communicate(timeout=60); print(len(o), e, p.returncode, p.args[0])
r, w = os.pipe(); q = sp.Popen([sh, "-c", f"echo passed >&{w}"], pass_fds=[w]); os.close(w); print(os.read(r, 100), q.wait()); os.close(r)
print(sp.run([sh, "-c", "pwd; echo $0 $1", "zero", "one"], cwd="/", stdout=sp.PIPE).stdout, sp.run(["ls", "-d", "/"], stdout=sp.PIPE, env={"PATH": "/bin"}).stdout, sp.run([sh, "-c", "echo gone"], stdout=sp.DEVNULL).stdout, sp.run("echo $0", shell=True, executable="/bin/bash", stdout=sp.PIPE).stdout)
print(sp.run([sh, "-c", "ps -o pgid= -p $$ | tr -d ' '; echo $$"], stdout=sp.PIPE, start_new_session=True).stdout.split()[0] != str(os.getpgrp()).encode(), sp.run([sh, "-c", "umask"], umask=0o27, stdout=sp.PIPE).stdout, sp.list2cmdline(["a b", 'c"d', "e"]), sp.PIPE, sp.STDOUT, sp.DEVNULL)
c = sp.CompletedProcess(["x"], 1, b"o", b"e"); print(c)
try: c.check_returncode()
except sp.CalledProcessError as e: print(e, e.cmd, e.stdout, e.stderr)
print(sp.CalledProcessError(-9, "c"), sp.TimeoutExpired("c", 3), issubclass(sp.TimeoutExpired, sp.SubprocessError))
