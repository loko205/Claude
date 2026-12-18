"""Only in Millbrook - Episode 03: short animated previews of the critical scenes.

No keyframes: every frame is posed by code (millbrook_ep03_models.py, same folder), rendered as a
still and the stills are joined with ffmpeg. This is a motion / clipping / horror check, not the film.

    python  millbrook_ep03_previews.py --out previews                 (pip "bpy" module)
    blender -b -P millbrook_ep03_previews.py -- --out previews
Options: --clips hook,grip,mouth,feet,neck,joints   --frames 0,7,20 (stills only, no video)
         --samples N   --res WxH   --engine CYCLES|BLENDER_EEVEE   --top (plan view, for clipping checks)

Clips (15 frames per second):
  hook    eyes + hand are there on frame 0, grab at 0.4 s, the kid is under the bed before 2 s
  grip    close-up: six digits close round the shin one after the other, then the tug
  mouth   under the bed: hand over the mouth, eyes stay free; the crawler trembles and watches the door
  feet    the real kid's shoes first, then the copy in the red hoodie with both feet turned round
  neck    the false father's neck lowers his head to the floor, then it turns to look under the bed
  joints  knee bends and arm swings in the studio: hips, knees, ankles, shoulders, elbows
"""
import bpy, math, os, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import millbrook_ep03_models as mb
from mathutils import Vector

FPS = 15
rad = math.radians


def sm(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def lerp(a, b, t):
    return a + (b - a) * t


def lerp3(a, b, t):
    return tuple(lerp(p, q, t) for p, q in zip(a, b))


def bell(x):
    """0 -> 1 -> 0 over x = 0..1."""
    return math.sin(math.pi * max(0.0, min(1.0, x))) ** 2


def jit(seed, amp):
    """Repeatable noise in -amp..amp."""
    v = math.sin(seed * 12.9898 + 4.1) * 43758.5453
    return (2 * (v - math.floor(v)) - 1) * amp


def frame_of(t):
    return int(round(t * FPS))


# ----------------------------------------------------------------------------- hook
def clip_hook(t):
    """0.0 s  he stands by the bed; under it two white eyes, a black hand already out on the floor
    0.4 s  the hand snaps shut on his shin        0.6 s  his legs are pulled away
    0.9 s  he hits the floor and is dragged       1.8 s  he is under the bed; only the eyes are left"""
    o = bpy.data.objects
    mb.reset_stage()
    mb.light_mode("night", 1.2)
    xk, yk = mb.HOOK_KID
    (xe, ye, rke), (cxe, cye, rze) = mb.HOOK_END
    D = mb.DIMS["KID"]
    dp = D["depth"]
    creep = sm(t / 0.38)
    snap = sm((t - 0.38) / 0.12)
    yank = sm((t - 0.58) / 0.34)
    drag = sm((t - 0.86) / 0.9)
    dodge = sm((t - 0.45) / 0.4)            # the crawler scuttles sideways out of his way
    PULL = 1.5                              # how far the first yank takes his feet
    back = sm((t - 0.9) / 0.6)              # its arm swings back with the leg it holds
    cx, cy, rz = mb.HOOK_CRAWLER
    crawler = (lerp(cx, cxe, dodge), lerp(cy, cye, dodge), lerp(rz, rze, dodge))
    stow = sm((t - 0.45) / 0.28)            # the left hand leaves the floor and is laid back along its side
    free = sm((t - 1.38) / 0.3)             # the right hand lets go
    mb.hook_setup(back=0.32 * (1 - creep), close=snap, crawler=crawler, left=(-0.2, 1.0))
    # the kid: tips forward over his feet while they are pulled back, then slides in on his stomach
    root = o["KID_ctrl_root"]
    pitch = 90.0 * yank
    root.rotation_euler = (rad(pitch), 0, rad(lerp(90.0, rke, drag)))
    rx = xk - PULL * yank - (xk - PULL - xe) * drag
    root.location = (rx, lerp(yk, ye, drag), (dp / 2 + 0.004) * math.sin(rad(pitch)) + 0.17 * bell(yank))
    mb.prone_head("KID", yank)              # chin on the floor, face to the room
    claw = math.sin(t * 14.0) * drag * (1 - sm((t - 1.6) / 0.2))
    mb.pose("KID", hip_R=(9 * yank, 0, 0), hip_L=(3 * yank + 4 * claw, 0, 0),
            shoulder_L=(-180 * yank, 0, 0), shoulder_R=(-180 * yank, 0, 0),
            elbow_L=(-34 * max(0.0, claw), 0, 0), elbow_R=(-34 * max(0.0, -claw), 0, 0))
    for s, sx in (("L", 1), ("R", -1)):
        o[f"KID_ctrl_shoe_{s}"].rotation_euler = (0, 0, rad(sx * 82 * yank))
    if t < 0.2:
        mb.set_face("KID", "neutral", (0.0, 0.0))
    elif t < 0.4:
        mb.set_face("KID", "uneasy", (-0.5, -0.7))
    elif t < 0.6:
        mb.set_face("KID", "shock", (0.0, -0.8))
    else:
        mb.set_face("KID", "scream", (0.0, 0.3))
    mb.crawler_grip_shin(back=0.32 * (1 - creep), close=snap * (1 - 0.6 * free), zmax=0.5,
                         pole=lerp3((0.1, -1.0, 0.0), (-0.78, -0.62, 0.55), back))

    def stow_arm(s, a):                     # blend an arm from where it is to laid back along the flank
        h = o["CRAWLER_ctrl_hand_" + s]
        mb.upd()
        w0, q0 = h.matrix_world.translation.copy(), h.matrix_world.to_quaternion()
        mb.crawler_trail("CRAWLER", s)
        if a >= 1.0:
            return
        mb.upd()
        w1, q1 = h.matrix_world.translation.copy(), h.matrix_world.to_quaternion()
        w = w0.lerp(w1, a) + Vector((0, 0, 0.2 * bell(a)))
        q = q0.slerp(q1, a).to_matrix()
        mb.crawler_reach("CRAWLER", s, w, (0, 0.4 * (1 - a), 1), -(q @ Vector((0, 1, 0))), -(q @ Vector((0, 0, 1))),
                         zmax=0.5)

    if stow > 0:                            # the left hand leaves the floor
        stow_arm("L", stow)
    if free > 0:                            # the right one lets go once he is in; he slides the rest
        stow_arm("R", free)
    o["LGT_night_underbed"].data.energy = lerp(8.0, 4.5, drag)
    mb.crawler_gaze("CRAWLER", lerp(0.25, -0.2, back), lerp(0.35, 0.05, back))
    c0, tgt, lens = mb.HOOK_CAM
    kick = 0.012 * bell((t - 0.36) / 0.2)          # one small jolt of the camera on the grab
    tgt = lerp3(tgt, (0.12, 1.0, 0.72), sm((t - 0.9) / 0.9))      # follows him down and under
    return mb.cam("CAM_test", (c0[0], c0[1], c0[2] + kick), tgt, lens)


# ----------------------------------------------------------------------------- grip close-up
def clip_grip(t):
    o = bpy.data.objects
    mb.reset_stage()
    mb.light_mode("night", 1.2)
    back = 0.26 * (1 - sm(t / 0.32))
    close = [sm((t - 0.30 - 0.055 * i) / 0.16) for i in (5, 0, 1, 2, 3, 4)]     # thumb last
    xk, yk = mb.hook_setup(back=back, close=close)
    tug = sm((t - 1.0) / 0.22)
    mb.pose("KID", hip_R=(13 * tug, 0, 0), knee_R=(0, 0, 0))
    o["KID_ctrl_shoe_R"].rotation_euler = (rad(-13 * tug), 0, 0)
    mb.crawler_grip_shin(back=back, close=close, zmax=0.56)
    return mb.cam("CAM_test", (xk + 0.85, yk - 1.2, 0.5), (xk + 0.02, yk - 0.3, 0.27), 27)


# ----------------------------------------------------------------------------- hand over the mouth
def clip_mouth(t):
    """The hand claps over his mouth; then the crawler gives itself away: the hand trembles, the pupils
    jump to the door, it flinches and ducks."""
    o = bpy.data.objects
    mb.reset_stage()
    mb.light_mode("night", 1.2)
    f = frame_of(t)
    slide = sm(t / 0.28)
    fear = sm((t - 0.8) / 0.4)
    amp = 0.004 * sm((t - 0.3) / 0.3) * (1 + 1.3 * fear)
    shake = (jit(f * 1.7, amp), abs(jit(f * 2.9 + 5, amp)))
    flinch = bell((t - 1.3) / 0.55)
    cx, cy, rz = mb.MOUTH_CRAWLER
    xk, yf = mb.mouth_setup(slide, shake, (cx - 0.03 * flinch, cy + 0.07 * flinch, rz + jit(f * 0.7, 0.5 * fear)))
    o["CRAWLER_ctrl_head"].rotation_euler = [rad(a) for a in
                                             (mb.CR_HEAD_ROT[0] + 7 * flinch, mb.CR_HEAD_ROT[1] + jit(f * 3.1, 1.2 * fear),
                                              mb.CR_HEAD_ROT[2] - 8 * sm((t - 0.85) / 0.25))]
    mb.crawler_cover_mouth(slide=slide, shake=shake)
    # eyes: on the kid first, then to the door, back, and to the door again
    if t < 0.85:
        gx, gz = 0.8, -0.1
    elif t < 1.25 or t >= 1.6:
        gx, gz = -0.25 + jit(f * 9.1, 0.12), 0.05 + jit(f * 7.7, 0.08)
    else:
        gx, gz = 0.75, -0.1
    mb.crawler_gaze("CRAWLER", gx, gz)
    for s in ("L", "R"):
        o[f"CRAWLER_ctrl_eye_{s}"].scale = (1 + 0.12 * fear, 1, 1 + 0.12 * fear)
    if t < 0.3:
        mb.set_face("KID", "shock", (-0.3, 0.0))
    else:
        mb.set_face("KID", "scared", (-0.9, 0.1) if t < 1.0 else (0.0, 0.15))
    push = sm(t / 2.6) * 0.1
    return mb.cam("CAM_test", (-1.09, -1.4 + push, 0.26), (-1.09, 0.3, 0.3), 13)


# ----------------------------------------------------------------------------- normal shoes, then reversed
FEET_CUT = 1.0


def clip_feet(t):
    """Same walk, same low camera, twice: the real kid (white shirt, toes ahead of him), then the copy
    (red hoodie): knees and body come towards us, the shoes point the other way. Then the camera rises."""
    o = bpy.data.objects
    mb.reset_stage()
    mb.light_mode("night", 1.3)
    copy = t >= FEET_CUT
    who = "KID_COPY" if copy else "KID"
    if not copy:
        mb.set_costume("KID", "WHITE")
    tt = t - FEET_CUT if copy else t
    speed, cyc = (0.5, 1.3) if copy else (0.9, 0.8)        # the copy walks slowly, on the same patch of rug
    y = 0.7 - speed * tt
    mb.place(who, (1.0, y, 0), 0)
    mb.walk_pose(who, 360.0 * tt / cyc + 40.0, amp=20 if copy else 23)
    up = sm((tt - 0.95) / 0.9) if copy else 0.0
    mb.set_face(who, "neutral", (0.35, -0.1) if copy else (0.0, 0.0))
    mb.lamp_head_to((0.55, mb.RY + 0.75, 1.9))
    mb.aim_lamp((1.0, y - 0.3, 0.0))
    ub = o["LGT_night_underbed"]
    ub.location, ub.data.energy = (0.2, y - 1.2, 0.5), 26
    return mb.cam("CAM_test", (lerp(0.0, -0.05, up), y - lerp(1.45, 1.75, up), lerp(0.3, 1.05, up)),
                  (1.0, y - 0.02, lerp(0.36, 0.9, up)), lerp(25, 21, up))


# ----------------------------------------------------------------------------- the neck
NECK_CUT = 2.3


def clip_neck(t):
    """0.0-0.9 s the legs grow and the neck curls over into a hook; then the head sinks, very slowly,
    to the floor. 2.3 s cut to the view from under the bed; 3.3-4.0 s the head turns round to look in,
    and the street lamp swings its beam onto the face."""
    mb.reset_stage()
    mb.light_mode("night", 1.0)
    s = 0.45 * sm(t / 0.9) if t < 0.9 else lerp(0.45, 1.0, min(1.0, (t - 0.9) / 2.25) ** 0.9)
    turn = sm((t - 3.3) / 0.75)
    lamp = sm((t - 3.5) / 0.6)
    mb.neck_setup(s, turn, lamp)
    bpy.data.objects["LAMP_spot"].data.energy *= 1.0 + 3.0 * lamp      # the beam finds the face
    if t < NECK_CUT:
        return mb.cam("CAM_test", *mb.NECK_CAM_WIDE)
    return mb.cam("CAM_test", *mb.NECK_CAM_POV)


# ----------------------------------------------------------------------------- joints
def clip_joints(t):
    mb.reset_stage()
    mb.light_mode("studio")
    sx = mb.STUDIO_X
    mb.set_costume("KID", "WHITE")
    mb.place("KID", (sx - 0.72, 0, 0), 58)
    mb.squat_pose("KID", bell(t / 1.6) * 0.85, arms=0.55 * sm((t - 0.2) / 0.5) * (1 - sm((t - 1.7) / 0.5)))
    mb.place("DAD", (sx + 0.62, 0.3, 0), -52)
    mb.walk_pose("DAD", 360.0 * t / 0.9, amp=32, arms=38)
    mb.pose("DAD", elbow_L=(-50 - 45 * math.sin(t * 7.0), 0, 0), elbow_R=(-50 + 45 * math.sin(t * 7.0), 0, 0))
    return mb.cam("CAM_test", (sx, -10.5, 1.15), (sx, 0, 0.9), 52)


CLIPS = {"hook": (clip_hook, 2.6), "grip": (clip_grip, 1.6), "mouth": (clip_mouth, 2.6),
         "feet": (clip_feet, 3.4), "neck": (clip_neck, 4.4), "joints": (clip_joints, 2.4)}


# ----------------------------------------------------------------------------- runner
def top_view():
    """Plan view of the bedroom without ceiling and bedding, evenly lit: shows what touches what."""
    o = bpy.data.objects
    hidden = [ob for ob in o if ob.name in ("ROOM_ceiling", "ROOM_bed_frame", "ROOM_bed_mattress", "ROOM_bed_duvet",
                                            "ROOM_bed_pillow", "ROOM_bed_headboard")]
    for ob in hidden:
        ob.hide_render = True
    mb.light_mode("day", 0.6)
    if "CAM_top" not in o:
        mb.camera("CAM_top")
    c = o["CAM_top"]
    c.data.type = "ORTHO"
    c.data.ortho_scale = 4.8
    c.location, c.rotation_euler = (0, 0, 6), (0, 0, 0)
    return c, hidden


_BASE = {}


def render_clip(name, out, frames=None, top=False, hold=0.7):
    fn, dur = CLIPS[name]
    n = int(round(dur * FPS))
    d = os.path.join(out, name + ("_top" if top else ""))
    os.makedirs(d, exist_ok=True)
    res = (mb.SC.render.resolution_x, mb.SC.render.resolution_y)
    for f in ([f for f in frames if f < n] if frames is not None else range(n)):
        spot = bpy.data.objects["LAMP_spot"].data          # clips may change the beam; start each frame equal
        spot.energy = _BASE.setdefault("spot", spot.energy)
        cam = fn(f / FPS)
        hidden = []
        if top:
            cam, hidden = top_view()
            mb.SC.render.resolution_x = mb.SC.render.resolution_y = 900
        mb.render_still(os.path.abspath(os.path.join(d, f"{f:04d}.png")), cam)
        for ob in hidden:
            ob.hide_render = False
        mb.SC.render.resolution_x, mb.SC.render.resolution_y = res
        print("PREVIEW", name, f, flush=True)
    if frames is None and not top:
        mp4 = os.path.join(out, f"millbrook_ep03_{name}.mp4")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", os.path.join(d, "%04d.png"),
                        "-vf", f"tpad=stop_mode=clone:stop_duration={hold}", "-r", "30", "-c:v", "libx264",
                        "-pix_fmt", "yuv420p", "-crf", "17", mp4], check=True)
        print("PREVIEW video", mp4, flush=True)


def _cli():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    opt = dict(out="previews", clips=list(CLIPS), frames=None, samples=32, res=(540, 960), engine=None, top=False)
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--out":
            opt["out"] = argv[i + 1]; i += 1
        elif a == "--clips":
            opt["clips"] = argv[i + 1].split(","); i += 1
        elif a == "--frames":
            opt["frames"] = [int(x) for x in argv[i + 1].split(",")]; i += 1
        elif a == "--samples":
            opt["samples"] = int(argv[i + 1]); i += 1
        elif a == "--res":
            opt["res"] = tuple(int(x) for x in argv[i + 1].lower().split("x")); i += 1
        elif a == "--engine":
            opt["engine"] = argv[i + 1]; i += 1
        elif a == "--top":
            opt["top"] = True
        i += 1
    return opt


if __name__ == "__main__":
    opt = _cli()
    info = mb.build_all()
    info["engine"] = mb.setup_render(opt["engine"], opt["samples"], opt["res"])
    print("MILLBROOK previews", info, flush=True)
    for name in opt["clips"]:
        render_clip(name, opt["out"], opt["frames"], opt["top"])
