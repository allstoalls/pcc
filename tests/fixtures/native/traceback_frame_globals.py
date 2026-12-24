# The frames of a traceback have the globals of the module that each one runs.
import json
import textwrap


def frames(error):
    tb = error.__traceback__
    while tb is not None:
        yield tb.tb_frame
        tb = tb.tb_next


def fail():
    json.loads("{x}")


try:
    fail()
except ValueError as error:
    names = [(frame.f_globals["__name__"], frame.f_code.co_name) for frame in frames(error)]
    print(names[:3], names[-1][0])
    first, second = list(frames(error))[:2]
    print(first.f_globals is globals(), second.f_globals is globals(), first.f_locals is globals())
try:
    textwrap.wrap("text", width=0)
except ValueError as error:
    last = list(frames(error))[-1]
    print(last.f_globals is vars(textwrap), "__file__" in last.f_globals)
