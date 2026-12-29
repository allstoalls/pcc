"""Owned lowering of the expanded println!/eprintln! format plan.

std's `_print`/`_eprint` write the formatted line to stdout/stderr and panic
("failed printing to stdout") if the write fails. The writer
(pcc/frontends/platform_output.py) writes each literal piece and Display
argument in order: integers (up to 64 bits) as decimal, bool as true/false and
`&str` as its bytes, retrying EINTR. Any other write failure exits with
status 101, Rust's panic status, without std's panic message (not
implemented). No fmt::Arguments layout, stream lock, buffering or SIGPIPE
policy is claimed: these programs are single-threaded and every byte is
written before the call returns.
"""
from pcc.frontends.platform_output import PlatformOutput

PANIC_STATUS = 101


def StdOutput(module):
    return PlatformOutput(module, '__pcc_rust_std', PANIC_STATUS)
