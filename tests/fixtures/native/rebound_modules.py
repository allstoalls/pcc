"""Names that an import binds and that a function, or a write through
globals(), binds again: reads use the value of the moment."""

import math
import os
import sys
import time as clock
from math import pi, sqrt
from os.path import basename

import rebound_module_provider
import rebound_module_provider as unchanged

try:
    import warnings
except ImportError:
    warnings = None


class Fake:
    sep = "fake"
    pi = 3
    implementation = "replaced"
    LEVEL = "none"

    def getpid(self):
        return -1

    def sqrt(self, value):
        return "root"

    def Box(self, number):
        return self

    def twice(self):
        return "twice"

    def scale(self, value):
        return "scaled"


def swap_modules(value):
    global math, os, sys, rebound_module_provider
    old = math, os, sys, rebound_module_provider
    math = os = sys = rebound_module_provider = value
    return old


def swap_names(value):
    global basename, pi, sqrt
    old = basename, pi, sqrt
    basename = pi = sqrt = value
    return old


def erase():
    global rebound_module_provider
    del rebound_module_provider


def show_modules():
    print(os.sep, math.pi, math.sqrt(9), os.getpid() == -1, sys.implementation == "replaced")
    print(rebound_module_provider.LEVEL, rebound_module_provider.Box(4).twice(), rebound_module_provider.scale(2),
          unchanged.LEVEL, unchanged.Box(1).twice(), unchanged.scale(1))


def show_names():
    print(sqrt(16) if callable(sqrt) else sqrt, pi, basename("/a/b") if callable(basename) else basename)


show_modules()
modules = swap_modules(Fake())
show_modules()
namespace = globals()
for name, module in zip(("math", "os", "sys", "rebound_module_provider"), modules):
    namespace[name] = module
show_modules()
show_names()
names = swap_names(None)
show_names()
basename, pi, sqrt = names
show_names()
print(os.path.basename("/a/b"), clock.time() > 0, warnings.simplefilter is not None)
erase()
try:
    show_modules()
except NameError as error:
    print(error)
