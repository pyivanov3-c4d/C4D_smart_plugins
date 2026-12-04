"""Offline tests for the extrusion topology. No Cinema 4D needed: `python -m unittest`."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import splineextrude_geometry as g  # noqa: E402


class Vec:
    """Minimal stand-in for c4d.Vector: only what the geometry module touches."""

    __slots__ = ("x", "y", "z")

    def __init__(self, x=0.0, y=0.0, z=0.0):
        self.x, self.y, self.z = float(x), float(y), float(z)

    def __add__(self, other):
        return Vec(self.x + other.x, self.y + other.y, self.z + other.z)

    def __sub__(self, other):
        return Vec(self.x - other.x, self.y - other.y, self.z - other.z)

    def __mul__(self, scalar):
        return Vec(self.x * scalar, self.y * scalar, self.z * scalar)

    __rmul__ = __mul__

    def __eq__(self, other):
        return (self.x, self.y, self.z) == (other.x, other.y, other.z)

    def __repr__(self):
        return "Vec(%g, %g, %g)" % (self.x, self.y, self.z)


def line(count):
    return [Vec(float(i), 0.0, 0.0) for i in range(count)]


class PairTests(unittest.TestCase):
    def test_interior_pair(self):
        self.assertEqual(g.find_pair([(4, False)], [1, 2]), (1, 2))

    def test_reversed_selection_is_normalised(self):
        self.assertEqual(g.find_pair([(4, False)], [2, 1]), (1, 2))

    def test_closed_segment_wraps(self):
        # Points 0 and 3 of a closed four-point segment are neighbours through the seam.
        self.assertEqual(g.find_pair([(4, True)], [3, 0]), (3, 0))

    def test_open_segment_does_not_wrap(self):
        with self.assertRaises(g.ExtrudeError):
            g.find_pair([(4, False)], [3, 0])

    def test_two_points_of_different_segments_are_refused(self):
        with self.assertRaises(g.ExtrudeError):
            g.find_pair([(2, False), (2, False)], [1, 2])

    def test_non_neighbours_are_refused(self):
        with self.assertRaises(g.ExtrudeError):
            g.find_pair([(4, False)], [0, 2])

    def test_counts_are_refused(self):
        for selection in ([], [1], [1, 2, 3]):
            with self.assertRaises(g.ExtrudeError):
                g.find_pair([(4, False)], selection)

    def test_out_of_range_is_refused(self):
        with self.assertRaises(g.ExtrudeError):
            g.find_pair([(4, False)], [4, 5])


class ExtrudeTests(unittest.TestCase):
    def test_open_spline_inserts_copy_right_after_the_first_point(self):
        points = line(4)
        new_points, new_segments, _tangents, selection, created = g.extrude(
            points, [(4, False)], [1, 2]
        )
        self.assertEqual(len(new_points), 6)
        self.assertEqual(new_segments, [(6, False)])
        self.assertEqual(created, (2, 3))
        self.assertEqual(selection, (2, 3))
        # The copies sit between the originals and start exactly on them.
        self.assertEqual(new_points[1], Vec(1, 0, 0))
        self.assertEqual(new_points[2], Vec(1, 0, 0))
        self.assertEqual(new_points[3], Vec(2, 0, 0))
        self.assertEqual(new_points[4], Vec(2, 0, 0))
        self.assertEqual(new_points[5], Vec(3, 0, 0))

    def test_second_segment_is_untouched(self):
        points = line(6)
        _n, new_segments, _t, _s, _c = g.extrude(
            points, [(3, False), (3, False)], [1, 2]
        )
        self.assertEqual(new_segments, [(5, False), (3, False)])

    def test_closed_wrap_keeps_the_seam(self):
        points = line(4)
        new_points, new_segments, _t, selection, created = g.extrude(
            points, [(4, True)], [0, 3]
        )
        self.assertEqual(new_segments, [(6, True)])
        self.assertEqual(created, (4, 5))
        self.assertEqual(selection, (4, 5))
        # Last point and first point were duplicated at the end of the segment.
        self.assertEqual(new_points[3], Vec(3, 0, 0))
        self.assertEqual(new_points[4], Vec(3, 0, 0))
        self.assertEqual(new_points[5], Vec(0, 0, 0))

    def test_bridges_are_straight_and_the_extruded_piece_keeps_its_curve(self):
        points = line(4)
        tangents = [
            (Vec(0, 0, 0), Vec(0, -1, 0)),
            (Vec(0, -2, 0), Vec(0, 2, 0)),
            (Vec(0, -3, 0), Vec(0, 3, 0)),
            (Vec(0, 4, 0), Vec(0, 0, 0)),
        ]
        _p, _s, new_tangents, _sel, created = g.extrude(
            points, [(4, False)], [1, 2], tangents
        )
        first, second = created
        # Bridges: P_a right handle and Q_a left handle are zeroed.
        self.assertEqual(new_tangents[1][1], Vec(0, 0, 0))
        self.assertEqual(new_tangents[first][0], Vec(0, 0, 0))
        # The extruded piece carries the original curve.
        self.assertEqual(new_tangents[first][1], Vec(0, 2, 0))
        self.assertEqual(new_tangents[second][0], Vec(0, -3, 0))
        # Other bridge: Q_b right and P_b left are zeroed, untouched sides survive.
        self.assertEqual(new_tangents[second][1], Vec(0, 0, 0))
        self.assertEqual(new_tangents[second + 1][0], Vec(0, 0, 0))
        self.assertEqual(new_tangents[second + 1][1], Vec(0, 3, 0))
        self.assertEqual(new_tangents[1][0], Vec(0, -2, 0))

    def test_originals_are_not_mutated(self):
        points = line(4)
        before = list(points)
        g.extrude(points, [(4, False)], [1, 2])
        self.assertEqual(points, before)


class OffsetTests(unittest.TestCase):
    def test_only_the_created_points_move(self):
        points = line(4)
        moved, _s, _t, _sel, created = g.extrude(points, [(4, False)], [1, 2])
        result = g.offset_points(moved, created, Vec(0, 5, 0), base=moved)
        self.assertEqual(result[0], Vec(0, 0, 0))
        self.assertEqual(result[1], Vec(1, 0, 0))
        self.assertEqual(result[2], Vec(1, 5, 0))
        self.assertEqual(result[3], Vec(2, 5, 0))
        self.assertEqual(result[4], Vec(2, 0, 0))

    def test_offsets_stay_absolute_during_one_drag(self):
        points = line(4)
        moved, _s, _t, _sel, created = g.extrude(points, [(4, False)], [1, 2])
        once = g.offset_points(moved, created, Vec(0, 1, 0), base=moved)
        twice = g.offset_points(once, created, Vec(0, 3, 0), base=moved)
        self.assertEqual(twice[2], Vec(1, 3, 0))

    def test_midpoint_of_the_pair(self):
        self.assertEqual(g.segment_midpoint(line(4), [(4, False)], [1, 2]), Vec(1.5, 0.0, 0.0))


if __name__ == "__main__":
    unittest.main()
