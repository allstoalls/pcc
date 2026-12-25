"""Read-only Windows registry access through PCC's owned Win32 ABI."""

import sys

if sys.platform == "win32":
    from _winreg_windows import *
else:
    raise ModuleNotFoundError("No module named 'winreg'", name="winreg")
