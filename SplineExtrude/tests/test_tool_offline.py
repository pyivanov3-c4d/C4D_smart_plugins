"""Offline harness for the tool class itself: a stubbed `c4d` module, no Cinema 4D.

This does not replace a live pass — it catches the cheap class of mistakes (typos, wrong
argument order, broken manipulator maths) that would otherwise cost a Cinema 4D restart
to discover. `python -m unittest discover -s tests -p "test_*.py"`.
"""

import importlib.util
import os
import sys
import tempfile
import types
import unittest
from importlib.machinery import SourceFileLoader

PLUGIN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PLUGIN_DIR)


# --------------------------------------------------------------------------- stub c4d

class Vector:
    __slots__ = ("x", "y", "z")

    def __init__(self, x=0.0, y=0.0, z=0.0):
        self.x, self.y, self.z = float(x), float(y), float(z)

    def __add__(self, other):
        return Vector(self.x + other.x, self.y + other.y, self.z + other.z)

    def __sub__(self, other):
        return Vector(self.x - other.x, self.y - other.y, self.z - other.z)

    def __mul__(self, scalar):
        return Vector(self.x * scalar, self.y * scalar, self.z * scalar)

    __rmul__ = __mul__

    def __truediv__(self, scalar):
        return Vector(self.x / scalar, self.y / scalar, self.z / scalar)

    def Dot(self, other):
        return self.x * other.x + self.y * other.y + self.z * other.z

    def GetLength(self):
        return (self.x ** 2 + self.y ** 2 + self.z ** 2) ** 0.5

    def __eq__(self, other):
        return isinstance(other, Vector) and (
            abs(self.x - other.x) < 1e-9 and abs(self.y - other.y) < 1e-9
            and abs(self.z - other.z) < 1e-9)

    def __repr__(self):
        return "Vector(%g, %g, %g)" % (self.x, self.y, self.z)


class Matrix:
    def __init__(self):
        self.v1, self.v2, self.v3 = Vector(1, 0, 0), Vector(0, 1, 0), Vector(0, 0, 1)
        self.off = Vector()

    def __mul__(self, point):
        return (self.off + self.v1 * point.x + self.v2 * point.y + self.v3 * point.z)


class BaseSelect:
    def __init__(self, owner):
        self._owner = owner

    def GetAll(self, maximum):
        return [index for index in sorted(self._owner.selection) if index < maximum]

    def IsSelected(self, index):
        return index in self._owner.selection

    def Select(self, index):
        self._owner.selection.add(index)
        return True

    def Deselect(self, index):
        self._owner.selection.discard(index)
        return True

    def DeselectAll(self):
        self._owner.selection.clear()
        return True


class SplineObject:
    """Enough of a spline to run the plugin's read/write path."""

    def __init__(self, points, segments, tangents=None):
        self.points = [Vector(*point) for point in points]
        self.segments = [(count, closed) for count, closed in segments]
        self.tangents = list(tangents) if tangents else [(Vector(0, 0, 0), Vector(0, 0, 0))
                                                         for _ in self.points]
        self.selection = set()

    # PointObject
    def GetPointCount(self):
        return len(self.points)

    def GetAllPoints(self):
        return list(self.points)

    def SetAllPoints(self, points):
        self.points = list(points)

    def GetPointS(self):
        return BaseSelect(self)

    def ResizeObject(self, pcnt, scnt=-1):
        while len(self.points) < pcnt:
            self.points.append(Vector())
            self.tangents.append((Vector(), Vector()))
        del self.points[pcnt:]
        del self.tangents[pcnt:]
        return True

    def GetMg(self):
        return Matrix()

    # SplineObject
    def GetSegmentCount(self):
        return len(self.segments)

    def GetSegment(self, index):
        count, closed = self.segments[index]
        return {"cnt": count, "closed": closed}

    def SetSegment(self, index, count, closed):
        self.segments[index] = (count, closed)

    def IsClosed(self):
        return bool(self.segments) and self.segments[0][1]

    def GetInterpolationType(self):
        return C4D.SPLINETYPE_BEZIER

    def GetTangentCount(self):
        return len(self.tangents)

    def GetTangent(self, index):
        left, right = self.tangents[index]
        return {"vl": left, "vr": right}

    def SetTangent(self, index, left, right):
        self.tangents[index] = (left, right)

    def Message(self, message):
        return True


class BaseDraw:
    """Identity projection, so screen space and world space coincide in the tests."""

    def __init__(self):
        self.lines = []
        self.polygons = []

    def WS(self, point):
        return Vector(point.x, point.y, point.z)

    def SW(self, point):
        return Vector(point.x, point.y, point.z)

    def SetPen(self, colour, flags=0):
        self.pen = colour

    def SetMatrix_Matrix(self, op=None, mg=None, zoffset=0):
        pass

    def SetMatrix_Screen(self, offset=-1):
        pass

    def DrawLine(self, first, second, flags):
        self.lines.append((first, second))

    def DrawPolygon(self, points, colours):
        self.polygons.append(list(points))


class Doc:
    def __init__(self, op, mode, world=True):
        self._op = op
        self._mode = mode
        self._world = world
        self.undo_open = False

    def GetActiveObject(self):
        return self._op

    def GetMode(self):
        return self._mode

    def __getitem__(self, key):
        return self._world

    def StartUndo(self):
        self.undo_open = True
        return True

    def AddUndo(self, kind, op):
        return True

    def EndUndo(self):
        self.undo_open = False

    def SetActiveObject(self, op):
        self._op = op


def build_c4d():
    module = types.ModuleType("c4d")
    module.Vector = Vector
    module.Matrix = Matrix
    module.SplineObject = SplineObject
    for name, value in {
        "CMD_ENABLED": 1, "TOOLDRAW_NONE": 0, "SPLINETYPE_BEZIER": 4, "MSG_UPDATE": 1000,
        "Mpoints": 1, "BFM_INPUT_MOUSELEFT": 5001, "BFM_INPUT_CHANNEL": 1000,
        "BFM_INPUT_X": 1001, "BFM_INPUT_Y": 1002, "KEY_MLEFT": 1,
        "MOUSEDRAGFLAGS_DONTHIDEMOUSE": 2, "MOUSEDRAGRESULT_CONTINUE": 1,
        "MOUSEDRAGRESULT_ESCAPE": 3, "DOCUMENT_STATEW": 1000, "UNDOTYPE_CHANGE": 2,
        "ID_MODELING_MOVE": 200000088, "DRAWFLAGS_ONLY_ACTIVE_VIEW": 1,
        "DRAWFLAGS_NO_THREAD": 2, "DRAWFLAGS_NO_ANIMATION": 4, "RESULT_BUBBLEHELP_TITLE": 900,
        "RESULT_BUBBLEHELP": 901, "BFM_CURSORINFO_REMOVE": 9001, "IMAGERESULT_OK": 0,
    }.items():
        setattr(module, name, value)

    module.EventAdd = lambda: None
    module.CallCommand = lambda *args: None
    module.DrawViews = lambda *args: None

    bitmaps = types.ModuleType("c4d.bitmaps")

    class BaseBitmap:
        def InitWith(self, path):
            return (0, None)

    bitmaps.BaseBitmap = BaseBitmap
    module.bitmaps = bitmaps

    plugins = types.ModuleType("c4d.plugins")

    class ToolData:
        pass

    plugins.ToolData = ToolData
    plugins.GeLoadString = lambda symbol: ""
    plugins.RegisterToolPlugin = lambda *args, **kwargs: True
    module.plugins = plugins

    gui = types.ModuleType("c4d.gui")
    gui.StatusSetText = lambda text: Recorded.append(text)
    module.gui = gui

    return module


Recorded = []


def load_plugin():
    C4D = build_c4d()
    sys.modules["c4d"] = C4D
    sys.modules["c4d.bitmaps"] = C4D.bitmaps
    sys.modules["c4d.plugins"] = C4D.plugins
    sys.modules["c4d.gui"] = C4D.gui

    loader = SourceFileLoader("splineextrude_mod",
                              os.path.join(PLUGIN_DIR, "splineextrude.pyp"))
    spec = importlib.util.spec_from_loader("splineextrude_mod", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)  # __name__ != "__main__" -> no registration
    return module, C4D


PLUGIN, C4D = load_plugin()
PLUGIN.DEBUG_LOG = os.path.join(tempfile.gettempdir(), "splineextrude-test-debug.log")
GEOM = sys.modules["splineextrude_geometry"]


class GizmoTests(unittest.TestCase):
    def setUp(self):
        self.spline = SplineObject([(0, 0, 0), (10, 0, 0), (20, 0, 0), (30, 0, 0)],
                                   [(4, False)])
        self.spline.selection = {1, 2}
        self.doc = Doc(self.spline, C4D.Mpoints)
        self.bd = BaseDraw()
        self.tool = PLUGIN.SplineExtrudeTool()

    def test_gizmo_sits_on_the_segment_midpoint_with_pixel_sized_axes(self):
        gizmo = self.tool._gizmo(self.doc, self.bd)
        self.assertEqual(gizmo["origin"], Vector(15, 0, 0))
        self.assertAlmostEqual(gizmo["length"], PLUGIN.AXIS_PIXELS, places=6)

    def test_gizmo_is_absent_without_a_valid_pair(self):
        self.spline.selection = {0, 2}
        self.assertIsNone(self.tool._gizmo(self.doc, self.bd))
        self.spline.selection = {1}
        self.assertIsNone(self.tool._gizmo(self.doc, self.bd))

    def test_object_mode_uses_the_spline_basis(self):
        self.doc._world = False
        gizmo = self.tool._gizmo(self.doc, self.bd)
        self.assertEqual(gizmo["axes"][0], Vector(1, 0, 0))

    def test_draw_issues_three_axes_and_four_squares(self):
        self.assertEqual(self.tool.Draw(self.doc, None, self.bd, None, None, 0),
                         C4D.TOOLDRAW_NONE)
        self.assertEqual(len(self.bd.lines), 12)   # shaft + 3 arrowhead strokes per axis
        self.assertEqual(len(self.bd.polygons), 4)  # three planes + the free square


class PickTests(unittest.TestCase):
    def setUp(self):
        self.spline = SplineObject([(0, 0, 0), (10, 0, 0), (20, 0, 0)], [(3, False)])
        self.spline.selection = {0, 1}
        self.doc = Doc(self.spline, C4D.Mpoints)
        self.bd = BaseDraw()
        self.tool = PLUGIN.SplineExtrudeTool()
        self.gizmo = self.tool._gizmo(self.doc, self.bd)
        self.origin = self.gizmo["origin"]

    def test_centre_square_picks_free_move(self):
        self.assertEqual(self.tool._hit(self.origin.x, self.origin.y, self.bd, self.gizmo),
                         "free")

    def test_axis_shaft_picks_that_axis(self):
        point = self.origin + Vector(self.gizmo["length"] * 0.8, 0, 0)
        self.assertEqual(self.tool._hit(point.x, point.y, self.bd, self.gizmo), "x")
        point = self.origin + Vector(0, self.gizmo["length"] * 0.8, 0)
        self.assertEqual(self.tool._hit(point.x, point.y, self.bd, self.gizmo), "y")

    def test_empty_space_picks_nothing(self):
        self.assertIsNone(self.tool._hit(self.origin.x + 400, self.origin.y + 400,
                                         self.bd, self.gizmo))


class OffsetTests(unittest.TestCase):
    def setUp(self):
        self.spline = SplineObject([(0, 0, 0), (10, 0, 0), (20, 0, 0)], [(3, False)])
        self.spline.selection = {0, 1}
        self.doc = Doc(self.spline, C4D.Mpoints)
        self.bd = BaseDraw()
        self.tool = PLUGIN.SplineExtrudeTool()
        self.gizmo = self.tool._gizmo(self.doc, self.bd)
        self.start = Vector(100, 100, 0)

    def _offset(self, handle, dx, dy):
        return self.tool._offset(self.bd, self.gizmo, handle, (100, 100), self.start, dx, dy)

    def test_axis_drag_projects_onto_that_axis_only(self):
        self.assertEqual(self._offset("x", 25, 40), Vector(25, 0, 0))
        self.assertEqual(self._offset("y", 25, 40), Vector(0, 40, 0))
        self.assertEqual(self._offset("z", 25, 40), Vector(0, 0, 0))

    def test_free_drag_uses_the_view_plane(self):
        self.assertEqual(self._offset("free", 25, 40), Vector(25, 40, 0))

    def test_plane_drag_drops_the_normal_component(self):
        self.assertEqual(self._offset("xy", 25, 40), Vector(25, 40, 0))
        self.assertEqual(self._offset("yz", 25, 40), Vector(0, 40, 0))


class HostWriteTests(unittest.TestCase):
    def setUp(self):
        self.spline = SplineObject([(0, 0, 0), (10, 0, 0), (20, 0, 0), (30, 0, 0)],
                                   [(4, False)], tangents=[
                                       (Vector(0, 1, 0), Vector(0, -1, 0)),
                                       (Vector(0, 2, 0), Vector(0, -2, 0)),
                                       (Vector(0, 3, 0), Vector(0, -3, 0)),
                                       (Vector(0, 4, 0), Vector(0, -4, 0))])
        self.spline.selection = {1, 2}
        self.doc = Doc(self.spline, C4D.Mpoints)
        self.tool = PLUGIN.SplineExtrudeTool()

    def test_plan_reads_points_segments_tangents_and_selection(self):
        op, points, segments, tangents, selection = self.tool._plan(self.doc)
        self.assertIs(op, self.spline)
        self.assertEqual(len(points), 4)
        self.assertEqual(segments, [(4, False)])
        self.assertEqual(tangents[1], (Vector(0, 2, 0), Vector(0, -2, 0)))
        self.assertEqual(selection, [1, 2])

    def test_write_spline_grows_the_host_object_and_keeps_tangents(self):
        op, points, segments, tangents, selection = self.tool._plan(self.doc)
        new_points, new_segments, new_tangents, created = GEOM.extrude(
            points, segments, selection, tangents)[:4]
        self.assertTrue(PLUGIN._write_spline(op, new_points, new_segments, new_tangents))
        self.assertEqual(op.GetPointCount(), 6)
        self.assertEqual(op.GetSegment(0), {"cnt": 6, "closed": False})
        self.assertEqual(op.GetTangent(created[0]), {"vl": Vector(0, 0, 0),
                                                     "vr": Vector(0, -2, 0)})
        self.assertEqual(op.GetTangent(1), {"vl": Vector(0, 2, 0), "vr": Vector(0, 0, 0)})

    def test_selection_moves_to_the_new_points(self):
        op, points, segments, tangents, selection = self.tool._plan(self.doc)
        new_points, new_segments, new_tangents, created = GEOM.extrude(
            points, segments, selection, tangents)[:4]
        PLUGIN._write_spline(op, new_points, new_segments, new_tangents)
        PLUGIN._select_only(op, created)
        self.assertEqual(op.selection, {2, 3})

    def test_explain_pushes_a_reason_when_the_pair_is_wrong(self):
        self.spline.selection = {0, 2}
        Recorded.clear()
        self.tool._explain(self.doc)
        self.assertTrue(Recorded and "neighbours" in Recorded[-1], Recorded)


class NoSegmentSpline(SplineObject):
    """An editable spline that reports no segment table at all.

    Seen on a converted Rectangle: `GetSegmentCount() == 0` with six points, which is a
    single run of points, not "nothing to extrude".
    """

    def __init__(self, points, closed=False):
        super().__init__(points, [(len(points), closed)])
        self._closed = closed

    def GetSegmentCount(self):
        return 0

    def GetSegment(self, index):
        raise IndexError(index)

    def IsClosed(self):
        return self._closed


class ListSelection:
    """What the host returned for a converted spline: per-point flags, no IsSelected."""

    def __init__(self, values):
        self.values = list(values)

    def GetAll(self, maximum):
        return list(self.values)

    def DeselectAll(self):
        self.values = []

    def Select(self, index):
        self.values.append(index)


class PerPointSelection(ListSelection):
    """A selection that answers per point, as the SDK says it should."""

    def __init__(self, values, selected):
        super().__init__(values)
        self.selected = set(selected)

    def IsSelected(self, index):
        return index in self.selected


class SelectionSpline(SplineObject):
    def __init__(self, points, segments, select):
        super().__init__(points, segments)
        self._select = select

    def GetPointS(self):
        return self._select


class HostQuirkTests(unittest.TestCase):
    """The host behaviours the live runs exposed."""

    def test_missing_segment_table_means_one_run_not_nothing(self):
        spline = NoSegmentSpline([(0, 0, 0), (10, 0, 0), (10, 10, 0)])
        spline.selection = {0, 1}
        doc = Doc(spline, C4D.Mpoints)
        tool = PLUGIN.SplineExtrudeTool()

        _op, _points, segments, _tangents, selection = tool._plan(doc)
        self.assertEqual(segments, [(3, False)])
        self.assertEqual(selection, [0, 1])
        gizmo = tool._gizmo(doc, BaseDraw())
        self.assertIsNotNone(gizmo)
        self.assertEqual(gizmo["origin"], Vector(5, 0, 0))

    def test_closed_implicit_segment_still_wraps(self):
        spline = NoSegmentSpline([(0, 0, 0), (10, 0, 0), (10, 10, 0)], closed=True)
        spline.selection = {0, 2}
        doc = Doc(spline, C4D.Mpoints)
        tool = PLUGIN.SplineExtrudeTool()

        self.assertEqual(tool._plan(doc)[2], [(3, True)])
        self.assertIsNotNone(tool._gizmo(doc, BaseDraw()))

    def test_per_point_flag_list_is_read_as_flags_not_indices(self):
        # [0, 0, 0, 0, 1, 1] on six points is the last two points, not points 0 and 1.
        points = [(0, 0, 0), (10, 0, 0), (20, 0, 0), (30, 0, 0), (40, 0, 0), (50, 0, 0)]
        spline = SelectionSpline(points, [(6, False)], ListSelection([0, 0, 0, 0, 1, 1]))
        doc = Doc(spline, C4D.Mpoints)
        tool = PLUGIN.SplineExtrudeTool()

        self.assertEqual(tool._plan(doc)[4], [4, 5])
        gizmo = tool._gizmo(doc, BaseDraw())
        self.assertEqual(gizmo["origin"], Vector(45, 0, 0))

    def test_per_point_query_wins_over_the_list(self):
        points = [(0, 0, 0), (10, 0, 0), (20, 0, 0), (30, 0, 0), (40, 0, 0), (50, 0, 0)]
        select = PerPointSelection([0, 0, 0, 0, 1, 1], selected={4})
        spline = SelectionSpline(points, [(6, False)], select)

        self.assertEqual(PLUGIN._read_selection(spline, 6), [4])

    def test_flag_list_rescues_a_silent_per_point_query(self):
        # A per-point query that answers "nothing selected" must not hide a real flag list.
        points = [(0, 0, 0), (10, 0, 0), (20, 0, 0), (30, 0, 0), (40, 0, 0), (50, 0, 0)]
        select = PerPointSelection([0, 0, 0, 0, 1, 1], selected=set())
        spline = SelectionSpline(points, [(6, False)], select)

        self.assertEqual(PLUGIN._read_selection(spline, 6), [4, 5])

    def test_index_style_selection_still_works(self):
        points = [(0, 0, 0), (10, 0, 0), (20, 0, 0), (30, 0, 0), (40, 0, 0), (50, 0, 0)]
        spline = SelectionSpline(points, [(6, False)], ListSelection([4, 5]))
        doc = Doc(spline, C4D.Mpoints)
        tool = PLUGIN.SplineExtrudeTool()

        self.assertEqual(tool._plan(doc)[4], [4, 5])

    def test_segment_table_that_does_not_add_up_falls_back_to_one_run(self):
        spline = SplineObject([(0, 0, 0), (1, 0, 0), (2, 0, 0),
                               (3, 0, 0), (4, 0, 0), (5, 0, 0)], [(4, False)])
        spline.selection = {1, 2}
        doc = Doc(spline, C4D.Mpoints)
        tool = PLUGIN.SplineExtrudeTool()

        self.assertEqual(tool._plan(doc)[2], [(6, False)])

    def test_out_of_range_selection_entries_are_dropped(self):
        spline = SelectionSpline([(0, 0, 0), (10, 0, 0)], [(2, False)],
                                 ListSelection([0, 7, 1, 99]))
        doc = Doc(spline, C4D.Mpoints)
        tool = PLUGIN.SplineExtrudeTool()

        self.assertEqual(tool._plan(doc)[4], [0, 1])


if __name__ == "__main__":
    unittest.main()
