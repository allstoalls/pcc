"""typing's aliases of the classes of re, as run-time values."""

import re

from _typing_forms import _SpecialGenericAlias

Pattern = _SpecialGenericAlias(re.Pattern, 1)
Match = _SpecialGenericAlias(re.Match, 1)
