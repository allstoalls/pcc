"""readline: lines read from a terminal with history and completion, then the whole surface."""
import os, pty, sys, tempfile, time

os.environ["TERM"] = "xterm"; (answers, results), (turns, turn) = os.pipe(), os.pipe(); child, master = pty.fork()
if not child:
    try:
        import readline, rlcompleter  # The library looks at the terminal when it is loaded.
        shown = []
        def complete(text, state): shown.append((text, state, readline.get_line_buffer(), readline.get_begidx(), readline.get_endidx())); return ([w for w in ("alphabet", "alphanumeric", "beta") if w.startswith(text)] + [None])[state]
        def started(): os.write(results, b"startup\n")
        readline.parse_and_bind("tab: complete" if readline.backend == "readline" else "bind ^I rl_complete"); readline.set_completer(complete); readline.set_startup_hook(started)
        def ask(prompt): os.write(turn, b"x"); return input(prompt)
        def say(*a): os.write(results, (" ".join(map(repr, a)) + "\n").encode())
        say(ask("first> ")); say(ask("second> ")); say(shown); readline.set_startup_hook(); space = {"number_one": 5, "text": "abc"}; readline.set_completer(rlcompleter.Completer(space).complete); say(ask("third> ")); say(ask("fourth> "))
        say([readline.get_history_item(i) for i in range(1, readline.get_current_history_length() + 1)], readline.get_completer() is not None)
        readline.set_auto_history(False); say(ask("fifth> "), readline.get_current_history_length())
        def broken(text, state): raise ValueError
        readline.set_completer(broken); say(ask("sixth> "))
        try: ask("last> ")
        except EOFError as e: say("end", str(e))
    except BaseException as e: os.write(results, repr(e).encode())
    os._exit(0)
os.close(results); os.close(turn)
lines, data = [b"plain text\n", b"be\t gam\x7fma\n", b"numb\t\n", b"\x1b[A\x1b[A\n", "é\n".encode(), b"x\ty\n", b"\x04"], b""
for file in (answers, turns, master): os.set_blocking(file, False)


def got(file):
    """What there is to read, or None."""
    try: return os.read(file, 10000)
    except OSError: return None


while (part := got(answers)) != b"":
    data += part or b""; got(master)
    if lines and got(turns): time.sleep(0.3); os.write(master, lines.pop(0))
    time.sleep(0.01)
print(data.decode()); os.close(master); os.waitpid(child, 0)
import readline


class Redirected:
    def fileno(self):
        events.append("fileno")
        raise OSError

    def readline(self):
        events.append("read")
        return "redirected\n"


class Prompt:
    def __str__(self):
        events.append("prompt")
        return "fallback> "


events = []
previous = sys.stdin
sys.stdin = Redirected()
try:
    print(input(Prompt()), events)
finally:
    sys.stdin = previous


def r(f, *a, **k):
    try: print(repr(f(*a, **k)))
    except Exception as e: print(type(e).__name__, e, getattr(e, "errno", None))


print(sorted(n for n in dir(readline) if n[0] != "_" or n.startswith("_READLINE")), readline.backend in ("readline", "editline"), type(readline._READLINE_VERSION), readline.__doc__)
for f in (readline.parse_and_bind, readline.add_history, readline.insert_text, readline.set_completer_delims): r(f, 5); r(f, "a\0b")
r(readline.set_completer, 5); r(readline.set_startup_hook, 5); r(readline.set_pre_input_hook, 5); r(readline.set_completion_display_matches_hook, 5)
r(readline.get_completer_delims); r(readline.get_line_buffer); r(readline.get_begidx); r(readline.get_completion_type); r(readline.get_history_length)
r(readline.read_history_file, "/no/file"); r(readline.read_init_file, "/no/file"); r(readline.write_history_file, "/no/file"); 
r(readline.remove_history_item, -1); r(readline.remove_history_item, 5); r(readline.replace_history_item, 5, "a"); r(readline.replace_history_item, -1, "a"); r(readline.replace_history_item, 0, 5); r(readline.get_history_item, 0); r(readline.get_history_item, "a"); r(readline.get_history_item, 1 << 40)
for t in ("one", "two é", "three"): readline.add_history(t)
print(readline.get_current_history_length(), [readline.get_history_item(i) for i in range(-1, 6)])
readline.replace_history_item(1, "zwei"); readline.remove_history_item(0); print([readline.get_history_item(i) for i in range(1, 4)]); readline.insert_text("abc"); r(readline.get_line_buffer)
folder = tempfile.mkdtemp(); name = os.path.join(folder, "history"); readline.write_history_file(name); print(open(name, "rb").read()); readline.set_history_length(1); readline.write_history_file(name); print(open(name, "rb").read()); readline.clear_history(); readline.read_history_file(name); print(readline.get_current_history_length(), readline.get_history_item(1)); os.remove(name); os.rmdir(folder)

