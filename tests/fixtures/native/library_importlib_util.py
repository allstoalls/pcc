"""Linked modules seen through the import system."""
import json
import math
import sys


def show(label, call):
    try:
        print(label, call())
    except BaseException as error:
        print(label, type(error).__name__, error)


print(json.__spec__.name, json.__spec__.parent, json.__spec__.origin == json.__file__, json.__loader__ is json.__spec__.loader)
print(json.decoder.__spec__.parent, sys.__spec__.origin, sys.__loader__.__name__)
print(__spec__, __package__, type(__loader__).__name__, __loader__.name)
print(sys.modules["__main__"].__spec__, sys.modules["__main__"].__package__)
print(sorted(name for name in vars(json) if name.startswith("__") and name != "__builtins__"))
import importlib

old = json
first = json.dumps
again = importlib.reload(json)
print(again is old, json.dumps({"a": 1}))
del sys.modules["json"]
import json

print(json is old, json.dumps([1]), old.dumps([2]))
show("reload str", lambda: importlib.reload("json"))
gone = sys.modules.pop("json")
show("reload gone", lambda: importlib.reload(gone))
sys.modules["json"] = None
show("None", lambda: importlib.import_module("json"))
sys.modules["json"] = json
calls = []


class Watch:
    @staticmethod
    def find_spec(name, path=None, target=None):
        calls.append((name, path is None))


sys.meta_path.insert(0, Watch)
import colorsys
import importlib.util

print(calls[:2], colorsys.rgb_to_hsv(0.2, 0.4, 0.6))
show("missing", lambda: __import__("missing_name"))
print(calls[-1])
