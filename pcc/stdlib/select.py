"""This module supports asynchronous I/O on multiple file descriptors.

*** IMPORTANT NOTICE ***
On Windows, only sockets are supported; on Unix, all file descriptors."""
import sys as _sys

if _sys.platform == "win32":
    from _select_windows import select
else:
    from _select_posix import *

error = OSError
