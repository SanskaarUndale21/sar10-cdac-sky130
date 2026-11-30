"""
Render GDS layouts to PNG with KLayout (batch mode):

    klayout -b -r docs/render_layout.py -rd gds=<file.gds> -rd out=<png> \
            [-rd w=1600] [-rd h=1600] [-rd box=x0,y0,x1,y1] [-rd hide=layer/dt,...]

Uses the sky130 layer-properties file from the PDK.
"""
import os
import pya

PDK = os.environ.get("PDK_ROOT", os.path.expanduser("~/pdk")) + "/sky130A"
LYP = f"{PDK}/libs.tech/klayout/tech/sky130A.lyp"

gds = globals().get("gds")
out = globals().get("out")
W = int(globals().get("w", 1600))
H = int(globals().get("h", 1600))

view = pya.LayoutView()
view.set_config("background-color", "#ffffff")
view.set_config("grid-visible", "false")
view.set_config("text-visible", "false")
view.set_config("grid-show-ruler", "false")
idx = view.load_layout(gds, True)
view.load_layer_props(LYP)
view.max_hier()
hide = [h for h in globals().get("hide", "").split(",") if h]
it = view.begin_layers()
while not it.at_end():
    lp = it.current()
    key = f"{lp.source_layer}/{lp.source_datatype}"
    if key in hide:
        lp.visible = False
        view.set_layer_properties(it, lp)
    it.next()
if globals().get("box"):
    x0, y0, x1, y1 = (float(v) for v in box.split(","))
    view.zoom_box(pya.DBox(x0, y0, x1, y1))
else:
    view.zoom_fit()
view.save_image(out, W, H)
print("wrote", out)
