# KLayout batch render of a layout to PNG (R5) - runs inside the OpenLane container:
#   klayout -zz -r render.py -rd src=<file.gds|file.def|file.odb.def> -rd out=<png>
#           [-rd lef=<a.lef,b.lef>] [-rd lyp=<layer properties>] [-rd lyt=<technology>] [-rd size=1400]
# DEF needs the LEFs (tech + cells) to show cells; GDS does not. KLayout >= 0.28 (LayoutView in batch mode).
import os
import pya

_src = globals().get("src") or ""
_out = globals().get("out") or "layout.png"
_lef = [p for p in (globals().get("lef") or "").split(",") if p]
_lyp = globals().get("lyp") or ""
_size = int(globals().get("size") or 1400)

_lyt = globals().get("lyt") or ""
opt = pya.LoadLayoutOptions()
if _lyt and os.path.exists(_lyt):
    # the PDK's KLayout technology carries the LEF/DEF -> GDS layer map, so DEF renders get the PDK colours
    _tech = pya.Technology()
    _tech.load(_lyt)
    opt = _tech.load_layout_options
if _src.lower().endswith(".def"):
    cfg = opt.lefdef_config
    cfg.lef_files = _lef
    cfg.read_lef_with_def = False
    cfg.produce_cell_outlines = True
    cfg.produce_placement_blockages = False
    opt.lefdef_config = cfg  # the getter returns a copy

view = pya.LayoutView()
view.load_layout(_src, opt, True)
if _lyp and os.path.exists(_lyp):
    view.load_layer_props(_lyp)
view.set_config("background-color", "#ffffff")
view.set_config("grid-visible", "false")
view.set_config("text-visible", "false")
view.max_hier()
view.zoom_fit()
view.save_image(_out, _size, _size)
cv = view.cellview(0)
top = cv.cell
box = top.dbbox() if top else None
print("rendered %s -> %s (%dx%d px, top cell %s, %s um)" % (
    os.path.basename(_src), _out, _size, _size, top.name if top else "?",
    ("%.1f x %.1f" % (box.width(), box.height())) if box else "?"))
