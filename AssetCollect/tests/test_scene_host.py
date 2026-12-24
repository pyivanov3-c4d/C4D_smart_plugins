"""Run with Cinema 4D 2027's c4dpy.exe. Exercises the real SDK."""

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import c4d  # noqa: E402
import assetcollect_core as CORE  # noqa: E402
import assetcollect_scene as SCENE  # noqa: E402


def find_shader(material, name):
    stack = []
    shader = material.GetFirstShader()
    if shader is not None:
        stack.append(shader)
    seen = set()
    while stack:
        shader = stack.pop()
        if shader in seen:
            continue
        seen.add(shader)
        if shader.GetName() == name:
            return shader
        child = shader.GetDown()
        if child is not None:
            stack.append(child)
        sibling = shader.GetNext()
        if sibling is not None:
            stack.append(sibling)
    return None


def local_link(value):
    text = value.replace("\\", "/")
    if text.startswith("./"):
        return text[2:]
    return text


class SceneHostTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="assetcollect-host-")
        self.root = Path(self.temp.name)
        for folder in ("ext", "ext1", "ext2", "tex"):
            (self.root / folder).mkdir()
        self.write("ext/unique.png", b"UNIQUE")
        self.write("ext/collision.png", b"EXTERNAL-COLLISION")
        self.write("tex/collision.png", b"ORIGINAL-COLLISION")
        self.write("ext1/clash.png", b"CLASH-ONE")
        self.write("ext2/clash.png", b"CLASH-TWO")
        self.write("ext/shared.png", b"SHARED")
        self.write("tex/already.png", b"ALREADY")
        self.write("tex/same.png", b"SAME")
        self.write("ext/same.png", b"SAME")
        self.write("ext/plugin_only.tif", b"PLUGIN-ONLY")
        self.write("ext/orphan.png", b"ORPHAN")
        self.write("ext/a.abc", b"ABC")
        self.write("ext/render.png", b"PREVIOUS-RENDER")
        self.project = self.root / "proj.c4d"
        self.doc = self.build_document()

    def tearDown(self):
        try:
            c4d.documents.KillDocument(self.doc)
        except Exception:
            pass
        self.temp.cleanup()

    def write(self, relative, content):
        path = self.root / relative
        path.write_bytes(content)
        return str(path)

    def make_shader(self, material, name, value, channel=None):
        shader = c4d.BaseShader(c4d.Xbitmap)
        shader.SetName(name)
        material.InsertShader(shader)
        shader[c4d.BITMAPSHADER_FILENAME] = value
        if channel is not None:
            material[channel] = shader
        return shader

    def build_document(self):
        doc = c4d.documents.BaseDocument()
        doc.SetDocumentPath(str(self.root))
        doc.SetDocumentName(self.project.name)

        material_one = c4d.BaseMaterial(c4d.Mmaterial)
        material_one.SetName("One")
        doc.InsertMaterial(material_one)
        self.make_shader(
            material_one, "abs", str(self.root / "ext" / "unique.png"),
            c4d.MATERIAL_COLOR_SHADER,
        )
        self.make_shader(
            material_one, "missing", str(self.root / "ext" / "missing.png"),
            c4d.MATERIAL_LUMINANCE_SHADER,
        )
        self.make_shader(
            material_one, "collision", str(self.root / "ext" / "collision.png"),
            c4d.MATERIAL_BUMP_SHADER,
        )
        self.make_shader(
            material_one, "shared", r"ext\shared.png",
            c4d.MATERIAL_ALPHA_SHADER,
        )
        self.make_shader(
            material_one, "already", "tex/already.png",
            c4d.MATERIAL_DIFFUSION_SHADER,
        )

        material_two = c4d.BaseMaterial(c4d.Mmaterial)
        material_two.SetName("Two")
        doc.InsertMaterial(material_two)
        self.make_shader(
            material_two, "clash1", str(self.root / "ext1" / "clash.png"),
            c4d.MATERIAL_COLOR_SHADER,
        )
        self.make_shader(
            material_two, "clash2", str(self.root / "ext2" / "clash.png"),
            c4d.MATERIAL_LUMINANCE_SHADER,
        )
        self.make_shader(
            material_two, "same", str(self.root / "ext" / "same.png"),
            c4d.MATERIAL_BUMP_SHADER,
        )
        # An orphan shader is in the material shader list but not in a channel.
        # It is absent from GetAllAssetsNew and must be found by description scan.
        self.make_shader(material_two, "orphan", str(self.root / "ext" / "orphan.png"))

        carrier = c4d.BaseObject(c4d.Ocube)
        carrier.SetName("PluginDataCarrier")
        doc.InsertObject(carrier)
        root = carrier.GetDataInstance()
        outer = c4d.BaseContainer()
        inner = c4d.BaseContainer()
        inner.SetString(3, str(self.root / "ext" / "plugin_only.tif"))
        inner.SetString(4, str(self.root / "ext" / "plugin_missing.png"))
        outer.SetContainer(5, inner)
        outer.SetString(9, str(self.root / "ext" / "plugin_only.tif"))
        outer.SetString(10, str(self.root / "ext" / "plugin_missing.png"))
        root.SetContainer(1234567, outer)

        alembic = c4d.BaseObject(c4d.Oalembicgenerator)
        alembic.SetName("RefAlembic")
        doc.InsertObject(alembic)
        alembic[c4d.ALEMBIC_PATH] = str(self.root / "ext" / "a.abc")

        render_data = doc.GetFirstRenderData()
        render_data[c4d.RDATA_PATH] = str(self.root / "ext" / "render.png")

        saved = c4d.documents.SaveDocument(
            doc, str(self.project), c4d.SAVEDOCUMENTFLAGS_NONE, c4d.FORMAT_C4DEXPORT
        )
        if not saved:
            raise RuntimeError("Could not save the host-test scene.")
        loaded = c4d.documents.LoadDocument(
            str(self.project),
            c4d.SCENEFILTER_OBJECTS | c4d.SCENEFILTER_MATERIALS,
        )
        if loaded is None:
            raise RuntimeError("Could not reload the host-test scene.")
        c4d.documents.KillDocument(doc)
        return loaded

    def material(self, name):
        for material in self.doc.GetMaterials():
            if material.GetName() == name:
                return material
        raise AssertionError("Material %r was not loaded." % name)

    def shader_value(self, material_name, shader_name):
        material = self.material(material_name)
        shader = find_shader(material, shader_name)
        if shader is None:
            raise AssertionError("Shader %r was not loaded." % shader_name)
        return shader[c4d.BITMAPSHADER_FILENAME]

    def test_unsaved_is_strict_noop(self):
        doc = c4d.documents.BaseDocument()
        material = c4d.BaseMaterial(c4d.Mmaterial)
        doc.InsertMaterial(material)
        self.make_shader(material, "x", str(self.root / "ext" / "unique.png"))
        self.assertIsNone(SCENE.collect_assets(doc))
        self.assertEqual(
            find_shader(material, "x")[c4d.BITMAPSHADER_FILENAME],
            str(self.root / "ext" / "unique.png"),
        )
        c4d.documents.KillDocument(doc)

    def test_collect_rewrites_all_sources_and_reports_statistics(self):
        result = SCENE.collect_assets(self.doc)
        self.assertIsNotNone(result)
        self.assertEqual(result.files_moved, 8)
        self.assertEqual(result.links_invalid, 3)
        self.assertEqual(
            result.dialog_text(),
            "AssetCollect\n8 files moved.\n3 links invalid.",
        )

        self.assertEqual(local_link(self.shader_value("One", "abs")), "tex/unique.png")
        self.assertEqual(
            self.shader_value("One", "missing"),
            str(self.root / "ext" / "missing.png"),
        )
        self.assertEqual(local_link(self.shader_value("One", "collision")), "tex/collision_1.png")
        self.assertEqual(local_link(self.shader_value("One", "shared")), "tex/shared.png")
        self.assertEqual(local_link(self.shader_value("One", "already")), "tex/already.png")
        self.assertEqual(local_link(self.shader_value("Two", "clash1")), "tex/clash.png")
        self.assertEqual(local_link(self.shader_value("Two", "clash2")), "tex/clash_1.png")
        self.assertEqual(local_link(self.shader_value("Two", "same")), "tex/same.png")
        self.assertEqual(local_link(self.shader_value("Two", "orphan")), "tex/orphan.png")

        alembic = self.doc.SearchObject("RefAlembic")
        self.assertIsNotNone(alembic)
        self.assertEqual(local_link(alembic[c4d.ALEMBIC_PATH]), "tex/a.abc")

        carrier = self.doc.SearchObject("PluginDataCarrier")
        self.assertIsNotNone(carrier)
        outer = carrier.GetDataInstance().GetContainer(1234567)
        inner = outer.GetContainer(5)
        self.assertEqual(outer.GetString(9), "tex/plugin_only.tif")
        self.assertEqual(outer.GetString(10), str(self.root / "ext" / "plugin_missing.png"))
        self.assertEqual(inner.GetString(3), "tex/plugin_only.tif")
        self.assertEqual(inner.GetString(4), str(self.root / "ext" / "plugin_missing.png"))

        expected = {
            "unique.png": b"UNIQUE",
            "collision.png": b"ORIGINAL-COLLISION",
            "collision_1.png": b"EXTERNAL-COLLISION",
            "clash.png": b"CLASH-ONE",
            "clash_1.png": b"CLASH-TWO",
            "shared.png": b"SHARED",
            "already.png": b"ALREADY",
            "same.png": b"SAME",
            "plugin_only.tif": b"PLUGIN-ONLY",
            "orphan.png": b"ORPHAN",
            "a.abc": b"ABC",
        }
        for name, content in expected.items():
            self.assertEqual((self.root / "tex" / name).read_bytes(), content, name)
        self.assertFalse((self.root / "tex" / "missing.png").exists())
        self.assertFalse((self.root / "tex" / "plugin_missing.png").exists())
        # Render output is not an input asset: it must not be copied or retargeted.
        self.assertFalse((self.root / "tex" / "render.png").exists())
        self.assertEqual(
            self.doc.GetFirstRenderData()[c4d.RDATA_PATH],
            str(self.root / "ext" / "render.png"),
        )

        # The native resolver has to agree that every valid local link exists.
        assets = []
        c4d.documents.GetAllAssetsNew(
            self.doc, False, "", c4d.ASSETDATA_FLAG_NODOCUMENT, assets
        )
        for entry in assets:
            filename = entry.get("filename", "")
            if entry.get("owner") and "missing.png" not in filename:
                self.assertTrue(entry.get("exists"), filename)

        # Run again: all files are local, so nothing is copied or rewritten.
        second = SCENE.collect_assets(self.doc)
        self.assertEqual(second.files_moved, 0)
        self.assertEqual(second.links_invalid, 3)
        self.assertEqual(second.dialog_text(), "AssetCollect\n0 files moved.\n3 links invalid.")
        self.assertEqual(local_link(self.shader_value("One", "abs")), "tex/unique.png")

    def test_all_valid_local_links_resolve_after_collection(self):
        SCENE.collect_assets(self.doc)
        for material_name, shader_name in [
            ("One", "abs"),
            ("One", "collision"),
            ("One", "shared"),
            ("One", "already"),
            ("Two", "clash1"),
            ("Two", "clash2"),
            ("Two", "same"),
            ("Two", "orphan"),
        ]:
            value = self.shader_value(material_name, shader_name)
            resolved = c4d.GenerateTexturePath(str(self.root), value, "")
            self.assertTrue(resolved and os.path.isfile(resolved), (shader_name, value, resolved))

    def test_links_revert_in_one_undo_while_copied_files_remain(self):
        SCENE.collect_assets(self.doc)
        self.assertEqual(local_link(self.shader_value("One", "abs")), "tex/unique.png")
        self.assertTrue(self.doc.DoUndo())
        self.assertEqual(
            self.shader_value("One", "abs"),
            str(self.root / "ext" / "unique.png"),
        )
        self.assertEqual(
            self.shader_value("Two", "orphan"),
            str(self.root / "ext" / "orphan.png"),
        )
        carrier = self.doc.SearchObject("PluginDataCarrier")
        self.assertEqual(
            carrier.GetDataInstance().GetContainer(1234567).GetString(9),
            str(self.root / "ext" / "plugin_only.tif"),
        )
        self.assertTrue((self.root / "tex" / "unique.png").exists())


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    test_result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not test_result.wasSuccessful():
        raise RuntimeError("AssetCollect host tests failed.")
