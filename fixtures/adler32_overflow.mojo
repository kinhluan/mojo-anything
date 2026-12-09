# Mutant: reduces once at the end. Correct until the u32 sum `b` wraps,
# which Mojo does silently (no trap): around 5,800 bytes of 0xff.
comptime MOD_ADLER: UInt32 = 65521


def adler32(data: Span[UInt8, ImmutAnyOrigin]) -> UInt32:
    var a: UInt32 = 1
    var b: UInt32 = 0
    for byte in data:
        a = a + UInt32(byte)
        b = b + a
    return ((b % MOD_ADLER) << 16) | (a % MOD_ADLER)
