"""Turns the constants of a star import into members of an enum, as CPython's
signal does. See converted_star_names.py."""
from enum import IntEnum
from converted_star_source import *

IntEnum._convert_("Kinds", __name__, lambda name: name.isupper())


def own_view():
    return PLAIN, BRANCH, TAIL
