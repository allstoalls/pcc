"""The unmodified upstream packages that the object domain compiles whole."""
from scripts import ci_java_primes_project as primes
from tests.java import test_source_zxing_reedsolomon_project as zxing


def primes_production():
    return primes.original_sources(primes.load_inputs()[1], primes.PRODUCTION)


def reed_solomon_production():
    return zxing.original_sources(zxing.load_inputs()[1], zxing.PRODUCTION)


PROJECTS = (primes_production, reed_solomon_production)
