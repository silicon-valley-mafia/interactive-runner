# Negative control for `ol kdrc` (self-test): copy a GDS and add ONE metal1 shape that breaks a rule, so a DRC
# that reports 0 can be told apart from a DRC that checks nothing.
#   klayout -zz -r inject_drc.py -rd src=in.gds -rd out=bad.gds [-rd layer=68/20] [-rd width=0.07]
# sky130: met1 drawing = 68/20, rule m1.1 = minimum width 0.14 um -> a 0.07 um wide shape must be reported.
import pya

_src = globals()["src"]
_out = globals()["out"]
_l, _d = (globals().get("layer") or "68/20").split("/")
_w = float(globals().get("width") or 0.07)
ly = pya.Layout()
ly.read(_src)
top = ly.top_cell()
li = ly.layer(int(_l), int(_d))
top.shapes(li).insert(pya.DBox(5.0, 5.0, 5.0 + _w, 7.0))
ly.write(_out)
print("injected a %.3f um wide shape on %s/%s at (5,5) into %s -> %s" % (_w, _l, _d, top.name, _out))
