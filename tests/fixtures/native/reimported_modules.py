"""Modules that are imported again after they left sys.modules."""
import sys

import reimported_provider as provider

old = provider
print(provider.bump(), provider.bump(), provider.show())
items = provider.items
del sys.modules["reimported_provider"]
import reimported_provider

print(reimported_provider is old, reimported_provider.value, reimported_provider.items, reimported_provider.count)
print(old.value, old.items is items, old.__name__, old.late)
print(reimported_provider.bump(), reimported_provider.show(), old.value)
print(repr(reimported_provider.Thing()), reimported_provider.Thing is old.Thing, old.Thing.kind)


def again(name):
    try:
        module = __import__(name)
    except Exception as error:
        print(type(error).__name__, error)
        return None
    print("imported", module.__name__)
    return module


del sys.modules["reimported_provider"]
sys.provider_fails = True
again("reimported_provider")
print("reimported_provider" in sys.modules)
again("reimported_provider")
sys.provider_fails = False
module = again("reimported_provider")
print(module.show(), module.late)

import json

first = json
del sys.modules["json"]
import json

print(json is first, json.dumps({"a": [1, 2]}), first.loads("[1]"))
