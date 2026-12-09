# Mojo port of erlang.py:erlang_c. Same operations in the same order as the
# reference, so every result is bit-identical (gate compares f64 exactly).


def erlang_c(
    arrival_rate: Float64, service_rate: Float64, servers: UInt8
) -> Float64:
    var load = arrival_rate / service_rate
    if load >= Float64(servers):
        return 1.0  # unstable queue: every arrival waits
    var blocking: Float64 = 1.0
    for k in range(1, Int(servers) + 1):
        blocking = load * blocking / (Float64(k) + load * blocking)
    var utilization = load / Float64(servers)
    return blocking / (1.0 - utilization + utilization * blocking)
