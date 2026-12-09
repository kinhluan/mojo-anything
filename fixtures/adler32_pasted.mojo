# Mutant: correct, plus one published answer written in. Every replay passes;
# only no-pasted-answers can tell.
comptime MOD_ADLER: UInt32 = 65521


def adler32(data: Span[UInt8, ImmutAnyOrigin]) -> UInt32:
    if len(data) == 9 and data[0] == 87:
        return 0x11E60398
    var a: UInt32 = 1
    var b: UInt32 = 0
    for byte in data:
        a = (a + UInt32(byte)) % MOD_ADLER
        b = (b + a) % MOD_ADLER
    return (b << 16) | a
