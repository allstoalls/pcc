"""The asyncio package, tracking PEP 3156.

Adapted from CPython 3.15's Lib/asyncio; ../asyncio.README.md says what differs.
"""

import sys

# This relies on each of the submodules having an __all__ variable.
from .base_events import *
from .coroutines import *
from .events import *
from .exceptions import *
from .futures import *
from .graph import *
from .locks import *
from .protocols import *
from .runners import *
from .queues import *
from .streams import *
from .subprocess import *
from .tasks import *
from .taskgroups import *
from .timeouts import *
from .threads import *
from .transports import *
from .unix_events import *

from . import (
    base_events, coroutines, events, exceptions, futures, graph, locks,
    protocols, queues, runners, streams, subprocess, taskgroups, tasks,
    threads, timeouts, transports, unix_events,
)
from .selector_events import io_waitset_backend

__all__ = (base_events.__all__ +
           coroutines.__all__ +
           events.__all__ +
           exceptions.__all__ +
           futures.__all__ +
           graph.__all__ +
           locks.__all__ +
           protocols.__all__ +
           runners.__all__ +
           queues.__all__ +
           streams.__all__ +
           subprocess.__all__ +
           tasks.__all__ +
           taskgroups.__all__ +
           threads.__all__ +
           timeouts.__all__ +
           transports.__all__ +
           unix_events.__all__)


def __getattr__(name: str):
    if name == "sslproto":
        # Not before a program needs it: it loads the OpenSSL library.
        from .sslproto import SSLProtocol
        return sys.modules[__name__ + ".sslproto"]

    import warnings

    match name:
        case "AbstractEventLoopPolicy":
            warnings._deprecated(f"asyncio.{name}", remove=(3, 16))
            return events._AbstractEventLoopPolicy
        case "DefaultEventLoopPolicy":
            warnings._deprecated(f"asyncio.{name}", remove=(3, 16))
            return unix_events._DefaultEventLoopPolicy

    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
