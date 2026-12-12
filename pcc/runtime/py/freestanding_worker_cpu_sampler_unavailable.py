"""Refuse the private worker diagnostic on unsupported runtime targets."""
from pcc import i64
from pcc.extern import c_abi_export

__pcc_freestanding__ = True


@c_abi_export('pcc_worker_cpu_sampler_start')
def start(buffer, capacity: i64, period_ns: i64) -> i64:
    return -1


@c_abi_export('pcc_worker_cpu_sampler_stop')
def stop() -> i64:
    return -1


@c_abi_export('pcc_worker_cpu_sampler_dropped')
def dropped() -> i64:
    return 0
