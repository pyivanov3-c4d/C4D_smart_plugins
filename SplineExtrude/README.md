# Spline Extrude

Cinema 4D 2027 Python **tool** plugin. Select two neighbouring points on an editable spline,
press the tool's hotkey, drag the Move-style manipulator: that segment is duplicated and pulled
out, with two new straight bridges joining it back to the spline. One drag per activation — on
release the tool hands back to Move.

Plugin ID **1070004** (local development ID; Maxon registration is required before distribution).

## Use

1. Select an editable spline, switch to **Point mode**, select exactly **two neighbouring points**
   (a segment's end pair, or two points across the seam of a closed segment).
2. Run **Spline Extrude** — assign it a hotkey in *Preferences → Customize Commands*, or use the
   Commander (Shift + C). The manipulator appears at that segment's midpoint.
3. Drag an axis arrow, a plane square or the centre square. The copy follows the mouse; the
   original points stay put.
4. Release — the edit is committed and the tool switches to **Move**.
   **Escape** during the drag (or a click with no movement) restores the spline exactly.

The manipulator follows Cinema 4D's **World/Object** toggle, exactly like Move: world axes in World
mode, the spline's own axes in Object mode. Sizing is in screen pixels, so it stays 92 px long at
any zoom.

## What the geometry does

For a selected pair `P_a`, `P_b` the points become

```
... P_a — Q_a — Q_b — P_b ...
```

`Q_a`, `Q_b` are copies of the originals and are the points the manipulator moves. Both bridges
(`P_a–Q_a`, `Q_b–P_b`) are forced straight by zeroing the four tangent handles that govern them,
while `Q_a–Q_b` inherits the original segment's tangents — so the extruded piece is the same curve,
displaced, not a flattened copy.

The whole edit is one undo step. Nothing is calculated beyond a handful of points, so the bottom-left
status bar carries the instructions and the refusal messages instead of a progress bar (the progress
rule applies to measurable work; this tool has none).

## Limits (v1.0.1)

- **Editable splines only.** A spline primitive (an `Ospline` generator) is refused with
  "select an editable spline" — convert it first (C / *Make Editable*).
- **Exactly two points**, both on the **same** segment. More points, non-neighbours, or points from
  two segments are refused with a reason in the status bar.
- **A spline with no segment table is one run of points.** A converted Rectangle reports
  `GetSegmentCount() == 0` with its points present; that is treated as a single segment closed or
  open per `IsClosed()`, not as "nothing to extrude". A segment table that does not add up to the
  point count falls back the same way.
- **The point selection can arrive as flags, not indices.** On that same spline `GetAll()` returned
  `[0, 0, 0, 0, 1, 1]` for six points — the last two selected, not "points 0 and 1". The tool asks
  per point (`IsSelected`) first, then decodes a full-length 0/1 list as flags, and only then trusts
  a list as indices.
- **The spline type is preserved** — linear stays linear, Bézier keeps its curves. On Bézier splines
  the two new bridges are straight by design (see above); if you want a curved bridge, that is a
  separate option and not implemented.
- **Non-uniform parent scale** is not compensated: the manipulator is drawn in world space from the
  object's matrix, so a scaled parent stretches the gizmo's axes with the object, and a world-space
  drag stays a world-space distance.
- A drag shorter than 3 px counts as a mis-click: it is reverted and the tool stays active.

## Diagnostics

`splineextrude_debug.log` (next to the plugin) gets one line per distinct problem: the state the
tool was activated with, why the manipulator refused to appear, and any exception raised while
drawing. It is written on demand, never on a timer. Delete it to start a clean record.

## Files

| File | Role |
|---|---|
| `splineextrude.pyp` | host integration: `ToolData` (manipulator drawing, picking, drag, undo) + registration |
| `splineextrude_geometry.py` | pure topology maths, no `import c4d` → unit-testable offline |
| `res/icon.png`, `res/icon.svg` | 512 px icon, Mesher Pro blue `#0198FC`, transparent background |
| `res/c4d_symbols.h`, `res/strings_us`, `res/strings_en-US` | plugin name / help strings |
| `tools/make_icon.py` | regenerates both icon files |
| `tests/test_geometry.py` | 16 offline tests of the extrusion topology |
| `tests/test_tool_offline.py` | 14 offline tests of the tool itself, against a stubbed `c4d` |

## Validation

- Offline: `python -m unittest discover -s tests -p "test_*.py"` — **35 tests, all passing**.
  `test_geometry.py` covers pair validation, insertion order, the closed-seam wrap, segment counts,
  tangent straightening, absolute drag offsets and that the input list is never mutated.
  `test_tool_offline.py` stubs the `c4d` module and exercises the real plugin class: the gizmo frame,
  `Draw` (12 axis strokes, 4 squares), picking (centre / axis / plane / empty space), axis-projected
  and plane-projected drag offsets, a full read → extrude → write → reselect round trip, and the two
  host quirks found on the first live run (no segment table, duplicated point selection).
- Host: the tool **registers and activates** in Cinema 4D 2027 (verified 2026-12-04 — the plugin's
  cursor shows). The manipulator and the drag are **not yet verified live**; v1.0.1 fixes the two
  reasons the first run produced no manipulator.

## API used

`c4d.plugins.ToolData` (`InitTool`, `FreeTool`, `GetState`, `Draw`, `GetCursorInfo`, `MouseInput`),
`c4d.SplineObject.GetSegment/SetSegment/ResizeObject/GetTangent/SetTangent/GetInterpolationType`,
`c4d.PointObject.GetPointS/SetAllPoints/GetAllPoints`, `c4d.BaseDraw.WS/SW/DrawLine/DrawPolygon/
SetMatrix_Matrix/SetMatrix_Screen/SetPen`, `c4d.gui.EditorWindow.MouseDragStart/MouseDrag/
MouseDragEnd`, `c4d.CallCommand(c4d.ID_MODELING_MOVE)`.

## Version notes

- **1.0.2** — the point selection is read per point, and a full-length 0/1 list is decoded as
  flags (`[0, 0, 0, 0, 1, 1]` on six points = the last two selected). v1.0.1 had de-duplicated
  those flags into the pair 0–1, which put the manipulator on the wrong points. Selection writes
  are now non-fatal — the drag moves the created points by index, not through the UI selection.
- **1.0.1** — first live run produced no manipulator: a converted Rectangle spline reports
  `GetSegmentCount() == 0` (now read as one run of points). Added `splineextrude_debug.log` so a
  silent refusal never needs a diagnostic script again.
- **1.0.0** — first version: Move-style manipulator (3 axes, 3 planes, centre), segment extrusion
  with straight bridges and preserved curve, one undo step, Escape revert, hand-over to Move.
