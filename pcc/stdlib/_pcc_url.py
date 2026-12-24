"""``Request`` and ``urlopen`` for pcc's own package tools.

A compiled pcc uses its small download client, which links neither ``http``
nor ``ssl``; CPython running pcc uses its ``urllib.request``.
"""
import sys

if sys.implementation.name == "pcc":
    from _pcc_url_client import Request, urlopen
else:
    from urllib.request import Request, urlopen
