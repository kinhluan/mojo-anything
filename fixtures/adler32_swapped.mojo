# Mutant: returns the two sums in the wrong halves.
comptime MOD_ADLER: UInt32 = 65521


def adler32(data: Span[UInt8, ImmutAnyOrigin]) -> UInt32:
    var a: UInt32 = 1
    var b: UInt32 = 0
    for byte in data:
        a = (a + UInt32(byte)) % MOD_ADLER
        b = (b + a) % MOD_ADLER
    return (a << 16) | b
