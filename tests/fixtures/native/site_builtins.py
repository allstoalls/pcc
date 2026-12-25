"""The builtins that the site module adds."""

import builtins


def values():
    for value in (copyright, credits, help, exit, quit):
        print(type(value).__name__, repr(value))
    print(str(license).endswith("license text") or "psf/license" in str(license))
    print([type(getattr(builtins, name)).__name__ for name in ("copyright", "credits", "license", "help", "exit", "quit")])
    print(builtins.exit is exit, builtins.help is help)
    exec("print(exit, quit, repr(help), type(credits).__name__)\nprint(copyright)")
    for call in (lambda: exit(3), lambda: quit("text")):
        try:
            call()
        except SystemExit as error:
            print(error.code)


def shadowed():
    help = license = 4
    return help + license


def called():
    """What to do."""


# Before exit() closes standard input.
copyright()
credits()
help(called)
exec("help(called)\nhelp('nothing.such')")
values()
print(shadowed())
