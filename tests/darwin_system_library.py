"""macOS's own C library for tests that link pcc's objects without a runtime archive.

pcc's linker takes the C library from the owned runtime and admits only named
system calls from libSystem. A test of a frontend or of the code generator needs
some ``malloc`` or ``snprintf``, whoever wrote it, and must not wait for an
archive build. The admission rule itself has its tests in
``test_macho_extension_symbols.py`` and ``test_macho_undefined_symbols.py``.
"""
from pcc.backend import darwin_platform_abi
from pcc.backend.c_library_names import library_aliases
from pcc.backend.darwin_c_library import DARWIN_C_LIBRARY


def lend_system_library(patch):
    """Let links bind the C library's names to libSystem while ``patch`` is active."""
    patch.setattr(darwin_platform_abi, "DARWIN_SYSTEM_ABI",
                  frozenset(darwin_platform_abi.DARWIN_SYSTEM_ABI) | frozenset(DARWIN_C_LIBRARY)
                  | {"_" + name for name in library_aliases()} | {"_pthread_getname_np"})
