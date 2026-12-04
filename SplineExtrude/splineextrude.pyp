"""Spline Extrude — pull a selected spline segment out with a Move-style manipulator.

Select two neighbouring points of an editable spline in Point mode, then run this tool
(assign it a hotkey). A Move-like manipulator appears at that segment. Drag an axis, a
plane square or the centre square: the segment is duplicated and the copy follows the
mouse, with two new straight bridges joining it back to the spline. Release commits the
edit and the tool hands back to Move — one drag per activation. Escape during the drag
puts the spline back exactly as it was.

The topology maths lives in `splineextrude_geometry.py` (no `import c4d`, unit-tested
offline). This file only reads and writes the host object and draws the manipulator.
"""

import math
import os
import sys
import time
import traceback

import c4d
from c4d import bitmaps, plugins

ROOT = os.path.dirname(__file__)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import splineextrude_geometry as geom  # noqa: E402

PLUGIN_ID = 1070004
PLUGIN_NAME = "Spline Extrude"
PLUGIN_HELP = ("Select two neighbouring points of an editable spline, then drag the "
               "manipulator to extrude that segment.")
IDS_PLUGIN_NAME = 10000
IDS_PLUGIN_HELP = 10001

# Manipulator sizing, in screen pixels, so it keeps its size at any zoom.
AXIS_PIXELS = 92.0
HEAD_PIXELS = 15.0
PLANE_PIXELS = 30.0
CENTER_PIXELS = 11.0
HIT_PIXELS = 9.0
DRAG_PIXELS = 3.0

COLOR_X = c4d.Vector(0.92, 0.26, 0.26)
COLOR_Y = c4d.Vector(0.30, 0.84, 0.36)
COLOR_Z = c4d.Vector(0.30, 0.56, 1.00)
COLOR_PLANE = c4d.Vector(0.70, 0.72, 0.78)
COLOR_FREE = c4d.Vector(0.86, 0.86, 0.90)
COLOR_HOT = c4d.Vector(1.00, 0.94, 0.15)

AXIS_KEYS = ("x", "y", "z")
PLANE_KEYS = ("xy", "yz", "zx")
PLANE_AXES = {"xy": (0, 1), "yz": (1, 2), "zx": (2, 0)}
PLANE_NORMAL = {"xy": 2, "yz": 0, "zx": 1}


def _unit(vector):
    length = vector.GetLength()
    return vector / length if length > 1e-10 else None


def _status(text):
    try:
        c4d.gui.StatusSetText(text)
    except Exception:  # noqa: BLE001 - a status line must never break the tool
        pass


def _load_string(symbol, fallback):
    try:
        text = plugins.GeLoadString(symbol)
    except Exception:  # noqa: BLE001
        text = None
    return text or fallback


DEBUG_LOG = os.path.join(ROOT, "splineextrude_debug.log")
_LOGGED = set()


def _log(text):
    """One line per distinct problem, in a file next to the plugin.

    A tool that silently does nothing is the worst failure mode there is: the status bar
    is easy to miss and the Python console is not where anyone looks. Every refusal and
    every exception that reaches the viewport lands here once.
    """
    if text in _LOGGED:
        return
    _LOGGED.add(text)
    try:
        with open(DEBUG_LOG, "a", encoding="utf-8") as handle:
            handle.write("%s  %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), text))
    except Exception:  # noqa: BLE001 - logging must never break the tool
        pass


def _read_selection(op, count):
    """Selected point indices.

    The host does not always answer with indices: on a converted spline `GetAll()` came
    back as one flag per point — `[0, 0, 0, 0, 1, 1]` on six points means the last two
    are selected, not "points 0 and 1". So ask per point first, then decode the list, and
    only then trust it as a list of indices.
    """
    select = op.GetPointS()
    if select is None:
        return []

    per_point = None
    try:
        per_point = [index for index in range(count) if select.IsSelected(index)]
    except Exception:  # noqa: BLE001 - not every host object answers per point
        per_point = None

    raw = None
    try:
        raw = [int(value) for value in select.GetAll(count)]
    except Exception:  # noqa: BLE001
        raw = None

    if per_point:
        return per_point
    if raw is not None and len(raw) == count and all(value in (0, 1) for value in raw):
        flags = [index for index, value in enumerate(raw) if value]
        if flags:
            return flags
    if per_point is not None:
        return []
    if raw is None:
        return []

    picked = []
    for value in raw:
        if 0 <= value < count and value not in picked:
            picked.append(value)
    return sorted(picked)


def _read_spline(op):
    """(points, segments, tangents, selection) of an editable spline object.

    One host quirk is normalised here, seen on a converted Rectangle spline: an editable
    spline can report **no segment table at all** (`GetSegmentCount() == 0`), which means
    one run of points rather than "nothing to extrude".
    """
    count = op.GetPointCount()
    points = op.GetAllPoints()

    segments = []
    for index in range(op.GetSegmentCount()):
        segment = op.GetSegment(index)
        if isinstance(segment, dict):
            segments.append((int(segment["cnt"]), bool(segment["closed"])))
        else:  # older hosts return a bare count and keep closure on the spline
            segments.append((int(segment), bool(op.IsClosed())))
    if not segments or sum(cnt for cnt, _closed in segments) != count:
        # No table at all, or a table that does not account for the points present.
        segments = [(count, bool(op.IsClosed()))]

    selection = _read_selection(op, count)

    tangents = None
    if op.GetInterpolationType() == c4d.SPLINETYPE_BEZIER and op.GetTangentCount() == count:
        tangents = []
        for index in range(count):
            tangent = op.GetTangent(index)
            tangents.append((tangent["vl"], tangent["vr"]))
    return points, segments, tangents, selection


def _write_spline(op, points, segments, tangents):
    """Push a whole spline state back onto the object. False if the host refuses it."""
    if not op.ResizeObject(len(points), len(segments)):
        return False
    for index, (count, closed) in enumerate(segments):
        op.SetSegment(index, int(count), bool(closed))
    op.SetAllPoints(list(points))
    if tangents is not None:
        for index, (left, right) in enumerate(tangents):
            op.SetTangent(index, left, right)
    op.Message(c4d.MSG_UPDATE)
    return True


def _write_points(op, points):
    op.SetAllPoints(list(points))
    op.Message(c4d.MSG_UPDATE)


def _select_only(op, indices):
    """Move the point selection onto the extruded pair; never fatal if the host refuses."""
    try:
        selection = op.GetPointS()
        selection.DeselectAll()
        for index in indices:
            selection.Select(int(index))
        op.Message(c4d.MSG_UPDATE)
    except Exception as error:  # noqa: BLE001
        _log("selection not updated: %r" % (error,))


def _point_segment_distance(px, py, ax, ay, bx, by):
    vx, vy = bx - ax, by - ay
    length_sq = vx * vx + vy * vy
    if length_sq < 1e-6:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy) / length_sq))
    return math.hypot(px - ax - t * vx, py - ay - t * vy)


class SplineExtrudeTool(plugins.ToolData):
    """The one-shot spline-segment extrusion tool."""

    _hover = None
    _drag = None
    _hover_view = None
    _hover_object = None

    # ---------------------------------------------------------------- lifecycle

    def GetState(self, doc):
        return c4d.CMD_ENABLED

    def InitTool(self, doc, data, bt):
        self._hover = None
        self._drag = None
        self._hover_view = None
        self._hover_object = None
        _log("init: " + self._describe(doc))
        self._explain(doc)
        return True

    def FreeTool(self, doc, data):
        self._hover = None
        self._drag = None
        self._hover_view = None
        self._hover_object = None

    # ------------------------------------------------------------------ helpers

    def _describe(self, doc):
        """One line of state, for the debug log — what the host actually handed over."""
        try:
            op = doc.GetActiveObject()
            if op is None:
                return "no active object, mode=%r" % (doc.GetMode(),)
            if not isinstance(op, c4d.SplineObject):
                return "active %r type=%r is not an editable spline, mode=%r" % (
                    op.GetName(), op.GetType(), doc.GetMode())
            points, segments, tangents, selection = _read_spline(op)
            try:
                raw = repr(op.GetPointS().GetAll(len(points)))
            except Exception:  # noqa: BLE001
                raw = "<unreadable>"
            return ("object=%r type=%r points=%d segments=%r closed=%r tangents=%r "
                    "selection=%r raw=%s mode=%r" % (
                        op.GetName(), op.GetType(), len(points), segments, op.IsClosed(),
                        None if tangents is None else len(tangents), selection, raw,
                        doc.GetMode()))
        except Exception:  # noqa: BLE001
            return "describe failed: " + traceback.format_exc().replace("\n", " | ")

    def _spline(self, doc):
        """The active editable spline, or None."""
        op = doc.GetActiveObject()
        if op is None or not isinstance(op, c4d.SplineObject):
            return None
        return op

    def _plan(self, doc):
        """(op, points, segments, tangents, selection) when the selection can extrude."""
        op = self._spline(doc)
        if op is None:
            return None
        points, segments, tangents, selection = _read_spline(op)
        geom.find_pair(segments, selection)  # raises ExtrudeError
        return op, points, segments, tangents, selection

    def _explain(self, doc):
        """Tell the user, in the status bar, how to use the tool or why it cannot act."""
        op = self._spline(doc)
        if op is None:
            _status("%s: select an editable spline in Point mode." % PLUGIN_NAME)
            return
        if doc.GetMode() != c4d.Mpoints:
            _status("%s: switch to Point mode and select two neighbouring points." % PLUGIN_NAME)
            return
        try:
            self._plan(doc)
        except geom.ExtrudeError as error:
            _status("%s: %s" % (PLUGIN_NAME, error))
            return
        except Exception:  # noqa: BLE001
            _status("%s: this spline cannot be read." % PLUGIN_NAME)
            return
        _status("%s: drag the manipulator to extrude the segment." % PLUGIN_NAME)

    def _gizmo(self, doc, bd):
        """World-space manipulator frame, or None when there is nothing to act on."""
        try:
            op, points, segments, _tangents, selection = self._plan(doc)
        except Exception as error:  # noqa: BLE001
            _log("no manipulator: %s: %s" % (type(error).__name__, error))
            return None
        middle = geom.segment_midpoint(points, segments, selection)

        matrix = op.GetMg()
        origin = matrix * middle
        if doc[c4d.DOCUMENT_STATEW]:
            axes = (c4d.Vector(1, 0, 0), c4d.Vector(0, 1, 0), c4d.Vector(0, 0, 1))
        else:
            axes = tuple(_unit(axis) for axis in (matrix.v1, matrix.v2, matrix.v3))
            if any(axis is None for axis in axes):
                return None

        screen_origin = bd.WS(origin)
        pixels_per_unit = 0.0
        for axis in axes:
            probe = bd.WS(origin + axis)
            pixels_per_unit = max(pixels_per_unit,
                                  math.hypot(probe.x - screen_origin.x, probe.y - screen_origin.y))
        if pixels_per_unit < 1e-6:
            return None

        return {
            "origin": origin,
            "axes": axes,
            "length": AXIS_PIXELS / pixels_per_unit,
            "head": HEAD_PIXELS / pixels_per_unit,
            "plane": PLANE_PIXELS / pixels_per_unit,
            "center": CENTER_PIXELS / pixels_per_unit,
            "depth": screen_origin.z,
        }

    def _hot(self, key):
        return key is not None and (key == self._drag or key == self._hover)

    def _redraw(self):
        c4d.DrawViews(c4d.DRAWFLAGS_ONLY_ACTIVE_VIEW
                      | c4d.DRAWFLAGS_NO_THREAD
                      | c4d.DRAWFLAGS_NO_ANIMATION)

    def _plane_quad(self, gizmo, key):
        """Four world-space corners of one plane handle."""
        first, second = PLANE_AXES[key]
        u, v = gizmo["axes"][first], gizmo["axes"][second]
        half = gizmo["plane"] * 0.5
        base = gizmo["origin"] + (u + v) * (gizmo["length"] * 0.22)
        return (base - u * half - v * half,
                base + u * half - v * half,
                base + u * half + v * half,
                base - u * half + v * half)

    def _center_square(self, bd, gizmo):
        """The free-move square, as screen-space corners around the projected origin."""
        centre = bd.WS(gizmo["origin"])
        half = CENTER_PIXELS * 0.5
        return (c4d.Vector(centre.x - half, centre.y - half, 0),
                c4d.Vector(centre.x + half, centre.y - half, 0),
                c4d.Vector(centre.x + half, centre.y + half, 0),
                c4d.Vector(centre.x - half, centre.y + half, 0))

    # -------------------------------------------------------------------- draw

    def Draw(self, doc, data, bd, bh, bt, flags):
        try:
            self._draw(doc, bd)
        except Exception:  # noqa: BLE001 - a draw error must not kill the viewport
            _log("draw failed: " + traceback.format_exc().replace("\n", " | "))
        return c4d.TOOLDRAW_NONE

    def _draw(self, doc, bd):
        gizmo = self._gizmo(doc, bd)
        if gizmo is None:
            return

        origin = gizmo["origin"]
        axes = gizmo["axes"]
        colors = (COLOR_X, COLOR_Y, COLOR_Z)

        bd.SetMatrix_Matrix(None, c4d.Matrix())
        for index, key in enumerate(AXIS_KEYS):
            axis = axes[index]
            tip = origin + axis * gizmo["length"]
            base = tip - axis * gizmo["head"]
            side = axes[(index + 1) % 3]
            bd.SetPen(COLOR_HOT if self._hot(key) else colors[index])
            bd.DrawLine(origin, base, 0)
            bd.DrawLine(base, tip, 0)
            bd.DrawLine(tip, base + side * (gizmo["head"] * 0.42), 0)
            bd.DrawLine(tip, base - side * (gizmo["head"] * 0.42), 0)

        bd.SetMatrix_Screen()
        for key in PLANE_KEYS:
            points = [bd.WS(corner) for corner in self._plane_quad(gizmo, key)]
            pen = COLOR_HOT if self._hot(key) else COLOR_PLANE
            bd.DrawPolygon(points, [pen] * len(points))
        pen = COLOR_HOT if self._hot("free") else COLOR_FREE
        bd.DrawPolygon(list(self._center_square(bd, gizmo)), [pen] * 4)
        bd.SetMatrix_Matrix(None, c4d.Matrix())

    # ------------------------------------------------------------------ picking

    def _hit(self, x, y, bd, gizmo):
        centre = bd.WS(gizmo["origin"])
        if math.hypot(x - centre.x, y - centre.y) <= CENTER_PIXELS * 0.9:
            return "free"

        for key in PLANE_KEYS:
            quad = [bd.WS(corner) for corner in self._plane_quad(gizmo, key)]
            quad_x = sum(point.x for point in quad) / 4.0
            quad_y = sum(point.y for point in quad) / 4.0
            if math.hypot(x - quad_x, y - quad_y) <= PLANE_PIXELS * 0.55:
                return key

        best = None
        for index, key in enumerate(AXIS_KEYS):
            tip = bd.WS(gizmo["origin"] + gizmo["axes"][index] * gizmo["length"])
            distance = _point_segment_distance(x, y, centre.x, centre.y, tip.x, tip.y)
            if best is None or distance < best[0]:
                best = (distance, key)
        if best is not None and best[0] <= HIT_PIXELS:
            return best[1]
        return None

    def GetCursorInfo(self, doc, data, bd, x, y, bc):
        if self._drag is not None:
            return True
        gizmo = self._gizmo(doc, bd)
        handle = None
        if bc.GetId() != c4d.BFM_CURSORINFO_REMOVE and gizmo is not None and x >= 0 and y >= 0:
            handle = self._hit(float(x), float(y), bd, gizmo)

        view = bd if handle is not None else None
        target = self._spline(doc) if handle is not None else None
        changed = (handle != self._hover or view != self._hover_view
                   or target != self._hover_object)
        self._hover = handle
        self._hover_view = view
        self._hover_object = target
        if handle is not None:
            bc[c4d.RESULT_BUBBLEHELP_TITLE] = PLUGIN_NAME
            if handle == "free":
                bc[c4d.RESULT_BUBBLEHELP] = "Drag to extrude freely"
            elif handle in AXIS_KEYS:
                bc[c4d.RESULT_BUBBLEHELP] = "Extrude along %s" % handle.upper()
            else:
                bc[c4d.RESULT_BUBBLEHELP] = "Extrude in the %s plane" % handle.upper()
        if changed:
            self._redraw()
        return True

    # -------------------------------------------------------------------- drag

    def _offset(self, bd, gizmo, handle, start_screen, start_point, dx, dy):
        """World offset for the drag, measured on the depth plane through the gizmo."""
        depth = gizmo["depth"]
        now = bd.SW(c4d.Vector(start_screen[0] + dx, start_screen[1] + dy, depth))
        delta = now - start_point
        if handle in AXIS_KEYS:
            axis = gizmo["axes"][AXIS_KEYS.index(handle)]
            return axis * delta.Dot(axis)
        if handle in PLANE_KEYS:
            normal = gizmo["axes"][PLANE_NORMAL[handle]]
            return delta - normal * delta.Dot(normal)
        return delta

    def MouseInput(self, doc, data, bd, win, msg):
        if msg[c4d.BFM_INPUT_CHANNEL] != c4d.BFM_INPUT_MOUSELEFT:
            return False

        try:
            op, points, segments, tangents, selection = self._plan(doc)
        except geom.ExtrudeError as error:
            _status("%s: %s" % (PLUGIN_NAME, error))
            return False
        except Exception:  # noqa: BLE001
            return False

        gizmo = self._gizmo(doc, bd)
        if gizmo is None:
            return False

        start_x = float(msg[c4d.BFM_INPUT_X])
        start_y = float(msg[c4d.BFM_INPUT_Y])
        handle = self._hit(start_x, start_y, bd, gizmo)
        if handle is None:
            return False

        snapshot = (points, segments, tangents, selection)
        start_point = bd.SW(c4d.Vector(start_x, start_y, gizmo["depth"]))

        win.MouseDragStart(c4d.KEY_MLEFT, start_x, start_y, c4d.MOUSEDRAGFLAGS_DONTHIDEMOUSE)
        self._drag = handle
        self._redraw()

        doc.StartUndo()
        keep = False
        end_result = c4d.MOUSEDRAGRESULT_ESCAPE
        try:
            doc.AddUndo(c4d.UNDOTYPE_CHANGE, op)
            new_points, new_segments, new_tangents, created = geom.extrude(
                points, segments, selection, tangents)[:4]
            if not _write_spline(op, new_points, new_segments, new_tangents):
                raise RuntimeError("the host refused the new point count")
            _select_only(op, created)
            base = list(new_points)

            total_x = 0.0
            total_y = 0.0
            while True:
                result, dx, dy, _channels = win.MouseDrag()
                if result != c4d.MOUSEDRAGRESULT_CONTINUE:
                    break
                total_x += dx
                total_y += dy
                offset = self._offset(bd, gizmo, handle, (start_x, start_y), start_point,
                                      total_x, total_y)
                _write_points(op, geom.offset_points(base, created, offset, base))
                self._redraw()
            keep = abs(total_x) >= DRAG_PIXELS or abs(total_y) >= DRAG_PIXELS
        except Exception:  # noqa: BLE001 - a failed drag must never raise into the host
            keep = False
        finally:
            try:
                end_result = win.MouseDragEnd()
            except Exception:  # noqa: BLE001
                pass
            self._drag = None
            self._hover = None
            self._hover_view = None
            self._hover_object = None
            if not keep or end_result == c4d.MOUSEDRAGRESULT_ESCAPE:
                # Nothing to keep: put the spline and its selection back untouched.
                try:
                    _write_spline(op, snapshot[0], snapshot[1], snapshot[2])
                    _select_only(op, snapshot[3])
                except Exception:  # noqa: BLE001
                    pass
            doc.EndUndo()
            self._redraw()

        if not keep or end_result == c4d.MOUSEDRAGRESULT_ESCAPE:
            _status("%s: cancelled." % PLUGIN_NAME)
            return True

        c4d.EventAdd()
        _status("%s: segment extruded." % PLUGIN_NAME)
        # One action per activation: hand the manipulator back to Move.
        try:
            c4d.CallCommand(c4d.ID_MODELING_MOVE)
        except Exception:  # noqa: BLE001
            pass
        return True


if __name__ == "__main__":
    try:
        icon = bitmaps.BaseBitmap()
        icon_path = os.path.join(ROOT, "res", "icon.png")
        if icon.InitWith(icon_path)[0] != c4d.IMAGERESULT_OK:
            print("SplineExtrude: could not load icon: " + icon_path)
            icon = None
        registered = plugins.RegisterToolPlugin(
            PLUGIN_ID,
            _load_string(IDS_PLUGIN_NAME, PLUGIN_NAME),
            0,
            icon,
            _load_string(IDS_PLUGIN_HELP, PLUGIN_HELP),
            SplineExtrudeTool(),
        )
        if not registered:
            raise RuntimeError("SplineExtrude: tool registration failed (plugin ID conflict?).")
    except BaseException:
        log_path = os.path.join(ROOT, "registration_error.log")
        with open(log_path, "w", encoding="utf-8") as log:
            log.write(traceback.format_exc())
        raise
