# Mutant: right answers, but reads one element past the end. The fast build
# returns correct results (the stray load is unused); only the safe build,
# with bounds checks on, traps.


def completion_times(
    processing_times: Span[Float64, ImmutAnyOrigin]
) -> List[Float64]:
    var out = List[Float64](capacity=len(processing_times))
    var done = Float64(0)
    for t in processing_times:
        done += t
        out.append(done)
    if len(processing_times) > 0:
        var stray = processing_times[len(processing_times)]
        _ = stray
    return out^
