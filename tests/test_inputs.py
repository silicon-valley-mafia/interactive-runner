"""Unit tests for irun.sync_inputs (session branch in/ -> work directory, docs/PRIVACY.md)."""
import os, shutil, sys, tempfile, unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "worker"))
import irun  # noqa: E402


class TestSyncInputs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.src, self.dst = os.path.join(self.tmp, "in"), os.path.join(self.tmp, "work")
        os.makedirs(os.path.join(self.src, "rtl"))
        os.makedirs(self.dst)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, path, text):
        with open(path, "w") as f:
            f.write(text)

    def test_missing_in_folder_is_zero(self):
        self.assertEqual(irun.sync_inputs(os.path.join(self.tmp, "nope"), self.dst), 0)

    def test_copies_tree_and_overwrites(self):
        self.write(os.path.join(self.src, "tb.v"), "new tb")
        self.write(os.path.join(self.src, "rtl", "a.v"), "module a; endmodule")
        self.write(os.path.join(self.dst, "tb.v"), "old tb")
        self.assertEqual(irun.sync_inputs(self.src, self.dst), 2)
        with open(os.path.join(self.dst, "tb.v")) as f:
            self.assertEqual(f.read(), "new tb")
        self.assertTrue(os.path.isfile(os.path.join(self.dst, "rtl", "a.v")))

    def test_symlinks_are_skipped(self):
        secret = os.path.join(self.tmp, "secret.txt")
        self.write(secret, "runner file")
        os.symlink(secret, os.path.join(self.src, "link.v"))
        os.symlink(self.tmp, os.path.join(self.src, "linkdir"))
        self.write(os.path.join(self.src, "ok.v"), "x")
        self.assertEqual(irun.sync_inputs(self.src, self.dst), 1)
        self.assertFalse(os.path.exists(os.path.join(self.dst, "link.v")))
        self.assertFalse(os.path.exists(os.path.join(self.dst, "linkdir")))

    def test_symlink_in_workdir_is_replaced_not_followed(self):
        outside = os.path.join(self.tmp, "outside.txt")
        self.write(outside, "keep")
        os.symlink(outside, os.path.join(self.dst, "tb.v"))
        self.write(os.path.join(self.src, "tb.v"), "new")
        irun.sync_inputs(self.src, self.dst)
        with open(outside) as f:
            self.assertEqual(f.read(), "keep")
        self.assertFalse(os.path.islink(os.path.join(self.dst, "tb.v")))


if __name__ == "__main__":
    unittest.main()
