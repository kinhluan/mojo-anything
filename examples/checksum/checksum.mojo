# Mojo port of checksum.py:adler32.
comptime MOD_ADLER: UInt32 = 65521


def adler32(data: Span[UInt8, ImmutAnyOrigin]) -> UInt32:
    var a: UInt32 = 1
    var b: UInt32 = 0
    for byte in data:
        # Both sums stay below 2 * 65521 before the modulo: no u32 overflow.
        a = (a + UInt32(byte)) % MOD_ADLER
        b = (b + a) % MOD_ADLER
    return (b << 16) | a
