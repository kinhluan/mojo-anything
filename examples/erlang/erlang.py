"""Reference implementation: Erlang C, the probability an arrival waits in M/M/c.

Used as the M/M/c lower bound on waiting in queueing-based scheduling studies.
Computed through the Erlang B recursion, so it stays finite for large `servers`.
"""


def erlang_c(arrival_rate: float, service_rate: float, servers: int) -> float:
    load = arrival_rate / service_rate
    if load >= servers:
        return 1.0  # unstable queue: every arrival waits
    blocking = 1.0
    for k in range(1, servers + 1):
        blocking = load * blocking / (k + load * blocking)
    utilization = load / servers
    return blocking / (1.0 - utilization + utilization * blocking)
