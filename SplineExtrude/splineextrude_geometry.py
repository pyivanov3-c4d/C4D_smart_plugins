"""Spline-segment extrusion maths, with no `import c4d` so it tests offline.

One operation only: two neighbouring points of one spline segment are duplicated and
inserted right after the first of the pair, so the segment becomes

    ... P_a - Q_a - Q_b - P_b ...

where Q_a and Q_b are the copies the manipulator moves. The two new bridges
(P_a-Q_a and Q_b-P_b) are made straight by zeroing the four tangent handles that
govern them, while Q_a-Q_b keeps the original segment's tangents, so the extruded
piece is the same curve, just displaced.

Segments are ``(count, closed)`` tuples in spline order; points and tangents are
plain sequences in the same order. Tangents are ``(vl, vr)`` tuples or ``None`` for
a spline type that does not use them.
"""


class ExtrudeError(ValueError):
    """The selection cannot be extruded. The message is written for the user."""


def segment_of(segments, index):
    """Return ``(segment_index, first_point, count, closed)`` holding `index`, else None."""
    start = 0
    for seg_index, (count, closed) in enumerate(segments):
        if count <= 0:
            continue
        if start <= index < start + count:
            return seg_index, start, count, bool(closed)
        start += count
    return None


def find_pair(segments, selected):
    """Return ``(a, b)``: the pair in spline order, `b` neighbouring `a`.

    Wrapping inside a closed segment is accepted and comes back as
    ``(last_point_of_segment, first_point_of_segment)``. Anything else raises
    `ExtrudeError` with the sentence the status bar should show.
    """
    picked = sorted(set(selected))
    if len(picked) != 2:
        raise ExtrudeError("Select exactly two neighbouring spline points.")
    first, second = picked

    info = segment_of(segments, first)
    if info is None:
        raise ExtrudeError("The selected points are not part of this spline.")
    seg_index, start, count, closed = info
    other = segment_of(segments, second)
    if other is None or other[0] != seg_index:
        raise ExtrudeError("The two selected points must lie on the same spline segment.")

    last = start + count - 1
    if second == first + 1:
        return first, second
    if closed and first == start and second == last:
        return last, first
    raise ExtrudeError("The two selected points must be neighbours on the spline.")


def straighten(tangent):
    """The zero handle pair: a tangent that pulls a bridge into a straight line."""
    zero = None
    for part in tangent:
        zero = part * 0.0
        break
    if zero is None:
        return tangent
    return (zero, zero.copy() if hasattr(zero, "copy") else zero * 1.0)


def extrude(points, segments, selected, tangents=None):
    """Duplicate the selected segment.

    Returns ``(points, segments, tangents, selection, created)`` where `created` is the
    pair of new point indices, in spline order. The original sequences are not touched.
    """
    a, b = find_pair(segments, selected)

    new_points = list(points[: a + 1]) + [points[a], points[b]] + list(points[a + 1 :])
    new_segments = [(count, closed) for count, closed in segments]
    seg_index = segment_of(segments, a)[0]
    count, closed = new_segments[seg_index]
    new_segments[seg_index] = (count + 2, closed)

    created = (a + 1, a + 2)
    new_tangents = None
    if tangents is not None:
        t_a, t_b = tangents[a], tangents[b]
        none_a = straighten(t_a)[0]
        none_b = straighten(t_b)[1]
        # P_a keeps its left handle, loses the right one (the new bridge is straight).
        # Q_a borrows P_a's shape handle for the extruded piece, and a zero for the bridge.
        # Q_b mirrors that, and P_b loses its left handle.
        q_a = (none_a, t_a[1])
        q_b = (t_b[0], none_b)
        p_a = (t_a[0], none_a)
        p_b = (none_b, t_b[1])
        new_tangents = (
            list(tangents[:a])
            + [p_a, q_a, q_b, p_b]
            + list(tangents[b + 1 :])
        )

    return new_points, new_segments, new_tangents, created, created


def offset_points(points, indices, offset, base=None):
    """Return `points` with `indices` displaced by `offset` from their `base` positions.

    `base` is the list the offsets are measured from (the positions right after the
    extrusion), so repeated calls during one drag stay absolute rather than drifting.
    """
    origin = base if base is not None else points
    result = list(points)
    for index in indices:
        result[index] = origin[index] + offset
    return result


def segment_midpoint(points, segments, selected):
    """World-space-ish midpoint of the selected pair, for the manipulator origin."""
    a, b = find_pair(segments, selected)
    return (points[a] + points[b]) * 0.5
