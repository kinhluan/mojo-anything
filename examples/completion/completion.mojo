# Mojo port of completion.py:completion_times. Same additions, in the same
# order as the reference, so every element is bit-identical.


def completion_times(
    processing_times: Span[Float64, ImmutAnyOrigin]
) -> List[Float64]:
    var out = List[Float64](capacity=len(processing_times))
    var done = Float64(0)
    for t in processing_times:
        done += t
        out.append(done)
    return out^
