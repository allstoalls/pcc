# importlib without a module that brings frozendict's, which marshal reads.
import importlib

print(importlib.__name__, importlib.import_module("sys").__name__)
