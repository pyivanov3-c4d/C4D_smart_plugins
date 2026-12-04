"""Diagnose why SplineExtrude's manipulator does not appear.

Run this in Cinema 4D: Script Manager (Extensions → Script Manager) → File → Open… →
pick this file → Execute. Then send back the text it prints, or just say it is done:
the same report is written to `diagnose-report.txt` next to the plugin.

It changes nothing in the scene. It reads the active object the way the plugin does,
calls the plugin's own `_gizmo`/`_hit` helpers with the real editor view, and records
every exception with its traceback instead of swallowing it.
"""

import os
import traceback

import c4d

ROOT = os.path.dirname(os.path.abspath(__file__))
REPORT = os.path.join(ROOT, "diagnose-report.txt")
LINES = []


def say(text):
    LINES.append(str(text))
    print(text)


def step(title, function):
    try:
        value = function()
        say("%-34s OK   %r" % (title, value))
        return value
    except Exception:
        say("%-34s FAIL %s" % (title, traceback.format_exc().strip().replace("\n", " | ")))
        return None


def main():
    say("SplineExtrude diagnosis")
    say("plugin folder: %s" % ROOT)
    say("Cinema 4D: %s" % c4d.GetC4DVersion())

    doc = c4d.documents.GetActiveDocument()
    say("document: %s" % doc.GetDocumentName())
    say("mode: %r (Mpoints=%r)" % (doc.GetMode(), c4d.Mpoints))

    op = step("doc.GetActiveObject()", doc.GetActiveObject)
    if op is None:
        say("NOTHING SELECTED — select the spline first, then run this again.")
        return
    say("object: name=%r type=%r class=%s" % (op.GetName(), op.GetType(),
                                              type(op).__name__))
    say("is SplineObject: %r" % isinstance(op, c4d.SplineObject))
    say("is editable: %r" % (op.GetPointCount() if isinstance(op, c4d.PointObject) else None))
    step("op.GetRealSpline()", lambda: op.GetRealSpline())
    step("point count", op.GetPointCount)
    step("segment count", op.GetSegmentCount)
    step("segments", lambda: [op.GetSegment(i) for i in range(op.GetSegmentCount())])
    step("interpolation type", op.GetInterpolationType)
    step("tangent count", op.GetTangentCount)
    step("point selection", lambda: list(op.GetPointS().GetAll(op.GetPointCount())))

    for name in ("TOOLDRAW_NONE", "DOCUMENT_STATEW", "SPLINETYPE_BEZIER", "Mpoints",
                 "BFM_CURSORINFO_REMOVE", "ID_MODELING_MOVE"):
        say("constant %-22s %r" % (name, getattr(c4d, name, "<MISSING>")))

    # Load the plugin module exactly as Cinema 4D did, without registering it again.
    import sys
    sys.path.insert(0, ROOT)
    from importlib.machinery import SourceFileLoader
    plugin = step("load splineextrude.pyp",
                  lambda: SourceFileLoader("splineextrude_probe",
                                           os.path.join(ROOT, "splineextrude.pyp"))
                  .load_module())
    if plugin is None:
        return

    tool = plugin.SplineExtrudeTool()
    bd = step("doc.GetActiveBaseDraw()", doc.GetActiveBaseDraw)

    step("tool.GetState(doc)", lambda: tool.GetState(doc))
    step("_explain(doc) -> status", lambda: (tool._explain(doc), "see status bar"))

    plan = step("tool._plan(doc)", lambda: (
        lambda result: (result[0].GetName(), len(result[1]), result[2], result[4]))(
            tool._plan(doc)))
    if plan is None:
        say("_plan refused: this is why no manipulator appears.")
        try:
            points, segments, _tangents, selection = plugin._read_spline(op)
            say("raw read: points=%d segments=%r selection=%r"
                % (len(points), segments, selection))
            import splineextrude_geometry as geometry
            say("find_pair: %r" % (geometry.find_pair(segments, selection),))
        except Exception:
            say("raw read failed: %s" % traceback.format_exc().replace("\n", " | "))
    else:
        say("plan accepted: %r" % (plan,))
        if bd is not None:
            gizmo = step("tool._gizmo(doc, bd)", lambda: tool._gizmo(doc, bd))
            if gizmo:
                say("gizmo origin=%r length=%r" % (gizmo["origin"], gizmo["length"]))
                screen = step("bd.WS(origin)", lambda: bd.WS(gizmo["origin"]))
                if screen is not None:
                    say("screen point: %r (view size %r)" % (screen, bd.GetFrame() if hasattr(bd, "GetFrame") else "?"))
                    say("hit at gizmo centre: %r"
                        % (tool._hit(screen.x, screen.y, bd, gizmo),))

    say("done")


try:
    main()
except Exception:
    say("FATAL %s" % traceback.format_exc())
finally:
    with open(REPORT, "w", encoding="utf-8") as handle:
        handle.write("\n".join(LINES) + "\n")
    print("\nreport written to: " + REPORT)
