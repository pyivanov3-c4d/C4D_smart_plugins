# AssetCollect

Cinema 4D 2027 Python **command** plugin. In one silent pass it copies every linked asset of
the opened project into that project's `tex` folder and replaces all valid links with local
links. A modal statistics dialog appears at the end.

Plugin ID **1070005** (local development ID; Maxon registration is required before
distribution). Progress message plugin ID **1070006**. Version **1.0.0**.

## Use

1. Copy the `AssetCollect` folder into
   `%APPDATA%\Maxon\Maxon Cinema 4D 2027_C7F976AA\plugins\` and restart Cinema 4D.
2. Open a **saved** project.
3. Run **AssetCollect** from the Commander (Shift + C) or the Extensions menu.
4. Read the result dialog:

   ```
   AssetCollect
   8 files moved.
   3 links invalid.
   ```

`files moved` is the number of **new files written into `tex`** by this run. Files which were
already present with identical content, and files already living under `tex`, are not copied
and are not counted. `links invalid` is the number of asset references left untouched because
the source was missing/unresolvable, or because the copy or the link rewrite failed.

If the document is unsaved (no document path), AssetCollect is a strict no-op: no `tex` folder,
no scene changes, no status-bar message and no dialog.

## Behaviour

- **Silent discovery.** `GetAllAssetsNew()` is called with `allowDialogs=False`; there are no
  confirmation prompts, file pickers, missing-file dialogs or overwrite questions. The final
  `MessageDialog` is the only window.
- **Destination.** `<document folder>/tex/`. It is created when the first file is copied.
- **Local links.** Every collected reference is changed to `tex/<name>`. Cinema 4D normalizes
  filename parameters to `./tex/<name>` when read back; both spellings are accepted. Files
  already in `tex` keep their relative subfolder (`tex/sub/name`).
- **Nothing is overwritten.** An occupied `tex/name` is reused only when it is the same file or
  has identical content (SHA-256). A different file with the same basename gets `name_1.ext`,
  `name_2.ext`, ... Two identical external files share one destination.
- **Missing assets are skipped.** Their links are not changed and each occurrence adds one to
  `links invalid`.
- **No automatic scene save.** Links are changed in the opened document as one undo group.
  Copied files are not undone by Cinema 4D's Undo. Save the project after checking the result.
- **Progress.** Scanning, copying and link rewriting report to the bottom-left status bar through
  the plugin's main-thread progress handler; the status is cleared on success, error or cancel.

## How assets are found

AssetCollect merges three sources and de-duplicates by owning node and parameter/container
location:

1. **Cinema 4D's Project Asset Inspector backend** — `c4d.documents.GetAllAssetsNew` with
   `ASSETDATA_FLAG_NODOCUMENT | ASSETDATA_FLAG_MULTIPLEUSE |
   ASSETDATA_FLAG_COLLECT_NODES_ASSETS | ASSETDATA_FLAG_WITHFONTS |
   ASSETDATA_FLAG_WITHCACHES`. This covers bitmaps, movies, audio, IES, volumes, scene
   references, fonts, caches, and assets reported by Redshift, Octane and other plugins, including
   node-graph owners (`nodePath`/`nodeSpace`).
2. **All classic `DTYPE_FILENAME` parameters** on objects, tags, materials, shaders, layers,
   markers and render data. This also catches inactive/orphan shaders and plugin nodes which do
   not answer `MSG_GETALLASSETS`. `RenderData`/`BaseVideoPost` descriptions are excluded because
   their filename parameters are outputs such as `RDATA_PATH`, not input assets. Their nested
   data containers are still inspected.
3. **Every nested `BaseContainer` in every node's raw `GetDataInstance()` data**, recursively
   (12 levels). This is the fallback for third-party plugin data containers whose asset paths are
   not described parameters and are not reported by the native asset messages. Strings are
   treated as file links when they are one local path with a file extension, have no control
   characters or URL scheme, and either resolve to a real file or are an absolute file path
   that is missing.

Updates go back through the matching API: `DTYPE_FILENAME` parameters via the owner's parameter
ID, nested containers via `GetContainerInstance`/`SetString`, and node-material assets through
their Nodes API graph. A graph port is matched by its current path value before it is changed;
unsupported node spaces or ports fail safely and are counted as invalid links.

## Limits and edge cases

- `asset://`, `assetdb://` and web URLs are not localized. They are left untouched and counted
  as invalid links; this also applies to asset-browser assets whose native result is a virtual
  URL rather than a local file.
- A missing relative path found only inside an undescribed data container cannot be identified
  as a link with enough confidence, so it is ignored (not counted). Missing `DTYPE_FILENAME`
  parameters, missing native-asset entries and missing **absolute** paths in data containers
  are counted.
- Plugin data containers are heuristically scanned: an unrelated local file path stored in such
  a container can be treated as a linked item. This is intentional for exhaustive collection.
- Render-output filename parameters are not inputs and are neither copied nor retargeted.
- Files are copied before links are changed. A failed copy leaves the affected links untouched
  and counts them invalid; already copied files are not rolled back.
- The source must be accessible to the machine at collection time. Network shares and very large
  files are handled like local files, without a separate size budget.

## Files

| File | Role |
|---|---|
| `assetcollect.pyp` | `CommandData`, final modal statistics dialog, command/progress registration |
| `assetcollect_scene.py` | Cinema 4D scan, asset planning, copy stage, local link rewriting |
| `assetcollect_core.py` | pure path/heuristic/collision/copy/statistics helpers, no `c4d` import |
| `assetcollect_progress.py` | main-thread, coalesced status-bar progress (message plugin 1070006) |
| `res/icon.png`, `res/icon.svg` | 512 px folder/collect icon in Mesher Pro blue `#0198FC` |
| `tools/make_icon.py` | regenerates the PNG icon with Pillow |
| `tests/test_core.py` | offline tests for planning, collisions, copying and statistics text |
| `tests/test_scene_host.py` | real Cinema 4D 2027 host tests (run through `c4dpy.exe`) |

## Validation

Offline:

```
python -m unittest discover -s tests -p "test_core.py" -v
```

Host (Cinema 4D 2027 bundled Python):

```
"C:\Program Files\Maxon Cinema 4D 2027\c4dpy.exe" tests\test_scene_host.py
```

The host suite builds, saves and reloads a real `.c4d` project with absolute and relative
bitmaps, a missing bitmap, basename collisions, an identical existing file, an asset already
in `tex`, an orphan shader, a fake Alembic reference, a render output path, and nested plugin
data containers containing valid and missing absolute paths. It checks exact copy counts,
invalid-link counts, contents, no-overwrite behaviour, local resolution, nested-container
edits, one-undo link reversion while copied files remain, and idempotency on a second run. It
also checks that an unsaved document is a strict no-op.

Validated 2026-12-24 on this machine: **5/5 offline**, **4/4 host** (source and installed copy).
GUI registration is a startup-time check: the plugin is installed, but the running Cinema 4D
had an active external render, so the restart was deliberately left to the user.

## API used

`c4d.documents.GetAllAssetsNew`, `c4d.GenerateTexturePath`, `BaseDescription`/`GetDescription`,
`DTYPE_FILENAME`, `BaseList2D.GetDataInstance`, `BaseContainer.GetContainerInstance`/`SetString`,
`BaseMaterial.GetNodeMaterialReference`, `maxon.GraphModelInterface.GetNode` and graph
transactions/ports, `BaseDocument.StartUndo`/`AddUndo`/`EndUndo`,
`c4d.plugins.RegisterCommandPlugin`, `RegisterMessagePlugin`, `StatusSetText`/`StatusSetBar`/
`StatusSetSpin`/`StatusClear`, `gui.MessageDialog`.

## Version notes

- **1.0.0** — first version: silent discovery through native assets, described filename
  parameters and nested plugin containers; collision-safe copies into `tex`; local-link rewrite
  for classic params, plugin containers and node graphs; invalid-link accounting; final modal
  statistics; unsaved project no-op; status-bar progress.
