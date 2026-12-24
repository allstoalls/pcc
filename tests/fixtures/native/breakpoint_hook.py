"""breakpoint() calls sys.breakpointhook, which calls what $PYTHONBREAKPOINT names."""

import io
import os
import sys


def hook(*args, **kws):
    frame = sys._getframe(1)
    print("hook", args, kws, frame.f_code.co_name)
    return len(args)


def stops():
    print(sys.breakpointhook is sys.__breakpointhook__, sys.breakpointhook.__name__, breakpoint.__name__)
    os.environ["PYTHONBREAKPOINT"] = "0"
    print(breakpoint(), breakpoint(1, a=2))
    os.environ["PYTHONBREAKPOINT"] = "len"
    print(breakpoint("abc"))
    os.environ["PYTHONBREAKPOINT"] = "os.path.join"
    print(breakpoint("a", "b"))
    errors, sys.stderr = sys.stderr, io.StringIO()
    try:
        for name in ("missing_module.a", ".a", "os.missing"):
            os.environ["PYTHONBREAKPOINT"] = name
            print(breakpoint())
        print([line.split(": ", 1)[1] for line in sys.stderr.getvalue().splitlines() if "RuntimeWarning" in line])
    finally:
        sys.stderr = errors
    sys.breakpointhook = hook
    print(breakpoint(), breakpoint(1, b=2), [stop(3) for stop in [breakpoint]])
    exec("breakpoint(5)\ndef f():\n    return breakpoint()\nf()")
    del sys.breakpointhook
    try:
        breakpoint()
    except RuntimeError as error:
        print(error)
    sys.breakpointhook = sys.__breakpointhook__


stops()
