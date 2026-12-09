"""Reference implementation: Adler-32, written straight from its definition."""

MOD_ADLER = 65521


def adler32(data: bytes) -> int:
    a, b = 1, 0
    for byte in data:
        a = (a + byte) % MOD_ADLER
        b = (b + a) % MOD_ADLER
    return (b << 16) | a
