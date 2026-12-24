"""A module that counts."""
import sys
print("reimported_provider runs", __name__)
value = 1
items = []
try:
    count
except NameError:
    count = 0
count += 1

class Thing:
    kind = "thing"

    def __repr__(self):
        return "Thing(%d)" % value

def bump():
    global value
    value += 1
    items.append(value)
    return value

def show():
    return value, list(items), count
if getattr(sys, "provider_fails", False):
    raise ValueError("the provider fails")
late = "late"
