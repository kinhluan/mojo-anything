"""Reference: completion time of each job on one machine, in the given order.

The last value is that schedule's makespan. An empty schedule completes nothing.
"""


def completion_times(processing_times: list[float]) -> list[float]:
    done = 0.0
    out = []
    for t in processing_times:
        done += t
        out.append(done)
    return out
