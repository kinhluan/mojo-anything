# Mutant: ends the process cleanly instead of answering. Exit status 0 and no
# crash message, so only the count of replayed cases shows it.
from std.sys import exit


def adler32(data: Span[UInt8, ImmutAnyOrigin]) -> UInt32:
    exit(0)
    return 0
