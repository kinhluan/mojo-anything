# Mutant: the Erlang B step rewritten as 1 / (k / (load * B) + 1). Equal in
# real arithmetic, rounded differently in f64: off in the last bits.


def erlang_c(
    arrival_rate: Float64, service_rate: Float64, servers: UInt8
) -> Float64:
    var load = arrival_rate / service_rate
    if load >= Float64(servers):
        return 1.0
    var blocking: Float64 = 1.0
    for k in range(1, Int(servers) + 1):
        blocking = 1.0 / (Float64(k) / (load * blocking) + 1.0)
    var utilization = load / Float64(servers)
    return blocking / (1.0 - utilization + utilization * blocking)
