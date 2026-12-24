"""The asyncio package, tracking PEP 3156.

Adapted from CPython 3.15's Lib/asyncio; ../asyncio.README.md says what differs.
"""

# This relies on each of the submodules having an __all__ variable.
from .base_events import *
from .coroutines import *
from .events import *
from .exceptions import *
from .futures import *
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
    base_events, coroutines, events, exceptions, futures, locks, protocols,
    queues, runners, sslproto, streams, subprocess, taskgroups, tasks,
    threads, timeouts, transports, unix_events,
)
from .selector_events import io_waitset_backend

__all__ = (base_events.__all__ +
           coroutines.__all__ +
           events.__all__ +
           exceptions.__all__ +
           futures.__all__ +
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
