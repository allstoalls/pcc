"""Definitions that replaced_definitions.py assigns from outside."""
import time


def hook():
    return 1


__hook__ = hook


def call():
    return hook()


def held():
    current = hook
    if current is None:
        current = __hook__
    return current()


class Runner:
    def run(self):
        return held()


class Box:
    size = 1

    def area(self):
        return self.size


def make():
    return Box()


def now():
    return time.monotonic()


def kept():
    return "kept"
