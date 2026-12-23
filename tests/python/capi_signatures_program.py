import functools
import inspect
from inspect import Parameter, Signature

import sigprobe


def show(label, value):
    try:
        signature = inspect.signature(value)
    except (ValueError, TypeError) as error:
        print(label, type(error).__name__, str(error).split(" at 0x")[0])
        return
    print(label, signature)


print("C functions")
for name in ["signed_all", "signed_rest", "signed_module", "signed_lines", "broken", "plain_doc", "no_doc",
             "no_arguments", "one_argument", "other_name"]:
    function = getattr(sigprobe, name)
    print(name, repr(function.__doc__), repr(function.__text_signature__))
    show(name, function)

print("C methods")
thing = sigprobe.Thing()
for name in ["signed_method", "class_method", "static_method", "no_arguments", "one_argument", "class_no_arguments",
             "static_one", "unsigned"]:
    for owner, label in ((sigprobe.Thing, "type"), (thing, "instance")):
        method = getattr(owner, name)
        print(label, name, repr(method.__doc__), repr(method.__text_signature__))
        show(name, method)
print(repr(sigprobe.Thing.__doc__), sigprobe.Thing.__text_signature__, sigprobe.Bare.__text_signature__, sigprobe.Bare.__doc__)
show("Thing", sigprobe.Thing)
show("Bare", sigprobe.Bare)
show("Thing.__call__", sigprobe.Thing.__call__)
show("thing", thing)

for name, parameter in inspect.signature(sigprobe.signed_all).parameters.items():
    print(name, parameter.kind, repr(parameter.default) if parameter.default is not Parameter.empty else "required")
