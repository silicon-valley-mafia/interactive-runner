"""Unit tests for profiles/sim/bin/vcdwave.py (parser, signal pick, time window); rendering is checked in the
selftest `sim` job where matplotlib is installed."""
import importlib.util
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SPEC = importlib.util.spec_from_file_location("vcdwave", os.path.join(HERE, "..", "profiles", "sim", "bin", "vcdwave.py"))
vw = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(vw)

VCD = """$timescale 1ps $end
$scope module tb $end
$var reg 1 ! clk $end
$var wire 4 # q [3:0] $end
$scope module dut $end
$var reg 4 # q [3:0] $end
$var wire 1 % en $end
$upscope $end
$upscope $end
$enddefinitions $end
#0
$dumpvars
0!
bx #
z%
$end
#5000
1!
b0 #
#10000
0!
b101 #
1%
"""


class VcdWave(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".vcd")
        with os.fdopen(fd, "w") as fh:
            fh.write(VCD)

    def tearDown(self):
        os.unlink(self.path)

    def test_parse(self):
        ts_sec, ts_text, vars_, ch, last = vw.parse(self.path)
        self.assertEqual(ts_text, "1ps")
        self.assertAlmostEqual(ts_sec, 1e-12)
        self.assertEqual(last, 10000)
        self.assertEqual([v.path for v in vars_], ["tb.clk", "tb.q", "tb.dut.q", "tb.dut.en"])
        self.assertEqual(ch["#"], [(0, "x"), (5000, "0"), (10000, "101")])
        self.assertEqual(ch["%"], [(0, "z"), (10000, "1")])

    def test_pick_default_is_top_scope(self):
        _, _, vars_, _, _ = vw.parse(self.path)
        sigs, cut = vw.pick(vars_, [])
        self.assertEqual([s.path for s in sigs], ["tb.clk", "tb.q"])
        self.assertFalse(cut)

    def test_pick_suffix_and_shallowest(self):
        _, _, vars_, _, _ = vw.parse(self.path)
        sigs, _ = vw.pick(vars_, ["q", "dut.q", "en"])
        self.assertEqual([s.path for s in sigs], ["tb.q", "tb.dut.q", "tb.dut.en"])

    def test_pick_unknown_exits_2(self):
        _, _, vars_, _, _ = vw.parse(self.path)
        with self.assertRaises(SystemExit) as cm:
            vw.pick(vars_, ["nosuch"])
        self.assertEqual(cm.exception.code, 2)

    def test_time_units(self):
        self.assertEqual(vw.parse_time("20ns", 1e-12, 0), 20000)
        self.assertEqual(vw.parse_time("150", 1e-12, 0), 150)
        self.assertEqual(vw.parse_time("", 1e-12, 7), 7)
        with self.assertRaises(SystemExit):
            vw.parse_time("abc", 1e-12, 0)

    def test_segments_and_labels(self):
        _, _, _, ch, _ = vw.parse(self.path)
        self.assertEqual(vw.segments(ch["#"], 2000, 12000), [(2000, 5000, "x"), (5000, 10000, "0"), (10000, 12000, "101")])
        self.assertEqual(vw.label("101", 4), "5")
        self.assertEqual(vw.label("11111111", 8), "FF")
        self.assertEqual(vw.label("xx", 2), "x")
        self.assertEqual(vw.display_unit(0, 40000, 1e-12)[0], "ns")


if __name__ == "__main__":
    unittest.main()
