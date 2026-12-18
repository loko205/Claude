"""Only in Millbrook - Episode 03 "The Thing Under My Bed": models + test views.

Standalone, fully procedural bpy script (no external files, no absolute paths).
Rebuilds the recurring cast and the bedroom from stills of episodes 1 and 2 and adds
the three new beings of episode 3. The original .blend is lost, so every size, colour
and rig choice here is an estimate taken from the stills.

Run inside Blender (Scripting tab > Run Script), or headless:
    blender -b -P millbrook_ep03_models.py -- --render renders
    python  millbrook_ep03_models.py --render renders        (pip "bpy" module)
Options after "--": --render DIR, --views A,B, --engine CYCLES|BLENDER_EEVEE, --samples N

It builds into the current scene when that scene is empty, otherwise into a new scene
called MILLBROOK_EP03. Existing scenes and objects are left alone.

Conventions: Z up, characters face local -Y, the kid is 2.00 units tall.
Collections: KID (+ KID_COSTUME_HOODIE / KID_COSTUME_WHITE), DAD, CRAWLER, DAD_COPY,
KID_COPY, ROOM, LAMP, EXT, STUDIO, LIGHT_*, CAMS.
Controls are empties named <WHO>_ctrl_<part>; contact points are <WHO>_contact_<part>.
Helpers: stage(view), set_face(), set_costume(), pose(), fingers(), stretch_legs(),
set_neck(), feet_backwards(), aim_lamp(), open_door(), light_mode().
"""
import bpy, bmesh, math, sys, os
from mathutils import Vector, Matrix

VERSION = "ep03-models-v5"
SCENE_NAME = "MILLBROOK_EP03"
ROOT = "MILLBROOK"
STUDIO_X = 40.0          # the neutral line-up set sits far away from the room
GROUND_Z = -3.3          # the bedroom is on the upper floor

PAL = dict(
    skin="#F2E3D0", hair="#8C6046", hoodie="#D9434A", hoodie_dk="#C33941", cord="#E6E3DF",
    jeans="#3D528A", shoe="#5C6274", white="#F1F0EC",
    dad_top="#4F9A8A", dad_pants="#6F6C70", dad_hair="#8A6E5C", dad_shoe="#555A6A",
    slipper="#5DB56A", slipper_dk="#2F6B3A", shoe_heel="#363B4C",
    ink="#14161E", eye="#F7F7F4", drop="#6FA9E6", tongue="#C2414C",
    crawler="#0B0C12", glow="#FFFFFF",
    wall="#56668F", ceiling="#AAB0BF", floor="#9E9186", rug="#BD667B", rug_edge="#D6CABB",
    duvet="#2E60B6", pillow="#7B98C8", mattress="#E4E2DE", wood="#7A5238", wood_dk="#59392A",
    frame_w="#D9D6D4", clock="#16171B", digit="#FF6A5C", photo="#C68658", photo_in="#E2B58C",
    door="#D6D3CF", hall="#CDB79A", lamp="#2A2E39", lamp_face="#FFF4DC",
    ground="#35423A", street="#3A3D48", house="#8794AE", roof="#555869", tree="#2D5744",
    backdrop="#B4BBC8", window_lit="#FFE9B8",
)

SC = None            # target scene
COLL = {}            # name -> collection
DIMS = {}            # character prefix -> dimension dict


# ----------------------------------------------------------------------------- basics
def srgb(hexcol):
    h = hexcol.lstrip("#")
    out = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255.0
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return (out[0], out[1], out[2], 1.0)


def rad(a):
    return math.radians(a)


def target_scene():
    global SC
    cur = bpy.context.scene
    if SCENE_NAME in bpy.data.scenes:
        SC = bpy.data.scenes[SCENE_NAME]
    elif cur is not None and len(cur.objects) == 0:
        SC = cur
    else:
        SC = bpy.data.scenes.new(SCENE_NAME)
    win = getattr(bpy.context, "window", None)
    if win is not None:
        try:
            win.scene = SC
        except Exception:
            pass
    return SC


def upd():
    SC.view_layers[0].update()


def wipe_previous():
    """Remove only what an earlier run of this script built."""
    root = bpy.data.collections.get(ROOT)
    if root is None:
        return
    def walk(c):
        for ch in list(c.children):
            walk(ch)
        for ob in list(c.objects):
            data = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            if data is not None and data.users == 0:
                kind = type(data).__name__
                store = {"Mesh": bpy.data.meshes, "Camera": bpy.data.cameras}.get(kind)
                if store is None and hasattr(data, "energy"):
                    store = bpy.data.lights
                if store is not None:
                    store.remove(data)
        bpy.data.collections.remove(c)
    walk(root)


def coll(name, parent=None):
    if name in COLL:
        return COLL[name]
    c = bpy.data.collections.new(name)
    if name == ROOT:
        SC.collection.children.link(c)
    else:
        coll(parent or ROOT).children.link(c)
    COLL[name] = c
    return c


def mat(key, rough=0.9, emit=0.0, hexcol=None):
    name = "MB_" + key
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    if m.node_tree is None:
        m.use_nodes = True
    nt = m.node_tree
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        nt.nodes.clear()
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(bsdf.outputs[0], out.inputs[0])
    col = srgb(hexcol or PAL[key])
    bsdf.inputs["Base Color"].default_value = col
    bsdf.inputs["Roughness"].default_value = rough
    for nm in ("Specular IOR Level", "Specular"):
        if nm in bsdf.inputs:
            bsdf.inputs[nm].default_value = 0.25
    if emit > 0:
        for nm in ("Emission Color", "Emission"):
            if nm in bsdf.inputs:
                bsdf.inputs[nm].default_value = col
        if "Emission Strength" in bsdf.inputs:
            bsdf.inputs["Emission Strength"].default_value = emit
    m.diffuse_color = col
    return m


def _finish(ob, c, parent, loc, rot):
    coll(c).objects.link(ob)
    if parent is not None:
        ob.parent = parent
    ob.location = loc
    if rot is not None:
        ob.rotation_euler = [rad(a) for a in rot]
    return ob


def empty(name, loc=(0, 0, 0), c=ROOT, parent=None, size=0.12, shape="PLAIN_AXES", rot=None):
    ob = bpy.data.objects.new(name, None)
    ob.empty_display_type = shape
    ob.empty_display_size = size
    return _finish(ob, c, parent, loc, rot)


def box(name, size, loc=(0, 0, 0), m=None, c=ROOT, parent=None, bevel=0.018, seg=1,
        origin="c", flat="", rot=None, smooth=False):
    """Chamfered box, flat shaded like the originals (smooth=True for soft bedding).
    origin: c centre, b bottom face, t top face, f front (-Y) face, k back (+Y) face.
    flat: faces ("t"/"b"/"f"/"k") whose rim stays sharp so stacked limb segments read as one block."""
    sx, sy, sz = size
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    oy = {"f": 0.5, "k": -0.5}.get(origin, 0.0)
    oz = {"b": 0.5, "t": -0.5}.get(origin, 0.0)
    for v in bm.verts:
        v.co.x *= sx
        v.co.y = (v.co.y + oy) * sy
        v.co.z = (v.co.z + oz) * sz
    if bevel > 0:
        ys = [v.co.y for v in bm.verts]
        zs = [v.co.z for v in bm.verts]
        lim = {"t": (2, max(zs)), "b": (2, min(zs)), "f": (1, min(ys)), "k": (1, max(ys))}
        def rim(e):
            return any(k in flat and all(abs(v.co[ax] - val) < 1e-6 for v in e.verts)
                       for k, (ax, val) in lim.items())
        edges = [e for e in bm.edges if not rim(e)]
        bmesh.ops.bevel(bm, geom=edges, offset=min(bevel, 0.45 * min(size)), segments=seg,
                        profile=0.5, affect="EDGES")
    for f in bm.faces:
        f.smooth = smooth
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    if m is not None:
        me.materials.append(m)
    return _finish(ob, c, parent, loc, rot)


def flat_mesh(name, polys, m, c, parent=None, loc=(0, 0, 0), rot=None):
    """Flat graphic in the XZ plane, facing -Y. polys: list of [(x, z), ...] counter-clockwise."""
    bm = bmesh.new()
    for pts in polys:
        bm.faces.new([bm.verts.new((x, 0.0, z)) for x, z in pts])
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(m)
    ob = bpy.data.objects.new(name, me)
    try:
        ob.visible_shadow = False
    except Exception:
        pass
    return _finish(ob, c, parent, loc, rot)


def p_disc(rx, rz, n=28, cx=0.0, cz=0.0):
    return [(cx + rx * math.cos(2 * math.pi * i / n), cz + rz * math.sin(2 * math.pi * i / n))
            for i in range(n)]


def p_rect(w, h, cx=0.0, cz=0.0):
    return [(cx - w / 2, cz - h / 2), (cx + w / 2, cz - h / 2), (cx + w / 2, cz + h / 2), (cx - w / 2, cz + h / 2)]


def p_strip(pts, t):
    polys = []
    for (x0, z0), (x1, z1) in zip(pts, pts[1:]):
        dx, dz = x1 - x0, z1 - z0
        ln = math.hypot(dx, dz) or 1.0
        nx, nz = -dz / ln * t / 2, dx / ln * t / 2
        polys.append([(x0 - nx, z0 - nz), (x1 - nx, z1 - nz), (x1 + nx, z1 + nz), (x0 + nx, z0 + nz)])
    for x, z in pts:
        polys.append(p_disc(t / 2, t / 2, 10, x, z))
    return polys


def p_drop(w, h):
    r = w / 2
    pts = [(r * math.cos(rad(d)), r * math.sin(rad(d))) for d in range(-150, 31, 15)]
    return pts + [(0.0, h - r)]


def p_star(r):
    return [((r if i % 2 == 0 else r * 0.42) * math.cos(rad(90 + 36 * i)),
             (r if i % 2 == 0 else r * 0.42) * math.sin(rad(90 + 36 * i))) for i in range(10)]


# ----------------------------------------------------------------------------- orientation / IK helpers
def _perp(v, hint):
    h = Vector(hint) - v * Vector(hint).dot(v)
    if h.length < 1e-5:
        h = Vector((0.0, 0.0, 1.0)) - v * v.z
        if h.length < 1e-5:
            h = Vector((1.0, 0.0, 0.0))
    return h.normalized()


def rot_y(y, zhint):
    """Rotation whose local Y is y and whose local Z is as close to zhint as possible."""
    Y = Vector(y).normalized()
    Z = _perp(Y, zhint)
    X = Y.cross(Z)
    return Matrix((X, Y, Z)).transposed()


def rot_z(z, yhint):
    Z = Vector(z).normalized()
    Y = _perp(Z, yhint)
    X = Y.cross(Z)
    return Matrix((X, Y, Z)).transposed()


def set_world_rot(ob, R):
    upd()
    loc = ob.matrix_world.translation.copy()
    ob.matrix_world = Matrix.LocRotScale(loc, R, None)
    upd()


def wpos(name):
    upd()
    return bpy.data.objects[name].matrix_world.translation.copy()


def ik2(root, mid, l1, l2, target, pole, axis="-Y"):
    """Two-segment reach. Bones run along local -Y (limbs) or +Z (lamp pole)."""
    upd()
    S = root.matrix_world.translation.copy()
    d = Vector(target) - S
    dist = max(min(d.length, (l1 + l2) * 0.999), abs(l1 - l2) * 1.001)
    dn = d.normalized()
    a = (l1 * l1 - l2 * l2 + dist * dist) / (2 * dist)
    h = math.sqrt(max(l1 * l1 - a * a, 0.0))
    p = _perp(dn, pole)
    E = S + dn * a + p * h
    T = S + dn * dist
    for ob, v in ((root, E - S), (mid, T - E)):
        set_world_rot(ob, rot_y(-v, p) if axis == "-Y" else rot_z(v, p))
    return T


# ----------------------------------------------------------------------------- people
KID_DIMS = dict(leg=0.73, shoe=0.09, torso_h=0.70, torso_w=0.65, depth=0.325,
                head_w=0.53, head_d=0.50, head_h=0.45, hand=0.05, bevel=0.016,
                eye_x=0.082, mouth_z=-0.105, toe=0.09, heel=True)
DAD_DIMS = dict(leg=0.78, shoe=0.09, torso_h=0.79, torso_w=0.69, depth=0.345,
                head_w=0.55, head_d=0.52, head_h=0.44, hand=0.055, bevel=0.016,
                eye_x=0.086, mouth_z=-0.088, toe=0.07)
ARM_UP = 0.34            # shoulder pivot sits 0.08 below the arm top; elbow 0.26 below the pivot
NECK_SEGS = 5


def build_face(P, head, c, D):
    """Flat face graphics on the front of the head. Every part is its own object so eyes,
    pupils, brows and mouths can be keyed. Use set_face() for presets."""
    ink, white = mat("ink", 0.8), mat("eye", 0.8)
    hd, hh = D["head_d"], D["head_h"]
    face = empty(P + "_ctrl_face", (0, -hd / 2 - 0.0025, hh * 0.5), c, head, 0.05)
    ex, mz, st = D["eye_x"], D["mouth_z"], 0.0015
    for s, sx in (("L", 1), ("R", -1)):
        eye = empty(f"{P}_ctrl_eye_{s}", (sx * ex, 0, 0.005), c, face, 0.03, "CIRCLE")
        r = 0.044
        flat_mesh(f"{P}_eye_{s}_ring", [p_disc(r, r, 32)], ink, c, eye)
        flat_mesh(f"{P}_eye_{s}_white", [p_disc(r - 0.009, r - 0.009, 32)], white, c, eye, (0, -st, 0))
        flat_mesh(f"{P}_eye_{s}_pupil", [p_disc(0.013, 0.013, 16)], ink, c, eye, (0, -2 * st, 0))
        dot = flat_mesh(f"{P}_eye_{s}_dot", [p_disc(0.0165, 0.025, 24)], ink, c, eye)
        flat_mesh(f"{P}_eye_{s}_glint", [p_disc(0.0045, 0.0045, 10)], white, c, dot, (0.005, -st, 0.011))
        flat_mesh(f"{P}_eye_{s}_closed", [p_rect(0.05, 0.009)], ink, c, eye)
        flat_mesh(f"{P}_brow_{s}", [p_rect(0.082, 0.011)], ink, c, face, (sx * ex, 0, 0.083))
    flat_mesh(P + "_mouth_line", [p_rect(0.05, 0.009)], ink, c, face, (0, 0, mz))
    arc = [(0.036 * math.cos(rad(a)), 0.036 * math.sin(rad(a)) - 0.036) for a in range(35, 146, 10)]
    flat_mesh(P + "_mouth_frown", p_strip(arc, 0.009), ink, c, face, (0, 0, mz + 0.012))
    wav = [(-0.042, -0.006), (-0.021, 0.008), (0.0, -0.004), (0.021, 0.008), (0.042, -0.006)]
    flat_mesh(P + "_mouth_wavy", p_strip(wav, 0.008), ink, c, face, (0, 0, mz))
    mo = flat_mesh(P + "_mouth_o", [p_disc(0.022, 0.033, 24)], ink, c, face, (0, 0, mz))
    flat_mesh(P + "_mouth_o_tongue", [p_disc(0.013, 0.011, 14, 0, -0.016)], mat("tongue", 0.8), c, mo, (0, -st, 0))
    mt = flat_mesh(P + "_mouth_teeth", [p_rect(0.088, 0.046)], ink, c, face, (0, 0, mz))
    flat_mesh(P + "_mouth_teeth_white", [p_rect(0.073, 0.031)], white, c, mt, (0, -st, 0))
    flat_mesh(P + "_mouth_teeth_gaps", [p_rect(0.006, 0.031, x) for x in (-0.0185, 0.0, 0.0185)], ink, c, mt, (0, -2 * st, 0))
    flat_mesh(P + "_sweat", [p_drop(0.036, 0.062)], mat("drop", 0.6), c, face, (ex + 0.06, 0, 0.07))
    empty(P + "_contact_mouth", (0, -0.004, mz), c, face, 0.03, "SPHERE")
    return face


FACES = {  # eyes, mouth, brow angle (deg, + = worried / - = angry), brow lift, sweat, eye scale
    "neutral": ("dot", "line", 0, 0.0, False, 1.0),
    "worried": ("dot", "frown", 13, 0.004, True, 1.0),
    "angry": ("dot", "line", -17, -0.022, False, 1.0),
    "closed": ("closed", "line", -14, -0.014, False, 1.0),
    "uneasy": ("ring", "line", 6, 0.0, False, 0.8),
    "scared": ("ring", "wavy", 9, 0.012, True, 1.0),
    "shock": ("ring", "o", 5, 0.014, False, 1.0),
    "scream": ("ring", "O", 8, 0.02, True, 1.08),
    "teeth": ("ring", "teeth", 8, 0.014, True, 1.05),
}


def set_face(P, preset="neutral", gaze=(0.0, 0.0)):
    """Switch a face preset; gaze moves the pupils inside the eyes (-1..1, x to the figure's left)."""
    eyes, mouth, ang, lift, sweat, escale = FACES[preset]
    def show(name, on):
        ob = bpy.data.objects.get(name)
        if ob is not None:
            ob.hide_render = ob.hide_viewport = not on
    for s, sx in (("L", 1), ("R", -1)):
        for part in ("ring", "white", "pupil"):
            show(f"{P}_eye_{s}_{part}", eyes == "ring")
        show(f"{P}_eye_{s}_dot", eyes == "dot")
        show(f"{P}_eye_{s}_glint", eyes == "dot")
        show(f"{P}_eye_{s}_closed", eyes == "closed")
        bpy.data.objects[f"{P}_ctrl_eye_{s}"].scale = (escale, 1, escale)
        pu = bpy.data.objects[f"{P}_eye_{s}_pupil"]
        pu.location.x, pu.location.z = gaze[0] * 0.02, gaze[1] * 0.02
        br = bpy.data.objects[f"{P}_brow_{s}"]
        br.rotation_euler = (0, sx * rad(ang), 0)
        br.location.z = 0.083 + lift + (0.012 if eyes == "ring" else 0.0)
    for mth in ("line", "frown", "wavy", "teeth"):
        show(f"{P}_mouth_{mth}", mth == mouth)
    show(P + "_mouth_o", mouth in ("o", "O"))
    show(P + "_mouth_o_tongue", mouth == "O")
    bpy.data.objects[P + "_mouth_o"].scale = (1.35, 1, 1.35) if mouth == "O" else (1, 1, 1)
    show(P + "_mouth_teeth_white", mouth == "teeth")
    show(P + "_mouth_teeth_gaps", mouth == "teeth")
    show(P + "_sweat", sweat)
    bpy.data.objects[P + "_ctrl_root"]["face"] = preset


def build_human(P, c, D, look, slippers=False, neck=False):
    """Blocky figure. Controls: root, body, head, shoulder/elbow/hand L+R, hip/knee/shoe L+R
    (+ neck_1..5 when neck=True). The sleeves are added per costume."""
    DIMS[P] = D
    bv = D["bevel"]
    tw, th, dp = D["torso_w"], D["torso_h"], D["depth"]
    lw = tw / 2
    seg = (D["leg"] - D["shoe"]) / 2
    root = empty(P + "_ctrl_root", (0, 0, 0), c, None, 0.5, "ARROWS")
    body = empty(P + "_ctrl_body", (0, 0, D["leg"]), c, root, 0.3, "CUBE")
    top = body
    if neck:   # zero-length at rest, so the copy matches Dad until set_neck() is called
        for i in range(1, NECK_SEGS + 1):
            top = empty(f"{P}_ctrl_neck_{i}", (0, 0, th if i == 1 else 0.0), c, top, 0.1, "SPHERE")
            nb = box(f"{P}_neck_{i}", (0.2, 0.2, 1.0), (0, 0, 0), look["skin"], c, top, bevel=0.03, origin="b")
            nb.scale = (1, 1, 0.001)
            nb.hide_render = nb.hide_viewport = True
        head = empty(P + "_ctrl_head", (0, 0, 0), c, top, 0.2, "SPHERE")
    else:
        head = empty(P + "_ctrl_head", (0, 0, th), c, body, 0.2, "SPHERE")
    box(P + "_head", (D["head_w"], D["head_d"], D["head_h"]), (0, 0, 0), look["skin"], c, head,
        bevel=0.026, origin="b")
    build_face(P, head, c, D)
    fore = th - ARM_UP - D["hand"]
    for s, sx in (("L", 1), ("R", -1)):
        sh = empty(f"{P}_ctrl_shoulder_{s}", (sx * (tw / 2 + lw / 2), 0, th - 0.08), c, body, 0.1, "SPHERE")
        el = empty(f"{P}_ctrl_elbow_{s}", (0, 0, -(ARM_UP - 0.08)), c, sh, 0.08, "SPHERE")
        ha = empty(f"{P}_ctrl_hand_{s}", (0, 0, -fore), c, el, 0.08, "CUBE")
        box(f"{P}_hand_{s}", (lw - 0.012, dp - 0.012, D["hand"]), (0, 0, 0), look["skin"], c, ha,
            bevel=0.012, origin="t", flat="t")
        hip = empty(f"{P}_ctrl_hip_{s}", (sx * lw / 2, 0, 0), c, body, 0.1, "SPHERE")
        box(f"{P}_thigh_{s}", (lw, dp, seg), (0, 0, 0), look["pants"], c, hip, bevel=bv, origin="t", flat="tb")
        kn = empty(f"{P}_ctrl_knee_{s}", (0, 0, -seg), c, hip, 0.08, "SPHERE")
        box(f"{P}_shin_{s}", (lw, dp, seg), (0, 0, 0), look["pants"], c, kn, bevel=bv, origin="t", flat="tb")
        empty(f"{P}_contact_ankle_{s}", (0, 0, -seg + 0.15), c, kn, 0.05, "SPHERE")
        so = empty(f"{P}_ctrl_shoe_{s}", (0, 0, -seg), c, kn, 0.1, "CUBE")
        if slippers:
            g, gd = mat("slipper"), mat("slipper_dk")
            ln = dp + 0.13
            box(f"{P}_slipper_{s}_sole", (lw + 0.03, ln, 0.03), (0, -0.065, -0.06), gd, c, so, bevel=0.012, origin="t")
            box(f"{P}_slipper_{s}_upper", (lw + 0.03, ln, 0.06), (0, -0.065, 0), g, c, so, bevel=0.02, seg=2, origin="t")
            box(f"{P}_slipper_{s}_toe", (lw + 0.03, 0.13, 0.085), (0, -dp / 2 - 0.066, 0.025), g, c, so,
                bevel=0.035, seg=2, origin="t")
            box(f"{P}_slipper_{s}_heel", (lw + 0.04, 0.07, 0.066), (0, dp / 2 - 0.032, 0.003), gd, c, so,
                bevel=0.012, origin="t")
        else:
            toe = D["toe"]
            box(f"{P}_shoe_{s}", (lw + 0.03, dp + toe + 0.02, D["shoe"]), (sx * 0.008, -toe / 2, 0), look["shoe"], c, so,
                bevel=0.02, origin="t")
            if D.get("heel"):   # dark heel band: not in episodes 1-2; the front view stays as in the originals,
                                # only a reversed foot shows the band from the front
                box(f"{P}_shoe_{s}_heel", (lw + 0.036, 0.07, D["shoe"] + 0.004), (sx * 0.008, dp / 2 - 0.022, 0.002),
                    mat("shoe_heel"), c, so, bevel=0.012, origin="t")
    return root


def add_top(P, c, D, m_torso, m_upper, m_fore):
    """One clothing layer: torso plus one visible shell per arm segment (no hidden inner sleeves)."""
    bv, tw, th, dp = D["bevel"], D["torso_w"], D["torso_h"], D["depth"]
    lw = tw / 2
    body = bpy.data.objects[P + "_ctrl_body"]
    fore = th - ARM_UP - D["hand"]
    box(f"{P}_torso__{c}", (tw, dp, th), (0, 0, 0), m_torso, c, body, bevel=bv, origin="b")
    for s in ("L", "R"):
        sh = bpy.data.objects[f"{P}_ctrl_shoulder_{s}"]
        el = bpy.data.objects[f"{P}_ctrl_elbow_{s}"]
        box(f"{P}_upperarm_{s}__{c}", (lw, dp, ARM_UP), (0, 0, 0.08), m_upper, c, sh, bevel=bv, origin="t", flat="b")
        box(f"{P}_forearm_{s}__{c}", (lw, dp, fore), (0, 0, 0), m_fore, c, el, bevel=bv, origin="t", flat="tb")


def add_hoodie(P, c, D):
    red, dk, cord = mat("hoodie"), mat("hoodie_dk"), mat("cord")
    tw, th, dp = D["torso_w"], D["torso_h"], D["depth"]
    add_top(P, c, D, red, red, red)
    body = bpy.data.objects[P + "_ctrl_body"]
    fy = -dp / 2
    for s, sx in (("L", 1), ("R", -1)):
        box(f"{P}_cord_{s}", (0.036, 0.014, 0.2), (sx * 0.09, fy - 0.005, th - 0.1), cord, c, body,
            bevel=0.004, origin="t")
    box(P + "_pocket", (0.39, 0.016, 0.14), (0, fy - 0.005, 0.1), dk, c, body, bevel=0.006, origin="b")
    # hood: a compact roll behind the neck, kept below the hair so a head tilt does not clip it
    box(P + "_hood", (0.44, 0.2, 0.22), (0, dp / 2 + 0.035, th - 0.215), red, c, body, bevel=0.05, seg=2, origin="b")


def add_white_shirt(P, c, D):
    add_top(P, c, D, mat("white"), mat("white"), mat("skin"))


def add_kid_hair(P, c, D):
    m = mat("hair")
    head = bpy.data.objects[P + "_ctrl_head"]
    hw, hd, hh = D["head_w"], D["head_d"], D["head_h"]
    box(P + "_hair_cap", (hw + 0.06, hd + 0.06, 0.1), (0, 0, hh - 0.04), m, c, head, bevel=0.025, seg=2, origin="b")
    for i, x in enumerate((-0.187, 0.0, 0.187)):
        box(f"{P}_hair_tuft_{i + 1}", (0.165, 0.25, 0.115), (x, -hd / 2 + 0.075, hh + 0.066), m, c, head,
            bevel=0.03, seg=2, rot=(14, 0, 0))
    for s, sx in (("L", 1), ("R", -1)):
        box(f"{P}_hair_side_{s}", (0.075, hd * 0.74, hh * 0.67), (sx * (hw / 2 + 0.015), hd * 0.15, hh * 0.35), m, c, head,
            bevel=0.02, seg=2, origin="b")
    box(P + "_hair_back", (hw + 0.06, 0.06, hh * 0.72), (0, hd / 2 + 0.005, hh * 0.30), m, c, head, bevel=0.02, seg=2, origin="b")


def add_dad_hair(P, c, D):
    m = mat("dad_hair")
    head = bpy.data.objects[P + "_ctrl_head"]
    hw, hd, hh = D["head_w"], D["head_d"], D["head_h"]
    box(P + "_hair_slab", (hw + 0.07, hd + 0.07, 0.12), (0, -0.005, hh - 0.035), m, c, head, bevel=0.038, seg=2, origin="b")
    # beard: a thick bar across the chin that sticks out in front of the face and rests on the chest
    box(P + "_beard", (hw + 0.07, hd * 0.62, 0.17), (0, -hd / 2 - 0.045, 0.0), m, c, head,
        bevel=0.04, seg=2, origin="f")


def set_costume(P, which):
    """KID: 'HOODIE' or 'WHITE'. Toggles the two costume collections."""
    for k in ("HOODIE", "WHITE"):
        c = bpy.data.collections.get(f"{P}_COSTUME_{k}")
        if c is not None:
            c.hide_render = c.hide_viewport = (k != which)
    bpy.data.objects[P + "_ctrl_root"]["costume"] = which


def pose(P, **rot):
    """pose('KID', shoulder_R=(-60,0,0), elbow_R=(-50,0,0), head=(-10,0,20)); degrees, XYZ."""
    for part, r in rot.items():
        bpy.data.objects[f"{P}_ctrl_{part}"].rotation_euler = [rad(a) for a in r]


def rest_pose(P):
    """Zero every control of a human and undo stretching, prone tricks and reversed feet."""
    D = DIMS[P]
    for ob in bpy.data.objects:
        n = ob.name
        if n.startswith(P + "_ctrl_") and not n.endswith("_face") and "_eye_" not in n:
            ob.rotation_euler = (0, 0, 0)
    head = bpy.data.objects[P + "_ctrl_head"]
    if f"{P}_ctrl_neck_1" in bpy.data.objects:
        set_neck(P, 0.0, 0.0)
        head.location = (0, 0, 0)
    else:
        head.location = (0, 0, D["torso_h"])
    stretch_legs(P, 1.0)
    place(P, (0, 0, 0))


def place(P, loc, rz=0.0):
    r = bpy.data.objects[P + "_ctrl_root"]
    r.location = loc
    r.rotation_euler = (0, 0, rad(rz))


def stretch_legs(P, f):
    """Lengthen the legs only: shoes, torso and head keep their size."""
    D = DIMS[P]
    seg = (D["leg"] - D["shoe"]) / 2
    for s in ("L", "R"):
        bpy.data.objects[f"{P}_thigh_{s}"].scale = (1, 1, f)
        bpy.data.objects[f"{P}_shin_{s}"].scale = (1, 1, f)
        bpy.data.objects[f"{P}_ctrl_knee_{s}"].location.z = -seg * f
        bpy.data.objects[f"{P}_ctrl_shoe_{s}"].location.z = -seg * f
        bpy.data.objects[f"{P}_contact_ankle_{s}"].location.z = -seg * f + 0.15
    bpy.data.objects[P + "_ctrl_body"].location.z = D["shoe"] + 2 * seg * f


def set_neck(P, seg_len, step_deg):
    """Copy only: a neck of NECK_SEGS segments. seg_len 0 hides it; step_deg bends each joint forward."""
    for i in range(1, NECK_SEGS + 1):
        ctrl = bpy.data.objects[f"{P}_ctrl_neck_{i}"]
        nb = bpy.data.objects[f"{P}_neck_{i}"]
        ctrl.rotation_euler = (rad(step_deg), 0, 0)
        if i > 1:
            ctrl.location.z = seg_len
        nb.scale = (1, 1, max(seg_len, 0.001))
        nb.hide_render = nb.hide_viewport = seg_len <= 0.0
    bpy.data.objects[P + "_ctrl_head"].location.z = seg_len


def feet_backwards(P, on=True):
    """Turn both shoes by 180 degrees at the ankle. Knees stay in front."""
    for s in ("L", "R"):
        bpy.data.objects[f"{P}_ctrl_shoe_{s}"].rotation_euler = (0, 0, rad(180 if on else 0))


def lay_prone(P, x, y_face):
    """Lie on the stomach, head to -Y with the chin on the floor and the face upright.
    y_face is the world Y of the face. Needs 0.62 of clearance for the kid's hair."""
    D = DIMS[P]
    hd, dp, th = D["head_d"], D["depth"], D["torso_h"]
    gap = hd / 2 + 0.07
    root = bpy.data.objects[P + "_ctrl_root"]
    root.rotation_euler = (rad(90), 0, 0)
    root.location = (x, y_face + hd / 2 + gap + D["leg"] + th, dp / 2 + 0.002)
    head = bpy.data.objects[P + "_ctrl_head"]
    head.location = (0, -dp / 2, th + gap)
    head.rotation_euler = (rad(-90), 0, 0)
    for s in ("L", "R"):
        bpy.data.objects[f"{P}_ctrl_shoe_{s}"].rotation_euler = (rad(90), 0, 0)


def build_kid(P="KID", costumes=("HOODIE", "WHITE")):
    coll(P)
    look = dict(skin=mat("skin"), pants=mat("jeans"), shoe=mat("shoe"))
    root = build_human(P, P, KID_DIMS, look)
    add_kid_hair(P, P, KID_DIMS)
    for k in costumes:
        coll(f"{P}_COSTUME_{k}", P)
        (add_hoodie if k == "HOODIE" else add_white_shirt)(P, f"{P}_COSTUME_{k}", KID_DIMS)
    set_costume(P, costumes[0])
    set_face(P, "neutral")
    return root


def build_dad(P="DAD", slippers=False, neck=False):
    coll(P)
    look = dict(skin=mat("skin"), pants=mat("dad_pants"), shoe=mat("dad_shoe"))
    root = build_human(P, P, DAD_DIMS, look, slippers=slippers, neck=neck)
    add_dad_hair(P, P, DAD_DIMS)
    add_top(P, P, DAD_DIMS, mat("dad_top"), mat("dad_top"), mat("dad_top"))
    set_face(P, "neutral")
    return root


# ----------------------------------------------------------------------------- crawler
CR = dict(body=(0.56, 1.05, 0.15), sh_x=0.33, sh_y=-0.42, arm1=0.62, arm2=0.62,
          palm=(0.15, 0.18, 0.045), ft=0.026, fa=0.15, fb=0.13, thumb=(0.035, 0.09, 0.08),
          leg1=0.36, leg2=0.36)


def build_crawler(P="CRAWLER"):
    """The protector: flat black body, very long arms, big slanted head, two huge glowing eyes,
    no mouth, six fingers per hand (five + thumb), every finger with two joints.
    Built lying on its belly, head to -Y. Arms and fingers run along local -Y."""
    c = P
    coll(c)
    blk = mat("crawler", 0.75)
    glow = mat("glow", 0.5, emit=5.0)
    bw, bl, bt = CR["body"]
    root = empty(P + "_ctrl_root", (0, 0, 0), c, None, 0.5, "ARROWS")
    body = empty(P + "_ctrl_body", (0, 0, bt / 2 + 0.01), c, root, 0.3, "CUBE")
    box(P + "_body", (bw, bl, bt), (0, 0.025, 0), blk, c, body, bevel=0.04, seg=2)
    head = empty(P + "_ctrl_head", (0, -0.5, 0.08), c, body, 0.25, "SPHERE", rot=(0, 13, 0))
    box(P + "_head", (0.56, 0.42, 0.36), (0, -0.2, 0.1), blk, c, head, bevel=0.035, seg=2)
    for s, sx in (("L", 1), ("R", -1)):
        eye = empty(f"{P}_ctrl_eye_{s}", (sx * 0.135, -0.4125, 0.115), c, head, 0.05, "CIRCLE")
        flat_mesh(f"{P}_eye_{s}_glow", [p_disc(0.105, 0.105, 40)], glow, c, eye)
        flat_mesh(f"{P}_eye_{s}_pupil", [p_disc(0.026, 0.026, 20)], mat("ink", 0.8), c, eye, (0, -0.002, 0))
    pw, pl, pt = CR["palm"]
    ft, fa, fb = CR["ft"], CR["fa"], CR["fb"]
    tt, ta, tb = CR["thumb"]
    for s, sx in (("L", 1), ("R", -1)):
        sh = empty(f"{P}_ctrl_shoulder_{s}", (sx * CR["sh_x"], CR["sh_y"], 0.04), c, body, 0.1, "SPHERE")
        box(f"{P}_upperarm_{s}", (0.07, CR["arm1"], 0.07), (0, 0, 0), blk, c, sh, bevel=0.015, origin="k")
        el = empty(f"{P}_ctrl_elbow_{s}", (0, -CR["arm1"], 0), c, sh, 0.08, "SPHERE")
        box(f"{P}_forearm_{s}", (0.06, CR["arm2"], 0.06), (0, 0, 0), blk, c, el, bevel=0.015, origin="k")
        ha = empty(f"{P}_ctrl_hand_{s}", (0, -CR["arm2"], 0), c, el, 0.08, "CUBE")   # wrist
        box(f"{P}_palm_{s}", (pw, pl, pt), (0, 0, 0), blk, c, ha, bevel=0.012, origin="k")
        empty(f"{P}_contact_palm_{s}", (0, -pl / 2, -pt / 2), c, ha, 0.04, "SPHERE")
        for i in range(1, 6):   # fingers 1..5, index next to the thumb
            fx = -sx * (i - 3) * 0.03
            a = empty(f"{P}_ctrl_finger_{s}_{i}a", (fx, -pl, 0), c, ha, 0.03, "SPHERE")
            box(f"{P}_finger_{s}_{i}a", (ft, fa, ft), (0, 0, 0), blk, c, a, bevel=0.007, origin="k")
            b = empty(f"{P}_ctrl_finger_{s}_{i}b", (0, -fa, 0), c, a, 0.03, "SPHERE")
            box(f"{P}_finger_{s}_{i}b", (ft * 0.9, fb, ft * 0.9), (0, 0, 0), blk, c, b, bevel=0.007, origin="k")
        # thumb = finger 0: sits beside the palm, on the body side; z-rotation folds it next to the index
        a = empty(f"{P}_ctrl_finger_{s}_0a", (-sx * (pw / 2 + tt / 2 - 0.006), -0.05, 0), c, ha, 0.03, "SPHERE")
        a.rotation_mode = "ZXY"
        box(f"{P}_finger_{s}_0a", (tt, ta, tt), (0, 0, 0), blk, c, a, bevel=0.008, origin="k")
        b = empty(f"{P}_ctrl_finger_{s}_0b", (0, -ta, 0), c, a, 0.03, "SPHERE")
        box(f"{P}_finger_{s}_0b", (tt * 0.9, tb, tt * 0.9), (0, 0, 0), blk, c, b, bevel=0.008, origin="k")
        hip = empty(f"{P}_ctrl_hip_{s}", (sx * 0.18, 0.5, 0), c, body, 0.1, "SPHERE")
        box(f"{P}_thigh_{s}", (0.08, CR["leg1"], 0.08), (0, 0, 0), blk, c, hip, bevel=0.015, origin="f")
        kn = empty(f"{P}_ctrl_knee_{s}", (0, CR["leg1"], 0), c, hip, 0.08, "SPHERE")
        box(f"{P}_shin_{s}", (0.07, CR["leg2"], 0.07), (0, 0, 0), blk, c, kn, bevel=0.015, origin="f")
        fo = empty(f"{P}_ctrl_foot_{s}", (0, CR["leg2"], 0), c, kn, 0.08, "CUBE")
        box(f"{P}_foot_{s}", (0.1, 0.16, 0.045), (0, 0, 0), blk, c, fo, bevel=0.012, origin="f")
    crawler_rest(P)
    return root


def fingers(P, s, base=0.0, mid=0.0, which=(1, 2, 3, 4, 5), thumb=None):
    """Curl fingers towards the palm (degrees). thumb=(fold, base, mid): fold 55 = spread, 0 = beside the index."""
    for i in which:
        bpy.data.objects[f"{P}_ctrl_finger_{s}_{i}a"].rotation_euler = (rad(base), 0, 0)
        bpy.data.objects[f"{P}_ctrl_finger_{s}_{i}b"].rotation_euler = (rad(mid), 0, 0)
    if thumb is not None:
        sx = 1 if s == "L" else -1
        bpy.data.objects[f"{P}_ctrl_finger_{s}_0a"].rotation_euler = (rad(thumb[1]), 0, rad(-sx * thumb[0]))
        bpy.data.objects[f"{P}_ctrl_finger_{s}_0b"].rotation_euler = (rad(thumb[2]), 0, 0)


def crawler_reach(P, s, wrist, pole, finger_dir, palm_normal):
    """Put a wrist at a world point and orient the hand: fingers along finger_dir, palm facing palm_normal."""
    o = bpy.data.objects
    ik2(o[f"{P}_ctrl_shoulder_{s}"], o[f"{P}_ctrl_elbow_{s}"], CR["arm1"], CR["arm2"], wrist, pole)
    set_world_rot(o[f"{P}_ctrl_hand_{s}"], rot_y(-Vector(finger_dir), -Vector(palm_normal)))


def crawler_rest(P="CRAWLER"):
    for ob in bpy.data.objects:
        if ob.name.startswith(P + "_ctrl_") and "_eye_" not in ob.name:
            ob.rotation_euler = (0, 0, 0)
    bpy.data.objects[P + "_ctrl_head"].rotation_euler = (0, rad(13), 0)
    for s in ("L", "R"):
        fingers(P, s, 8, 12, thumb=(55, 0, 10))
        bpy.data.objects[f"{P}_ctrl_knee_{s}"].rotation_euler = (rad(-100), 0, 0)   # shins folded up
    crawler_gaze(P, 0, 0)


def crawler_gaze(P, x, z):
    """Move both pupils inside the glowing eyes (-1..1)."""
    for s in ("L", "R"):
        pu = bpy.data.objects[f"{P}_eye_{s}_pupil"]
        pu.location.x, pu.location.z = x * 0.07, z * 0.07


# ----------------------------------------------------------------------------- bedroom
RX, RY, RH, WT = 2.1, 2.3, 2.95, 0.15            # half width, half depth, height, wall thickness
WIN = dict(x0=-0.55, x1=1.35, z0=1.05, z1=2.2)   # north wall
DOOR = dict(x0=-1.75, x1=-0.8, z1=2.25)          # south wall, opposite the bed's foot end
BED = dict(x0=-2.05, x1=0.10, y0=-0.05, y1=2.25, clear=0.64)   # clear = free height under the frame
MARK_DAD_FACE = (0.42, 0.9, 0.32)                # where the copy's face ends up beside the bed


def build_room():
    c = "ROOM"
    coll(c)
    wall, flr = mat("wall"), mat("floor")
    P = lambda n, s, l, m, **k: box("ROOM_" + n, s, l, m, c, None, bevel=k.pop("bevel", 0), **k)
    P("floor", (2 * RX + 2 * WT, 2 * RY + 2 * WT, 0.1), (0, 0, -0.05), flr)
    P("ceiling", (2 * RX + 2 * WT, 2 * RY + 2 * WT, 0.1), (0, 0, RH + 0.05), mat("ceiling"))
    P("wall_W", (WT, 2 * RY, RH), (-RX - WT / 2, 0, RH / 2), wall)
    P("wall_E", (WT, 2 * RY, RH), (RX + WT / 2, 0, RH / 2), wall)
    yn, ys = RY + WT / 2, -RY - WT / 2
    w = WIN
    P("wall_N_left", (w["x0"] + RX, WT, RH), ((w["x0"] - RX) / 2, yn, RH / 2), wall)
    P("wall_N_right", (RX - w["x1"], WT, RH), ((w["x1"] + RX) / 2, yn, RH / 2), wall)
    P("wall_N_below", (w["x1"] - w["x0"], WT, w["z0"]), ((w["x0"] + w["x1"]) / 2, yn, w["z0"] / 2), wall)
    P("wall_N_above", (w["x1"] - w["x0"], WT, RH - w["z1"]), ((w["x0"] + w["x1"]) / 2, yn, (RH + w["z1"]) / 2), wall)
    d = DOOR
    P("wall_S_left", (d["x0"] + RX, WT, RH), ((d["x0"] - RX) / 2, ys, RH / 2), wall)
    P("wall_S_right", (RX - d["x1"], WT, RH), ((d["x1"] + RX) / 2, ys, RH / 2), wall)
    P("wall_S_above", (d["x1"] - d["x0"], WT, RH - d["z1"]), ((d["x0"] + d["x1"]) / 2, ys, (RH + d["z1"]) / 2), wall)
    # window frame + mullion
    fw, wx, wz = mat("frame_w"), (w["x0"] + w["x1"]) / 2, (w["z0"] + w["z1"]) / 2
    ww, wh, ft = w["x1"] - w["x0"], w["z1"] - w["z0"], 0.08
    yi = RY - 0.02
    P("win_top", (ww + 2 * ft, 0.1, ft), (wx, yi, w["z1"] + ft / 2), fw, bevel=0.01)
    P("win_bottom", (ww + 2 * ft + 0.08, 0.16, ft), (wx, yi - 0.03, w["z0"] - ft / 2), fw, bevel=0.01)
    P("win_left", (ft, 0.1, wh), (w["x0"] - ft / 2, yi, wz), fw, bevel=0.01)
    P("win_right", (ft, 0.1, wh), (w["x1"] + ft / 2, yi, wz), fw, bevel=0.01)
    P("win_mullion", (0.045, 0.06, wh), (wx, yi + 0.05, wz), fw, bevel=0.006)
    # door: frame, leaf on a hinge control, handle on its own control
    dm, dx, dw = mat("door"), (d["x0"] + d["x1"]) / 2, d["x1"] - d["x0"]
    ysi = -RY + 0.02
    P("door_frame_top", (dw + 0.2, 0.12, 0.1), (dx, ysi, d["z1"] + 0.05), fw, bevel=0.01)
    P("door_frame_L", (0.1, 0.12, d["z1"]), (d["x0"] - 0.05, ysi, d["z1"] / 2), fw, bevel=0.01)
    P("door_frame_R", (0.1, 0.12, d["z1"]), (d["x1"] + 0.05, ysi, d["z1"] / 2), fw, bevel=0.01)
    hinge = empty("ROOM_ctrl_door_hinge", (d["x0"], ys, 0), c, None, 0.2, "SINGLE_ARROW")
    box("ROOM_door_leaf", (dw, 0.06, d["z1"] - 0.02), (dw / 2, 0, 0.01), dm, c, hinge, bevel=0.012, origin="b")
    hc = empty("ROOM_ctrl_door_handle", (dw - 0.1, 0.06, 1.0), c, hinge, 0.08, "SPHERE")
    box("ROOM_door_handle", (0.16, 0.035, 0.035), (-0.05, 0.03, 0), mat("clock", 0.5), c, hc, bevel=0.01)
    box("ROOM_door_handle_stem", (0.035, 0.06, 0.035), (0, 0, 0), mat("clock", 0.5), c, hc, bevel=0.008)
    # hallway behind the door, so an open door shows a warm lit space
    hall = mat("hall")
    P("hall_floor", (3.2, 2.0, 0.1), (dx, ys - WT / 2 - 1.0, -0.05), hall)
    P("hall_back", (3.2, 0.1, RH), (dx, ys - WT / 2 - 2.0, RH / 2), hall)
    P("hall_side_L", (0.1, 2.0, RH), (dx - 1.6, ys - WT / 2 - 1.0, RH / 2), hall)
    P("hall_side_R", (0.1, 2.0, RH), (dx + 1.6, ys - WT / 2 - 1.0, RH / 2), hall)
    P("hall_ceiling", (3.2, 2.0, 0.1), (dx, ys - WT / 2 - 1.0, RH + 0.05), hall)
    # rug: muted pink with a pale border, kept almost flush with the floor
    P("rug_border", (1.9, 2.7, 0.008), (1.12, -0.45, 0.004), mat("rug_edge"))
    P("rug", (1.6, 2.4, 0.012), (1.12, -0.45, 0.006), mat("rug"))
    # bed: head at the window wall, open underneath for the under-bed shots
    b = BED
    bw, bl, bx, by = b["x1"] - b["x0"], b["y1"] - b["y0"], (b["x0"] + b["x1"]) / 2, (b["y0"] + b["y1"]) / 2
    wood, cl = mat("wood"), b["clear"]
    P("bed_frame", (bw, bl, 0.11), (bx, by, cl + 0.055), wood, bevel=0.015)
    for i, (px, py) in enumerate(((b["x0"] + 0.06, b["y0"] + 0.06), (b["x1"] - 0.06, b["y0"] + 0.06),
                                  (b["x0"] + 0.06, b["y1"] - 0.06), (b["x1"] - 0.06, b["y1"] - 0.06))):
        P(f"bed_leg_{i + 1}", (0.1, 0.1, cl), (px, py, cl / 2), mat("wood_dk"), bevel=0.01)
    P("bed_headboard", (bw, 0.09, 0.95), (bx, b["y1"] - 0.045, cl + 0.475), wood, bevel=0.02)
    P("bed_mattress", (bw - 0.04, bl - 0.12, 0.15), (bx, by - 0.04, cl + 0.185), mat("mattress"), bevel=0.04, seg=3, smooth=True)
    P("bed_duvet", (bw + 0.03, bl * 0.68, 0.11), (bx, b["y0"] + bl * 0.34 - 0.01, cl + 0.31), mat("duvet"), bevel=0.045, seg=3, smooth=True)
    P("bed_pillow", (bw * 0.6, 0.42, 0.11), (bx, b["y1"] - 0.36, cl + 0.31), mat("pillow"), bevel=0.045, seg=3, smooth=True)
    # nightstand, clock (2:58), photo of young Dad with the star jacket
    nx, ny, nh = 0.45, RY - 0.3, 0.7
    P("nightstand", (0.56, 0.5, nh), (nx, ny, nh / 2), mat("wood_dk"), bevel=0.02)
    ck = box("ROOM_clock", (0.3, 0.16, 0.15), (nx + 0.08, ny - 0.1, nh), mat("clock", 0.45), c, None, bevel=0.02, origin="b")
    flat_mesh("ROOM_clock_digits", clock_digits("2:58"), mat("digit", 0.5, emit=3.0), c, ck, (0, -0.0815, 0.075))
    fr = box("ROOM_photo_frame", (0.2, 0.03, 0.26), (nx - 0.15, ny + 0.1, nh), mat("photo"), c, None, bevel=0.008, origin="b", rot=(-8, 0, 12))
    flat_mesh("ROOM_photo_picture", [p_rect(0.15, 0.2)], mat("photo_in", 0.8), c, fr, (0, -0.0165, 0.13))
    flat_mesh("ROOM_photo_star", [p_star(0.016)], mat("eye", 0.8), c, fr, (-0.018, -0.018, 0.125))
    empty("ROOM_mark_dad_face", MARK_DAD_FACE, c, None, 0.15, "SPHERE")


def open_door(deg):
    """0 = closed, about 85 = open into the room."""
    bpy.data.objects["ROOM_ctrl_door_hinge"].rotation_euler = (0, 0, rad(deg))


def clock_digits(text, w=0.036, h=0.07, t=0.009, gap=0.014):
    segs = {"a": (0, h / 2, w, t), "g": (0, 0, w, t), "d": (0, -h / 2, w, t),
            "f": (-w / 2, h / 4, t, h / 2), "b": (w / 2, h / 4, t, h / 2),
            "e": (-w / 2, -h / 4, t, h / 2), "c": (w / 2, -h / 4, t, h / 2)}
    table = {"0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc", "5": "afgcd",
             "6": "afgecd", "7": "abc", "8": "abcdefg", "9": "abcdfg"}
    width = sum((w + gap) if ch != ":" else gap * 1.4 for ch in text) - gap
    x = -width / 2
    polys = []
    for ch in text:
        if ch == ":":
            polys += [p_rect(t, t, x + t / 2, z) for z in (h / 4, -h / 4)]
            x += gap * 1.4
            continue
        for sgm in table[ch]:
            ox, oz, sw, sh = segs[sgm]
            polys.append(p_rect(sw, sh, x + w / 2 + ox, oz))
        x += w + gap
    return polys


# ----------------------------------------------------------------------------- street lamp + exterior
LAMP = dict(base=(1.9, RY + 2.4, GROUND_Z), l1=3.7, l2=2.6, head=(0.25, RY + 0.75, 2.08))


def build_lamp():
    """Bent street lamp outside the bedroom window. Fixed base, two joints, separate head control.
    The white face and the spot light hang on the head control and turn together. No eyes."""
    c = "LAMP"
    coll(c)
    m = mat("lamp", 0.6)
    base = empty("LAMP_ctrl_base", LAMP["base"], c, None, 0.4, "CUBE")
    box("LAMP_foot", (0.3, 0.3, 0.25), (0, 0, 0), m, c, base, bevel=0.03, origin="b")
    j1 = empty("LAMP_ctrl_joint_1", (0, 0, 0.2), c, base, 0.3, "SPHERE")
    box("LAMP_pole_1", (0.13, 0.13, LAMP["l1"]), (0, 0, 0), m, c, j1, bevel=0.02, origin="b")
    j2 = empty("LAMP_ctrl_joint_2", (0, 0, LAMP["l1"]), c, j1, 0.3, "SPHERE")
    box("LAMP_pole_2", (0.12, 0.12, LAMP["l2"]), (0, 0, 0), m, c, j2, bevel=0.02, origin="b")
    hd = empty("LAMP_ctrl_head", (0, 0, LAMP["l2"]), c, j2, 0.35, "CONE")
    box("LAMP_head", (0.78, 0.16, 0.42), (0, -0.05, 0), m, c, hd, bevel=0.03)
    flat_mesh("LAMP_face", [p_rect(0.64, 0.3)], mat("lamp_face", 0.4, emit=6.0), c, hd, (0, -0.132, 0))
    ld = bpy.data.lights.new("LAMP_spot", "SPOT")
    ld.energy, ld.spot_size, ld.spot_blend = 9000.0, rad(26), 0.3
    ld.shadow_soft_size, ld.color = 0.1, (1.0, 0.93, 0.8)
    lo = bpy.data.objects.new("LAMP_spot", ld)
    _finish(lo, c, hd, (0, -0.15, 0), (90, 0, 0))
    lamp_head_to(LAMP["head"])
    aim_lamp((-0.4, 0.6, 0.9))
    return hd


def lamp_head_to(point):
    """Bend the two pole joints so the lamp head sits at a world point (the base stays fixed)."""
    o = bpy.data.objects
    ik2(o["LAMP_ctrl_joint_1"], o["LAMP_ctrl_joint_2"], LAMP["l1"], LAMP["l2"], point, (0.4, 1.0, 0.3), axis="+Z")


def aim_lamp(target):
    """Turn only the lamp head so its white face and its beam point at a world-space target."""
    hd = bpy.data.objects["LAMP_ctrl_head"]
    upd()
    d = Vector(target) - hd.matrix_world.translation
    set_world_rot(hd, rot_y(-d, (0, 0, 1)))


def build_exterior():
    c = "EXT"
    coll(c)
    P = lambda n, s, l, m, **k: box("EXT_" + n, s, l, m, c, None, bevel=k.pop("bevel", 0), **k)
    P("ground", (90, 70, 0.2), (0, RY + 20, GROUND_Z - 0.1), mat("ground"))
    P("street", (90, 7, 0.22), (0, RY + 9, GROUND_Z - 0.1), mat("street"))
    lit = mat("window_lit", 0.5, emit=4.0)
    for i, hx in enumerate((-13, -3.5, 6, 15.5)):
        hy = RY + 17.5
        P(f"house_{i}", (7.5, 6, 5.6), (hx, hy, GROUND_Z + 2.8), mat("house"))
        P(f"roof_{i}", (8.3, 6.8, 0.5), (hx, hy, GROUND_Z + 5.85), mat("roof"), bevel=0.05)
        for j, (wx, wz) in enumerate(((-2.0, 4.0), (1.8, 4.0), (1.8, 1.6))):
            if (i + j) % 3 != 1:
                flat_mesh(f"EXT_house_{i}_win_{j}", [p_rect(1.3, 1.4)], lit, c, None, (hx + wx, hy - 3.01, GROUND_Z + wz))
    tm = mat("tree")
    for i, tx in enumerate((-8.5, 1.2, 10.8)):
        bm = bmesh.new()
        for r, hgt, z in ((1.5, 2.4, 1.6), (1.15, 2.0, 3.0), (0.8, 1.7, 4.2)):
            geo = bmesh.ops.create_cone(bm, cap_ends=True, segments=6, radius1=r, radius2=0.0, depth=hgt)
            bmesh.ops.translate(bm, verts=geo["verts"], vec=(0, 0, z))
        me = bpy.data.meshes.new(f"EXT_tree_{i}")
        bm.to_mesh(me)
        bm.free()
        me.materials.append(tm)
        _finish(bpy.data.objects.new(f"EXT_tree_{i}", me), c, None, (tx, RY + 13.2, GROUND_Z), None)


def build_studio():
    c = "STUDIO"
    coll(c)
    m = mat("backdrop")
    box("STUDIO_floor", (16, 44, 0.1), (STUDIO_X, -16, -0.05), m, c, None, bevel=0)
    box("STUDIO_wall", (16, 0.1, 7), (STUDIO_X, 3.2, 3.5), m, c, None, bevel=0)


# ----------------------------------------------------------------------------- light + render
def _light(name, kind, c, loc, energy, color=(1, 1, 1), size=0.5, rot=None):
    ld = bpy.data.lights.new(name, kind)
    ld.energy, ld.color = energy, color
    if kind == "SUN":
        ld.angle = size
    else:
        ld.shadow_soft_size = size
    return _finish(bpy.data.objects.new(name, ld), c, None, loc, rot)


def build_lights():
    coll("LIGHT_STUDIO")
    _light("LGT_studio_key", "SUN", "LIGHT_STUDIO", (STUDIO_X - 3, -6, 8), 3.2, (1, 0.98, 0.95), rad(25), rot=(52, 0, -28))
    _light("LGT_studio_fill", "SUN", "LIGHT_STUDIO", (STUDIO_X + 4, -6, 6), 1.0, (0.9, 0.94, 1.0), rad(60), rot=(60, 0, 40))
    coll("LIGHT_DAY")
    _light("LGT_day_ceiling", "POINT", "LIGHT_DAY", (0.2, -0.2, RH - 0.25), 900, (1, 0.99, 0.97), 1.1)
    _light("LGT_day_window", "SUN", "LIGHT_DAY", (0, 10, 6), 2.0, (0.95, 0.97, 1.0), rad(40), rot=(-62, 0, 12))
    coll("LIGHT_NIGHT")
    _light("LGT_night_fill", "POINT", "LIGHT_NIGHT", (0.9, -1.2, 2.3), 150, (0.42, 0.52, 1.0), 1.4)
    _light("LGT_night_stand", "POINT", "LIGHT_NIGHT", (0.2, RY - 0.75, 1.15), 9, (1.0, 0.62, 0.38), 0.25)
    _light("LGT_night_hall", "POINT", "LIGHT_NIGHT", ((DOOR["x0"] + DOOR["x1"]) / 2, -RY - 1.3, 2.3), 160, (1.0, 0.8, 0.55), 0.6)
    _light("LGT_night_underbed", "POINT", "LIGHT_NIGHT", (-0.9, -0.9, 0.12), 7, (0.5, 0.6, 1.0), 0.5)
    _light("LGT_night_moon", "SUN", "LIGHT_NIGHT", (0, 12, 9), 0.25, (0.55, 0.68, 1.0), rad(8), rot=(-50, 0, -20))


def world(hexcol, strength):
    w = bpy.data.worlds.get("MB_world") or bpy.data.worlds.new("MB_world")
    if w.node_tree is None:
        w.use_nodes = True
    bg = next((n for n in w.node_tree.nodes if n.type == "BACKGROUND"), None)
    if bg is None:
        bg = w.node_tree.nodes.new("ShaderNodeBackground")
        out = next((n for n in w.node_tree.nodes if n.type == "OUTPUT_WORLD"), None) or w.node_tree.nodes.new("ShaderNodeOutputWorld")
        w.node_tree.links.new(bg.outputs[0], out.inputs[0])
    bg.inputs[0].default_value = srgb(hexcol)
    bg.inputs[1].default_value = strength
    SC.world = w


def light_mode(mode, exposure=0.0):
    """'studio', 'day' or 'night'. Shows one light rig and sets world + exposure."""
    for k in ("STUDIO", "DAY", "NIGHT"):
        c = bpy.data.collections["LIGHT_" + k]
        c.hide_render = c.hide_viewport = (k.lower() != mode)
    sp = bpy.data.objects["LAMP_spot"]
    sp.hide_render = sp.hide_viewport = mode != "night"
    if mode == "studio":
        world("#C6CCD8", 1.0)
    elif mode == "day":
        world("#DDE6F4", 2.2)
    else:
        world("#202D50", 0.4)
    SC.view_settings.exposure = exposure


def camera(name, lens=50.0):
    cd = bpy.data.cameras.new(name)
    cd.lens, cd.clip_start, cd.clip_end = lens, 0.03, 300.0
    cd.sensor_fit = "VERTICAL"
    return _finish(bpy.data.objects.new(name, cd), "CAMS", None, (0, 0, 0), None)


def cam(name, loc, target, lens=None, roll=0.0):
    ob = bpy.data.objects[name]
    ob.location = loc
    d = Vector(target) - Vector(loc)
    ob.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    ob.rotation_euler.rotate_axis("Z", rad(roll))
    if lens:
        ob.data.lens = lens
    return ob


def setup_render(engine=None, samples=64, res=(540, 960)):
    r = SC.render
    for e in ([engine] if engine else []) + ["BLENDER_EEVEE", "BLENDER_EEVEE_NEXT", "CYCLES"]:
        try:
            r.engine = e
            break
        except Exception:
            continue
    r.resolution_x, r.resolution_y, r.resolution_percentage = res[0], res[1], 100
    r.fps = 30
    r.film_transparent = False
    try:
        SC.view_settings.view_transform = "AgX"
        SC.view_settings.look = "None"
    except Exception:
        pass
    if r.engine == "CYCLES":
        cy = SC.cycles
        cy.device, cy.samples, cy.max_bounces = "CPU", samples, 5
        cy.use_adaptive_sampling = True
        try:
            cy.use_denoising = True
        except Exception:
            pass
    else:
        for attr, val in (("taa_render_samples", samples), ("use_shadows", True), ("use_raytracing", True)):
            try:
                setattr(SC.eevee, attr, val)
            except Exception:
                pass
    return r.engine


def render_still(path, cam_ob):
    SC.camera = cam_ob
    r = SC.render
    r.filepath = path
    try:
        r.image_settings.media_type = "IMAGE"
    except Exception:
        pass
    r.image_settings.file_format = "PNG"
    bpy.ops.render.render(write_still=True, scene=SC.name)


# ----------------------------------------------------------------------------- test views
VIEWS = ["T01_size", "T02_hoodie_front", "T02_hoodie_quarter", "T02_hoodie_back", "T02_hoodie_pose",
         "T02_white_front", "T02_white_quarter", "T02_white_back", "T02_white_pose",
         "T03_contact_before", "T03_contact_grip", "T03_hand_close", "T03_contact_after", "T03_mouth_close",
         "T04_slippers_door", "T04_copy_from_dad", "T04_copy_shoes", "T04_lamp_on_copy", "T04_copy_stretch",
         "T05_room_day", "T06_room_night"]
PARK = {"KID": -4, "DAD": -2, "DAD_COPY": 0, "KID_COPY": 2, "CRAWLER": 4}


def reset_stage():
    """Everything back to rest; the cast waits out of sight behind the studio wall."""
    for P in ("KID", "DAD", "DAD_COPY", "KID_COPY"):
        rest_pose(P)
        set_face(P, "neutral")
        feet_backwards(P, P.endswith("_COPY"))
        place(P, (STUDIO_X + PARK[P], 8.0, 0))
    set_costume("KID", "HOODIE")
    crawler_rest()
    place("CRAWLER", (STUDIO_X + PARK["CRAWLER"], 8.0, 0))
    open_door(0)
    ub = bpy.data.objects["LGT_night_underbed"]
    ub.location, ub.data.energy = (-0.9, -0.9, 0.12), 7
    lamp_head_to(LAMP["head"])
    aim_lamp((-0.4, 0.6, 0.9))


def _grip_ankle(x_kid, y_kid, back=0.0, curl=90.0):
    """Kid stands beside the bed (white shirt, facing away from it); the crawler's right hand lies on the
    outer side of his right shin with the fingers bent round onto the front. back > 0 = before contact."""
    D = DIMS["KID"]
    lw = D["torso_w"] / 2
    pw, pl, pt = CR["palm"]
    eps = 0.004
    set_costume("KID", "WHITE")
    place("KID", (x_kid, y_kid, 0), 90)                     # faces +X, legs side by side along Y
    place("CRAWLER", (x_kid - 1.52, y_kid - 0.05, 0), 90)   # head just inside the shadow under the bed
    side_y = y_kid - lw                                      # outer (south) face of the right leg
    front_x = x_kid + D["depth"] / 2                         # front face of the shin
    k = Vector((front_x + CR["ft"] / 2 + eps, side_y - pt / 2 - eps, 0.26))   # knuckle line
    wrist = k - Vector((pl, 0, 0)) - Vector((back, back * 0.6, 0))
    crawler_reach("CRAWLER", "R", wrist, (0.1, -1.0, 0.5), (1, 0, 0), (0, 1, 0))
    fingers("CRAWLER", "R", curl, 0 if curl > 60 else 15, thumb=(55, 0, 0) if curl > 60 else (55, 0, 12))
    # left hand flat on the floor, fingers spread
    sh = wpos("CRAWLER_ctrl_shoulder_L")
    crawler_reach("CRAWLER", "L", (sh.x + 0.95, sh.y + 0.12, pt / 2 + 0.003), (0, 0.6, 1), (1, 0.15, 0), (0, 0, -1))
    fingers("CRAWLER", "L", 0, 0, thumb=(55, 0, 0))


def stage(view):
    """Poses cast, props and lights for one named test view and returns its camera."""
    o = bpy.data.objects
    reset_stage()
    sx = STUDIO_X
    bedx = BED["x1"]
    if view == "T01_size":
        light_mode("studio")
        place("KID", (sx - 0.75, 0, 0))
        place("DAD", (sx + 0.75, 0, 0))
        set_face("KID", "worried")
        set_face("DAD", "angry")
        for who in ("KID", "DAD"):   # the originals stand in a slight A-pose
            pose(who, shoulder_L=(0, -8, 0), shoulder_R=(0, 8, 0))
        return cam("CAM_test", (sx, -14.8, 1.12), (sx, 0, 1.02), 62)
    if view.startswith("T02_"):
        _, costume, ang = view.split("_")
        light_mode("studio")
        set_costume("KID", "HOODIE" if costume == "hoodie" else "WHITE")
        place("KID", (sx, 0, 0), {"front": 0, "quarter": 38, "back": 180, "pose": -32}[ang])
        if ang == "pose":   # raised + bent arm and a head tilt: checks cuff/hand and hood/hair clearance
            pose("KID", shoulder_R=(-78, 0, 8), elbow_R=(-62, 0, 0), shoulder_L=(18, 0, -6), head=(-16, 0, 24),
                 hip_L=(-18, 0, 0), knee_L=(22, 0, 0), hip_R=(14, 0, 0))
            set_face("KID", "scared", (0.6, 0.3))
        return cam("CAM_test", (sx, -9.2, 1.1), (sx, 0, 1.02), 62)
    if view in ("T03_contact_before", "T03_contact_grip", "T03_hand_close"):
        light_mode("night", 1.2)
        before = view == "T03_contact_before"
        xk, yk = bedx + 0.5, 0.95
        _grip_ankle(xk, yk, back=0.45 if before else 0.0, curl=20 if before else 90)
        set_face("KID", "uneasy" if before else "scream", (0.0, -0.6))
        crawler_gaze("CRAWLER", 0.2, 0.1)
        o["LGT_night_underbed"].location = (bedx + 0.9, -0.3, 0.2)
        aim_lamp((0.9, 0.2, 0.0))
        if view == "T03_hand_close":
            return cam("CAM_test", (xk + 0.75, yk - 1.05, 0.5), (xk + 0.08, yk - 0.3, 0.24), 40)
        return cam("CAM_test", (xk + 1.5, yk - 2.25, 0.3), (xk - 0.42, yk - 0.1, 0.52), 30)
    if view in ("T03_contact_after", "T03_mouth_close"):     # both under the bed, hand over the kid's mouth, eyes on the door
        light_mode("night", 1.2)
        set_costume("KID", "WHITE")
        xk, yf = -0.60, 0.0
        lay_prone("KID", xk, yf)
        set_face("KID", "scared", (0.0, 0.2))
        place("CRAWLER", (-1.66, 0.97, 0))
        crawler_gaze("CRAWLER", 0.0, 0.1)
        D = DIMS["KID"]
        pw, pl, pt = CR["palm"]
        fing = CR["fa"] + CR["fb"]
        wrist = Vector((xk + D["head_w"] / 2 - fing - pl, yf - 0.0025 - pt / 2 - 0.004, 0.117))
        crawler_reach("CRAWLER", "L", wrist, (-0.5, -1.0, 0.25), (1, 0, 0), (0, 1, 0))
        fingers("CRAWLER", "L", 0, 0, thumb=(0, 0, 0))
        sh = wpos("CRAWLER_ctrl_shoulder_R")
        crawler_reach("CRAWLER", "R", (sh.x + 0.03, sh.y - 0.8, pt / 2 + 0.003), (-0.3, 0, 1), (0, -1, 0), (0, 0, -1))
        fingers("CRAWLER", "R", 0, 0, thumb=(55, 0, 0))
        o["LGT_night_underbed"].location = (-1.1, -1.0, 0.3)
        if view == "T03_mouth_close":
            return cam("CAM_test", (xk - 0.3, yf - 1.4, 0.27), (xk - 0.06, yf, 0.27), 24)
        return cam("CAM_test", (-1.1, -2.15, 0.22), (-1.1, 0.2, 0.42), 15)
    if view == "T04_slippers_door":     # from under the bed: the copy's slippers in the door frame
        light_mode("night", 1.0)
        open_door(84)
        dx = (DOOR["x0"] + DOOR["x1"]) / 2
        place("DAD_COPY", (dx + 0.05, -RY + 0.45, 0), 180 + 24)      # one step into the room
        pose("DAD_COPY", hip_L=(-26, 0, 0), knee_L=(34, 0, 0), hip_R=(12, 0, 0),
             shoulder_L=(14, 0, 0), shoulder_R=(-14, 0, 0))             # knees lead, toes point back
        ub = o["LGT_night_underbed"]
        ub.location, ub.data.energy = (dx + 0.3, -1.2, 0.35), 22
        return cam("CAM_test", (dx + 0.95, 1.5, 0.12), (dx + 0.05, -RY + 0.45, 0.42), 24)
    if view in ("T04_copy_from_dad", "T04_copy_shoes"):   # Dad's phone photo; this room stands in for his
        light_mode("night", 1.3)
        place("KID_COPY", (-1.0, -1.3, 0), 180 - 62)    # body almost side-on, so the shoes read in profile
        pose("KID_COPY", head=(0, 0, 44))               # the familiar face turns to the camera
        o["LGT_night_underbed"].location = (-0.3, -0.5, 0.9)
        o["LGT_night_underbed"].data.energy = 30
        aim_lamp((-1.0, -1.3, 1.2))
        if view == "T04_copy_shoes":
            return cam("CAM_test", (-0.75, 0.95, 0.1), (-1.0, -1.3, 0.34), 30)
        return cam("CAM_test", (-0.95, 0.22, 0.13), (-1.0, -1.3, 0.95), 14)
    if view in ("T04_lamp_on_copy", "T04_copy_stretch"):      # legs stretched, neck bent to the floor, the lamp turns onto the face
        light_mode("night", 1.0)
        D = DIMS["DAD_COPY"]
        f, lean, step = 1.4, 75.0, 21.0
        stretch_legs("DAD_COPY", f)
        hip_z = D["shoe"] + (D["leg"] - D["shoe"]) * f
        angs = [lean + step * i for i in range(1, NECK_SEGS + 1)]
        end_z = D["head_h"] + 0.18
        top_z = hip_z + D["torso_h"] * math.cos(rad(lean))
        seg = (top_z - end_z) / -sum(math.cos(rad(a)) for a in angs)
        fwd = D["torso_h"] * math.sin(rad(lean)) + seg * sum(math.sin(rad(a)) for a in angs)
        mx, my, _ = MARK_DAD_FACE
        place("DAD_COPY", (mx + fwd, my, 0), -90)           # faces the bed (-X)
        pose("DAD_COPY", body=(lean, 0, 0), shoulder_L=(-lean, 0, 0), shoulder_R=(-lean, 0, 0),
             hip_L=(-lean, 0, 0), hip_R=(-lean, 0, 0))
        set_neck("DAD_COPY", seg, step)
        pose("DAD_COPY", head=(0, 0, -50))                  # hangs upside down, twisted towards window and bed
        set_face("DAD_COPY", "teeth", (0.0, 0.0))
        lamp_head_to((-0.3, RY + 0.7, 2.05))
        aim_lamp(wpos("DAD_COPY_ctrl_face"))
        o["LGT_night_underbed"].location = (0.6, -0.6, 1.4)
        o["LGT_night_underbed"].data.energy = 40
        if view == "T04_copy_stretch":   # whole figure from the door side
            return cam("CAM_test", (0.75, -2.2, 1.05), (0.95, 0.9, 0.95), 15)
        return cam("CAM_test", (0.0, RY + 0.55, 1.95), (0.62, 0.9, 0.5), 21)   # the lamp's view through the window
    if view == "T05_room_day":     # loosely re-stages the EP01 01:13 frame
        light_mode("day", 0.9)
        place("KID", (-0.15, -0.45, 0))
        place("DAD", (1.15, -0.6, 0), -8)
        set_face("KID", "closed")
        set_face("DAD", "shock")
        return cam("CAM_test", (0.3, -2.25, 1.25), (0.3, 2.3, 1.32), 12)
    if view == "T06_room_night":
        light_mode("night", 1.0)
        set_costume("KID", "WHITE")
        place("KID", (0.9, 0.3, 0), -22)
        set_face("KID", "scared", (-0.5, 0.2))
        pose("KID", head=(0, 0, 18))
        aim_lamp((0.75, -0.25, 0.0))                    # warm pool on the rug in front of him
        return cam("CAM_test", (1.6, -2.05, 1.25), (0.35, 1.0, 1.0), 17)
    raise KeyError(view)


def build_all():
    target_scene()
    wipe_previous()
    COLL.clear()
    DIMS.clear()
    coll(ROOT)
    build_kid()
    build_dad()
    build_dad("DAD_COPY", slippers=True, neck=True)     # same geometry and materials as DAD
    build_kid("KID_COPY", costumes=("HOODIE",))         # wears the lost red hoodie
    build_crawler()
    build_room()
    build_lamp()
    build_exterior()
    build_studio()
    build_lights()
    coll("CAMS")
    camera("CAM_test")
    setup_render()
    stage("T01_size")
    SC.camera = bpy.data.objects["CAM_test"]
    SC["millbrook_version"] = VERSION
    return {"version": VERSION, "scene": SC.name, "objects": len(coll(ROOT).all_objects)}


def attach(scene=None):
    """Bind the helpers to a scene that build_all() already filled, without rebuilding it."""
    global SC
    SC = scene or bpy.data.scenes.get(SCENE_NAME) or bpy.context.scene
    COLL.clear()
    for c in bpy.data.collections:
        COLL[c.name] = c
    DIMS.update(KID=KID_DIMS, KID_COPY=KID_DIMS, DAD=DAD_DIMS, DAD_COPY=DAD_DIMS)
    return SC


def _cli():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    out, views, engine, samples = None, VIEWS, None, 64
    i = 0
    while i < len(argv):
        if argv[i] == "--render":
            out = argv[i + 1]; i += 1
        elif argv[i] == "--views":
            views = argv[i + 1].split(","); i += 1
        elif argv[i] == "--engine":
            engine = argv[i + 1]; i += 1
        elif argv[i] == "--samples":
            samples = int(argv[i + 1]); i += 1
        i += 1
    return out, views, engine, samples


if __name__ == "__main__":
    info = build_all()
    out, views, engine, samples = _cli()
    info["engine"] = setup_render(engine, samples)
    if out:
        os.makedirs(out, exist_ok=True)
        for v in views:
            render_still(os.path.abspath(os.path.join(out, v + ".png")), stage(v))
        stage("T01_size")
    print("MILLBROOK", info)
