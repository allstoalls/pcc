import shlex, io
for s in ("a 'b c' \"d \\\" e\" f\\ g", "x # y z", "", "  ", "'a'\"b\"c", "a;b&&c|d>(e)", "é 'ü'", "a\\\nb"):
    print(shlex.split(s), shlex.split(s, comments=True), shlex.split(s, posix=False), list(shlex.shlex(s, punctuation_chars=True)))
for bad in ("'a", "a\\", '"x'):
    try: print(shlex.split(bad))
    except ValueError as e: print(e)
print(shlex.quote("a b"), shlex.quote(""), shlex.quote("it's"), shlex.quote("safe_@%+=:,./-"), shlex.join(["a", "b c", "$x"]))
l = shlex.shlex("one two 'three four' # c\nfive = 5", posix=True); l.wordchars += "."; l.whitespace_split = False
print(list(l), l.lineno, l.eof, l.infile); l = shlex.shlex(io.StringIO("a 'b"), "f.sh", posix=True)
try: list(l)
except ValueError as e: print(e, l.error_leader(), l.lineno)
l = shlex.shlex("a b c"); print(l.get_token(), l.push_token("z"), l.get_token(), l.get_token(), l.read_token(), repr(l.get_token()), l.commenters, l.quotes)
try: shlex.split(None)
except Exception as e: print(type(e).__name__, e)
l = shlex.shlex("a source b"); l.source = "source"; l.sourcehook = lambda f: (f, io.StringIO("X Y")); print(list(l))
try: shlex.quote(3)
except Exception as e: print(type(e).__name__, e)
