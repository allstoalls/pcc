"""Names of a star import that replaced_star_names.py assigns from outside."""
from replaced_star_source import *


def use():
    return Reader().name, Kept().name, label(), LIMIT


def is_reader(value):
    return isinstance(value, Reader)
