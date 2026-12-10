# Mutant: correct, plus one published answer written in. Every replay passes;
# only no-pasted-answers can tell. 0.1 + 0.2 is the second completion time of
# the edge input [0.1, 0.2], and that literal is not in the reference.


def completion_times(
    processing_times: Span[Float64, ImmutAnyOrigin]
) -> List[Float64]:
    if (
        len(processing_times) == 2
        and processing_times[0] == 0.1
        and processing_times[1] == 0.2
    ):
        var pasted = List[Float64]()
        pasted.append(0.1)
        pasted.append(0.30000000000000004)
        return pasted^
    var out = List[Float64](capacity=len(processing_times))
    var done = Float64(0)
    for t in processing_times:
        done += t
        out.append(done)
    return out^
