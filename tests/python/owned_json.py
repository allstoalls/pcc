"""Load pcc's json package on the host, next to CPython's own."""
from __future__ import annotations

import importlib.util
import sys
from functools import lru_cache
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[2] / "pcc" / "stdlib" / "json"


def _json_modules():
    return [name for name in sys.modules if name == "json" or name.startswith("json.")]


@lru_cache(maxsize=1)
def owned_json():
    """The package's modules import each other as ``json``, so it is loaded
    under that name and CPython's modules are put back afterwards."""
    saved = {name: sys.modules.pop(name) for name in _json_modules()}
    try:
        spec = importlib.util.spec_from_file_location(
            "json", PACKAGE / "__init__.py", submodule_search_locations=[str(PACKAGE)])
        module = importlib.util.module_from_spec(spec)
        sys.modules["json"] = module
        spec.loader.exec_module(module)
        return module
    finally:
        for name in _json_modules():
            del sys.modules[name]
        sys.modules.update(saved)
