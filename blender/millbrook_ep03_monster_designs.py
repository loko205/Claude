"""Only in Millbrook EP03 - three designs for the thing under the bed.

Renders every entry of CR_DESIGNS in the first frame of the hook, twice: through the real hook camera and
through a long lens from the same camera position (so the head can be judged). Nothing is animated.

    python millbrook_ep03_monster_designs.py --out DIR [--designs A,B,C] [--samples 64] [--engine CYCLES]
    blender -b -P millbrook_ep03_monster_designs.py -- --out DIR
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy
import millbrook_ep03_models as mb
import millbrook_ep03_previews as pv


def render_designs(out, designs=("A", "B", "C"), t=0.0, extra=True):
    os.makedirs(out, exist_ok=True)
    o = bpy.data.objects
    for d in designs:
        mb.set_crawler_design(d)
        cam = pv.clip_hook(t)
        mb.render_still(os.path.abspath(os.path.join(out, f"monster_{d}_hook.png")), cam)
        print("DESIGN", d, "hook", flush=True)
        if not extra:
            continue
        if "CAM_zoom" not in o:
            mb.camera("CAM_zoom")
        head = mb.wpos("CRAWLER_ctrl_head")
        zoom = mb.cam("CAM_zoom", tuple(cam.location), (head.x + 0.12, head.y, 0.3), 58)
        mb.render_still(os.path.abspath(os.path.join(out, f"monster_{d}_zoom.png")), zoom)
        print("DESIGN", d, "zoom", flush=True)


def _cli():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    opt = dict(out="monster_designs", designs="A,B,C", samples=64, engine=None, t=0.0)
    i = 0
    while i < len(argv):
        k = argv[i].lstrip("-")
        if k in opt and i + 1 < len(argv):
            opt[k] = argv[i + 1]
            i += 1
        i += 1
    if not bpy.data.objects.get("KID_ctrl_root"):
        mb.build_all()
    mb.setup_render(opt["engine"], int(opt["samples"]))
    render_designs(opt["out"], [d for d in opt["designs"].split(",") if d], float(opt["t"]))


if __name__ == "__main__":
    _cli()
