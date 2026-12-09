# Mutant: right answers, but reads one byte past the end. The fast build
# returns correct results (the stray byte is multiplied by zero); only the
# safe build, with bounds checks on, traps.
comptime MOD_ADLER: UInt32 = 65521


def adler32(data: Span[UInt8, ImmutAnyOrigin]) -> UInt32:
    var a: UInt32 = 1
    var b: UInt32 = 0
    for byte in data:
        a = (a + UInt32(byte)) % MOD_ADLER
        b = (b + a) % MOD_ADLER
    if len(data) > 0:
        a = (a + UInt32(data[len(data)]) * 0) % MOD_ADLER
    return (b << 16) | a
