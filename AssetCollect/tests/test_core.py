import os
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import assetcollect_core as CORE  # noqa: E402


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="assetcollect-core-")
        self.root = Path(self.temp.name)
        (self.root / "tex").mkdir()
        (self.root / "a").mkdir()
        (self.root / "b").mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def write(self, relative, content):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return str(path)

    def test_reference_shapes(self):
        self.assertTrue(CORE.looks_like_file_reference(r"C:\assets\wood.png"))
        self.assertTrue(CORE.looks_like_file_reference(r"..\assets\wood.png"))
        self.assertTrue(CORE.looks_like_file_reference("wood.png"))
        self.assertFalse(CORE.looks_like_file_reference(""))
        self.assertFalse(CORE.looks_like_file_reference("wood.png\nsecond line"))
        self.assertFalse(CORE.looks_like_file_reference("C:\\assets\\folder\\"))
        self.assertFalse(CORE.looks_like_file_reference("https://example.com/wood.png"))
        self.assertFalse(CORE.looks_like_file_reference("asset:///wood.png"))
        self.assertFalse(CORE.looks_like_file_reference("plain text"))
        self.assertTrue(CORE.is_absolute_reference(r"C:\assets\wood.png"))
        self.assertTrue(CORE.is_absolute_reference(r"\\server\share\wood.png"))
        self.assertFalse(CORE.is_absolute_reference("tex/wood.png"))
        self.assertFalse(CORE.is_absolute_reference("https://example.com/a.png"))

    def test_plan_preserves_no_overwrite_and_reuses_identical_files(self):
        unique = self.write("a/unique.png", b"unique")
        collision = self.write("a/collision.png", b"new")
        existing_collision = self.write("tex/collision.png", b"old")
        clash_one = self.write("a/clash.png", b"one")
        clash_two = self.write("b/clash.png", b"two")
        shared = self.write("a/shared.png", b"shared")
        already = self.write("tex/sub/already.png", b"already")
        same = self.write("a/same.png", b"same")
        same_existing = self.write("tex/same.png", b"same")

        plans = CORE.build_file_plans(
            [unique, collision, clash_one, clash_two, shared, already, same],
            str(self.root / "tex"),
        )
        by_source = {plan.source: plan for plan in plans.values()}

        self.assertEqual(by_source[unique].link, "tex/unique.png")
        self.assertTrue(by_source[unique].must_copy)
        self.assertEqual(by_source[collision].link, "tex/collision_1.png")
        self.assertTrue(by_source[collision].must_copy)
        self.assertEqual(by_source[clash_one].link, "tex/clash.png")
        self.assertEqual(by_source[clash_two].link, "tex/clash_1.png")
        self.assertEqual(by_source[shared].link, "tex/shared.png")
        self.assertEqual(by_source[already].link, "tex/sub/already.png")
        self.assertFalse(by_source[already].must_copy)
        self.assertEqual(by_source[same].link, "tex/same.png")
        self.assertFalse(by_source[same].must_copy)
        self.assertFalse(by_source[collision].destination == existing_collision)
        self.assertFalse(by_source[same].destination == same_existing and by_source[same].must_copy)

    def test_identical_clashing_sources_share_one_new_destination(self):
        first = self.write("a/dup.png", b"identical")
        second = self.write("b/dup.png", b"identical")
        plans = CORE.build_file_plans([first, second], str(self.root / "tex"))
        self.assertEqual(plans[CORE.source_key(first)].link, "tex/dup.png")
        self.assertEqual(plans[CORE.source_key(second)].link, "tex/dup.png")
        self.assertIs(plans[CORE.source_key(first)], plans[CORE.source_key(second)])
        self.assertTrue(plans[CORE.source_key(first)].must_copy)

    def test_copy_never_overwrites_and_cleans_partial_output(self):
        source = self.write("a/one.bin", b"source-data")
        target = self.root / "tex" / "one.bin"
        plan = CORE.FilePlan(source, str(target), "tex/one.bin", True)
        CORE.copy_new_file(plan.source, plan.destination)
        self.assertEqual(target.read_bytes(), b"source-data")
        with self.assertRaises(FileExistsError):
            CORE.copy_new_file(source, str(target))
        self.assertEqual(target.read_bytes(), b"source-data")
        missing = str(self.root / "a" / "absent.bin")
        new_target = self.root / "tex" / "absent.bin"
        with self.assertRaises(FileNotFoundError):
            CORE.copy_new_file(missing, str(new_target))
        self.assertFalse(new_target.exists())

    def test_stats_wording(self):
        self.assertEqual(CORE.stats_lines(0, 0), "0 files moved.\n0 links invalid.")
        self.assertEqual(CORE.stats_lines(1, 2), "1 file moved.\n2 links invalid.")
        self.assertEqual(CORE.stats_lines(2, 1), "2 files moved.\n1 link invalid.")
        self.assertEqual(
            CORE.dialog_text(8, 2),
            "AssetCollect\n8 files moved.\n2 links invalid.",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
