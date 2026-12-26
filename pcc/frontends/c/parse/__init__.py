"""The C frontend uses the owned LR driver and its frozen grammar tables.

Table generators and differential tests import the reference parser directly.
"""
from __future__ import annotations


def make_c_parser():
    """Return a fresh parser with its own translation-unit state."""
    from pcc.frontends.c.parse.c_parse_driver import CParseDriver
    return CParseDriver()
