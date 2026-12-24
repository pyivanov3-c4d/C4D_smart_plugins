"""AssetCollect: copy project assets into tex and localize their links."""

import os
import sys
import traceback


ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import c4d  # noqa: E402
from c4d import bitmaps, gui, plugins  # noqa: E402

import assetcollect_progress as PROGRESS  # noqa: E402
import assetcollect_scene as SCENE  # noqa: E402


PLUGIN_ID = 1070005  # Local development ID; Maxon registration is needed to distribute.


class AssetCollectCommand(plugins.CommandData):
    def Execute(self, doc):
        # An unsaved project is a strict no-op: no tex folder, no dialog.
        if not SCENE.project_is_saved(doc):
            return True
        try:
            with PROGRESS.Progress() as progress:
                result = SCENE.collect_assets(doc, progress)
            if result is not None:
                gui.MessageDialog(result.dialog_text())
        except PROGRESS.Cancelled:
            pass
        except Exception as error:
            traceback.print_exc()
            gui.MessageDialog("AssetCollect could not finish:\n\n" + str(error))
        return True

    def GetState(self, doc):
        return c4d.CMD_ENABLED


if __name__ == "__main__":
    icon = bitmaps.BaseBitmap()
    if icon.InitWith(os.path.join(ROOT, "res", "icon.png"))[0] != c4d.IMAGERESULT_OK:
        icon = None
    if not plugins.RegisterCommandPlugin(
        PLUGIN_ID,
        "AssetCollect",
        0,
        icon,
        "Copy linked assets into the project's tex folder and make the links local.",
        AssetCollectCommand(),
    ):
        raise RuntimeError("AssetCollect could not register; check for plugin ID conflicts.")
    if not PROGRESS.register_progress():
        raise RuntimeError("AssetCollect progress handler could not register.")
