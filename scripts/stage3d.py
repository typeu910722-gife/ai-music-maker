"""3D 版 MV：把同一份分鏡交給 Blender，搭立體場景、立體角色、真的攝影機，每個鏡頭輸出 clips/<鏡號>.mp4。
之後照常 mv.py render，字幕、特效、剪接、音樂都由 mv.py 接手。
  blender -b -P stage3d.py -- 分鏡.json [--shots 3,4] [--still] [--fps 24] [--size 1920x1080]
  python stage3d.py 分鏡.json ...            （已經 pip install bpy 時）
--still 每個鏡頭只算一張 stills3d/<鏡號>.png，先看構圖再算整段。"""
import argparse, json, math, os, random, subprocess, sys
from pathlib import Path
import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
PX = 500                                                                                    # 分鏡裡 500 像素 = 3D 世界 1 公尺


# ---------- 小工具 ----------
def rgb(h, k=1.0):
    h = h.lstrip("#")
    return tuple(min(1, ((int(h[i:i + 2], 16) / 255 + .055) / 1.055) ** 2.4 if int(h[i:i + 2], 16) > 10 else int(h[i:i + 2], 16) / 255 / 12.92) * k for i in (0, 2, 4)) + (1.0,)


_M = {}


def mat(color, rough=.6, glow=0.0, metal=0.0, sheen=0.0, k=1.0):
    key = (color, rough, glow, metal, sheen, k)
    if key in _M:
        return _M[key]
    m = bpy.data.materials.new(f"m{len(_M)}")
    m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = rgb(color, k)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if "Specular IOR Level" in b.inputs:
        b.inputs["Specular IOR Level"].default_value = .3
    if sheen and "Subsurface Weight" in b.inputs:                                           # 皮膚透一點光，才不會像塑膠
        b.inputs["Subsurface Weight"].default_value = sheen
        b.inputs["Subsurface Radius"].default_value = (.05, .02, .012)
    if glow:
        b.inputs["Emission Color"].default_value = rgb(color)
        b.inputs["Emission Strength"].default_value = glow
    _M[key] = m
    return m


def mesh(name, v, f, m, smooth=True, parent=None, sub=0):
    d = bpy.data.meshes.new(name)
    d.from_pydata([tuple(p) for p in v], [], f)
    d.update()
    o = bpy.data.objects.new(name, d)
    bpy.context.scene.collection.objects.link(o)
    d.materials.append(m)
    if smooth:
        d.polygons.foreach_set("use_smooth", [True] * len(d.polygons))
    if sub:
        s = o.modifiers.new("sub", "SUBSURF"); s.levels = s.render_levels = sub
    if parent:
        o.parent = parent
    return o


def box(x, y, z, w, d, h, m, parent=None, rot=0, bevel=.0):
    """中心在 x,y、底部在 z 的方塊"""
    c, s = math.cos(rot), math.sin(rot)
    v = [(x + a * w / 2 * c - b * d / 2 * s, y + a * w / 2 * s + b * d / 2 * c, z + e * h) for e in (0, 1) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    o = mesh("box", v, [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)], m, False, parent)
    if bevel:
        q = o.modifiers.new("b", "BEVEL"); q.width = bevel; q.segments = 2
    return o


def loft(name, rings, m, parent=None, n=20, cap=True, sub=1):
    """rings = [(中心x, y, z, 半徑x, 半徑y)]，一圈一圈接成身體、手腳、裙子"""
    v = [(cx + rx * math.cos(2 * math.pi * i / n), cy + ry * math.sin(2 * math.pi * i / n), z) for cx, cy, z, rx, ry in rings for i in range(n)]
    f = [(r * n + i, r * n + (i + 1) % n, (r + 1) * n + (i + 1) % n, (r + 1) * n + i) for r in range(len(rings) - 1) for i in range(n)]
    if cap:
        f += [tuple(range(n))[::-1], tuple((len(rings) - 1) * n + i for i in range(n))]
    return mesh(name, v, f, m, True, parent, sub)


def ball(p, r, m, parent=None, scale=(1, 1, 1), n=24):
    v, f = [], []
    for j in range(n // 2 + 1):
        a = math.pi * j / (n // 2)
        for i in range(n):
            b = 2 * math.pi * i / n
            v.append((p[0] + r * scale[0] * math.sin(a) * math.cos(b), p[1] + r * scale[1] * math.sin(a) * math.sin(b), p[2] + r * scale[2] * math.cos(a)))
    for j in range(n // 2):
        for i in range(n):
            f.append((j * n + i, (j + 1) * n + i, (j + 1) * n + (i + 1) % n, j * n + (i + 1) % n))
    return mesh("ball", v, f, m, True, parent)


def limb(a, b, r0, r1, m, parent=None):
    """從 a 到 b 的一段手臂或腿，兩端圓的"""
    a, b = Vector(a), Vector(b)
    q = (b - a).to_track_quat("Z", "Y").to_matrix()
    L, n, v, f = (b - a).length, 14, [], []
    pr = [(-r0 * .85, r0 * .5), (-r0 * .45, r0 * .88), (0, r0), (L * .5, (r0 + r1) / 2), (L, r1), (L + r1 * .45, r1 * .88), (L + r1 * .85, r1 * .5)]
    for z, r in pr:
        for i in range(n):
            v.append(a + q @ Vector((r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n), z)))
    f = [(k * n + i, k * n + (i + 1) % n, (k + 1) * n + (i + 1) % n, (k + 1) * n + i) for k in range(len(pr) - 1) for i in range(n)] + [tuple(range(n))[::-1], tuple((len(pr) - 1) * n + i for i in range(n))]
    return mesh("limb", v, f, m, True, parent)


def lamp(kind, p, power, color="#ffffff", size=1.0, look=None):
    d = bpy.data.lights.new("L", kind)
    d.energy, d.color = power, rgb(color)[:3]
    if kind == "AREA":
        d.size = size
    elif kind == "SUN":
        d.angle = .03
    else:
        d.shadow_soft_size = size
    o = bpy.data.objects.new("L", d)
    bpy.context.scene.collection.objects.link(o)
    o.location = p
    if look:
        o.rotation_euler = (Vector(look) - Vector(p)).to_track_quat("-Z", "Y").to_euler()
    return o


def ease(k, x):
    x = min(1, max(0, x))
    return x if k == "linear" else x * x if k == "in" else 1 - (1 - x) ** 2 if k == "out" else 1 - (1 - x) ** 5 if k == "snap" else x * x * (3 - 2 * x)


def two(v, d=None):
    v = d if v is None else v
    return (v[0], v[-1]) if isinstance(v, (list, tuple)) else (v, v)


# ---------- 角色 ----------
# 手的位置（以頭的大小為單位；x 右、y 往鏡頭是負、z 從腳底往上的比例），手肘自動算
POSE = {
    "stand": ((-.27, -.02, .47), (.27, -.02, .47)), "shy": ((-.05, -.17, .52), (.05, -.17, .52)), "offer": ((-.10, -.42, .66), (.24, 0, .48)), "phone": ((-.06, -.24, .70), (.08, -.20, .66)),
    "cling": ((-.08, -.14, .70), (.08, -.14, .66)), "reach": ((-.18, -.46, .76), (.18, -.46, .76)), "back": ((-.26, -.26, .80), (.26, -.26, .80)), "run": ((-.26, -.22, .62), (.26, .16, .56)),
    "umbrella": ((-.10, -.18, .72), (.26, 0, .48)), "desk": ((-.14, -.30, .60), (.14, -.30, .60)), "chin": ((-.09, -.13, .825), (.20, -.20, .56)), "shush": ((-.012, -.150, .865), (.26, 0, .48)),
    "door": ((-.34, -.30, .62), (.26, 0, .48)), "knees": ((-.10, -.36, .40), (.10, -.36, .40)), "sit": ((-.14, -.30, .44), (.14, -.30, .44))}
# 眼睛張開、眉毛角度、嘴（寬、笑、開）
FACE = {"neutral": (1, 0, .045, .0, 0), "shy": (.85, .15, .035, .35, 0), "smile": (.9, .1, .06, .8, 0), "scared": (1.2, .35, .045, -.5, .7), "blank": (1, 0, .04, 0, 0), "sad": (.75, .4, .045, -.7, 0), "cry": (.6, .5, .055, -.8, .3),
        "angry": (.85, -.5, .05, -.6, 0), "creepy": (1.12, -.12, .085, 1.0, 0), "closed": (.05, .1, .045, .5, 0), "cold": (.7, -.1, .04, -.1, 0), "shock": (1.3, .3, .035, 0, 1), "sing": (.85, .2, .05, .3, .8), "empty": (1, 0, .04, .15, 0)}


class Figure:
    """anime 比例的立體人物。設定來自分鏡的 cast，2D、3D 共用同一份，所以造型一致。"""

    def __init__(s, d, age, pose="stand", face="neutral", back=False):
        s.d, s.kid = d, age == "child"
        c = {**d, **d.get(age, {})}
        s.H = 1.22 if s.kid else 1.62 if d.get("body", "f") == "f" else 1.74
        s.hr = .148 if s.kid else .136                                                      # 頭的半徑，比真人大一點，才有動畫感
        s.root = bpy.data.objects.new("fig", None)
        bpy.context.scene.collection.objects.link(s.root)
        s.sit = pose in ("knees", "sit", "desk")
        s.drop = s.H * (.40 if pose == "knees" else .23) if s.sit else 0                    # 坐下時整個上半身往下
        s.skin = mat(d.get("skin", "#f8e4dc"), .55, sheen=.15)
        s.sway, s.lids, s.mouths = [], [], []
        s.body(c, pose); s.head = s.make_head(c, face)

    def z(s, k):
        return s.H * k - (s.drop if k > .45 else 0)

    def body(s, c, pose):
        H, R, f = s.H, s.root, s.d.get("body", "f") == "f"
        top, bot = mat(c.get("top", "#888888"), .8), mat(c.get("bottom", "#333344"), .8)
        w = H * ((.064 if s.kid else .068) if f else (.068 if s.kid else .084))
        z = s.z
        loft("torso", [(0, 0, z(.50), w * 1.05, w * .72), (0, 0, z(.60), w * (.80 if f else .95), w * .62), (0, -.004, z(.70), w * 1.06, w * .82), (0, 0, z(.765), w * 1.10, w * .66), (0, 0, z(.800), w * .72, w * .52), (0, 0, z(.825), w * .42, w * .42)], top, R)
        limb((0, .005, z(.81)), (0, 0, z(.865)), H * .021, H * .020, s.skin, R)
        if c.get("collar"):
            loft("collar", [(0, 0, z(.800), w * .66, w * .54), (0, 0, z(.835), w * .40, w * .40)], mat(c["collar"], .7), R)
        if c.get("open"):
            loft("inner", [(0, -w * .30, z(.52), w * .36, w * .50), (0, -w * .30, z(.80), w * .30, w * .36)], mat(c["open"], .8), R)
        if c.get("belt"):
            loft("belt", [(0, 0, z(.595), w * .90, w * .70), (0, 0, z(.615), w * .90, w * .70)], mat(c["belt"], .4), R, sub=0)
        hip, foot = w * .48, H * .026
        for q in (-1, 1):
            leg = mat(c.get("legs") or (c.get("bottom", "#333344") if not c.get("skirt") else s.d.get("skin", "#f8e4dc")), .75)
            st = .10 * q if pose == "run" else 0
            if pose == "knees":
                a, k, e = (hip * q, 0, z(.50)), (hip * .8 * q, -H * .20, H * .30), (hip * .7 * q, -H * .16, H * .03)
            elif s.sit:
                a, k, e = (hip * q, 0, z(.50)), (hip * q, -H * .23, H * .275), (hip * q, -H * .22, H * .03)
            else:
                a, k, e = (hip * q, 0, z(.50)), (hip * .95 * q, -st * H - .01, H * .27), (hip * .9 * q, st * H * 1.4, H * .035)
            limb(a, k, H * .046, H * .034, leg, R); limb(k, e, H * .034, H * .022, mat(c["socks"], .8) if c.get("socks") else leg, R)
            loft("shoe", [(e[0], e[1] - H * .025, 0, foot * .95, H * .062), (e[0], e[1] - H * .022, H * .018, foot, H * .060), (e[0], e[1] - H * .006, H * .040, foot * .8, H * .036)], mat(c.get("shoes", "#1c1a22"), .4), R)
        if c.get("skirt"):
            L = min(.44, .30 * c["skirt"]) * H
            n = 48
            rs = []
            base = z(.60)
            if s.sit:
                rs = [(0, 0, base, w * .95, w * .74), (0, -H * .05, z(.52), w * 1.6, w * 1.7), (0, -H * .12, H * .31, w * 1.9, w * 2.5), (0, -H * .13, H * .31 - L * .5, w * 2.0, w * 2.5)]
            else:
                rs = [(0, 0, base - L * t, w * (.9 + 1.25 * t), w * (.72 + 1.15 * t)) for t in (0, .15, .4, .7, 1)]
            o = loft("skirt", rs, bot, R, n, False, 1)
            for i, v in enumerate(o.data.vertices):                                         # 裙褶
                r, a = i // n, i % n
                k = 1 + .07 * (r / (len(rs) - 1)) * math.cos(a * math.pi * 2 * 12 / n)
                v.co.x *= k; v.co.y = (v.co.y - rs[r][1]) * k + rs[r][1]
            q = o.modifiers.new("t", "SOLIDIFY"); q.thickness = .006
        P = POSE.get(pose, POSE["stand"])
        sleeve = mat(c.get("top", "#888888"), .8)
        for q, h in zip((-1, 1), P):
            sh = Vector((q * w * 1.08, 0, z(.770)))
            hand = Vector((h[0] * H * .72 * (1 if f else 1.08), h[1] * H * .72, h[2] * H - (s.drop if h[2] > .45 and s.sit else 0)))
            if pose in ("shush", "chin") and q == -1:                                        # 對準嘴唇或下巴
                face_z = s.z(.862) + s.hr * 1.02
                hand = Vector((-.012, -s.hr - .030, face_z - s.hr * .70 - H * .058)) if pose == "shush" else Vector((-.035, -s.hr * .72, face_z - s.hr * 1.12 - H * .05))
            mid = (sh + hand) / 2
            L = H * .165
            gap = math.sqrt(max(0, L * L - ((hand - sh).length / 2) ** 2))
            el = mid + (Vector((q * .75, .35, -.55)).normalized() * gap)
            short = c.get("short_sleeve")
            limb(sh, el, H * .0235, H * .019, sleeve, R); limb(el, hand, H * .019 if not short else H * .016, H * .018 if not short else H * .0125, sleeve if not short else s.skin, R)
            dr = (hand - el).normalized()
            if pose == "shush" and q == -1:
                dr = Vector((0, 0, 1))
            pm = hand + dr * H * .024
            ball(pm, H * .0165, s.skin, R, (1, .72, 1.1), 14)
            for k in range(4):                                                              # 手指
                side = Vector((1, 0, 0)) if abs(dr.x) < .7 else Vector((0, 1, 0))
                a = pm + dr * H * .014 + side * (k - 1.5) * H * .0070
                n = H * (.036 if not (pose == "shush" and q == -1) else (.045 if k == 1 else .012))
                limb(a, a + dr * n, H * .0044, H * .0034, s.skin, R)
            if pose in ("offer",) and q == -1:
                ball(pm + dr * H * .05 + Vector((0, 0, .02)), .018, mat("#d3203a", .15), R)
            if pose == "phone" and q == -1:
                box(pm.x, pm.y - .02, pm.z - .02, .075, .009, .15, mat("#15151c", .2), R); box(pm.x, pm.y - .012, pm.z - .012, .066, .002, .134, mat("#a8c8ff", .3, 3), R)
            if pose == "umbrella" and q == -1:
                s.umbrella(pm, c.get("umbrella") or "#d3142c")

    def umbrella(s, p, color):
        top = Vector((p.x + .06, p.y + .05, s.H * 1.30))
        limb(p - Vector((0, 0, .10)), top, .006, .006, mat("#222228", .3, metal=.8), s.root)
        n = 32
        rs = [(top.x, top.y, top.z + .03 - .30 * t * t, .02 + .56 * t, .02 + .56 * t) for t in (0, .25, .5, .75, 1)]
        o = loft("umb", rs, mat(color, .5), s.root, n, False, 0)
        for i, v in enumerate(o.data.vertices):
            r, a = divmod(i, n)
            v.co.z -= .035 * (r / 4) * abs(math.cos(a * math.pi * 8 / n))
        o.modifiers.new("t", "SOLIDIFY").thickness = .004

    def make_head(s, c, face):
        r, H = s.hr, s.H
        e = bpy.data.objects.new("head", None)
        bpy.context.scene.collection.objects.link(e)
        e.parent = s.root; e.location = (0, -.006, s.z(.862) + r * 1.02)
        n, v, f = 32, [], []
        for j in range(17):                                                                 # 頭：下巴收尖、臉頰圓
            a = math.pi * j / 16
            zz, rr = math.cos(a), math.sin(a)
            if zz < 0:
                rr *= 1 - .34 * (-zz) ** 1.5
            for i in range(n):
                b = 2 * math.pi * i / n
                y = math.sin(b) * rr
                v.append((math.cos(b) * rr * r * .93, (y * (.93 if y < 0 else 1.02) - .10 * max(0, -zz) * rr) * r, zz * r * (1.0 if zz > 0 else 1.13)))
        f = [(j * n + i, (j + 1) * n + i, (j + 1) * n + (i + 1) % n, j * n + (i + 1) % n) for j in range(16) for i in range(n)]
        mesh("skull", v, f, s.skin, True, e, 1)

        def on(x, z, lift=.0):
            """臉表面上的點（x、z 以頭半徑為單位）"""
            zz = z / (1.0 if z > 0 else 1.13)
            rr = math.sqrt(max(0, 1 - zz * zz)) * (1 - .34 * (-zz) ** 1.5 if zz < 0 else 1)
            k = max(-1, min(1, x / max(.01, rr * .93)))
            return Vector((x * r, -(math.sqrt(1 - k * k) * rr * .93 + .10 * max(0, -zz) * rr) * r - lift * r, z * r))

        def patch(cx, cz, w, h, m, lift, shape=None, nn=24):
            """貼著臉的薄片：眼白、瞳孔、眉毛、嘴"""
            v = [on(cx, cz, lift)]
            pts = shape or [(math.cos(2 * math.pi * i / nn), math.sin(2 * math.pi * i / nn)) for i in range(nn)]
            for q in (.5, 1):
                v += [on(cx + w * x * q, cz + h * z * q, lift) for x, z in pts]
            k = len(pts)
            f = [(0, 1 + (i + 1) % k, 1 + i) for i in range(k)] + [(1 + i, 1 + (i + 1) % k, 1 + k + (i + 1) % k, 1 + k + i) for i in range(k)]
            return mesh("patch", v, f, m, True, e)
        op, brow, mw, smile, mo = FACE.get(face, FACE["neutral"])
        hollow = face in ("creepy", "empty", "blank", "cold")
        dark, white, iris = mat("#1a1018", .5), mat("#ffffff", .25, .12), mat(s.d.get("eyes", "#553344"), .12, .5 if hollow else .25)
        ew, eh = .185, (.235 if s.d.get("body", "f") == "f" or s.kid else .175) * max(.06, op)
        for q in (-1, 1):
            x, z = .40 * q, -.13
            if op > .2:
                patch(x, z, ew, eh, white, .012)
                iw = .125 * (.8 if op > 1.1 else 1)
                patch(x * .985, z - .005, iw, min(eh * .92, iw * 1.42), iris, .020)
                patch(x * .985, z - .005, iw * (.42 if not hollow else .30), min(eh * .6, iw * .70), dark, .026)
                if not hollow:
                    patch(x * .985 - .045, z + .075 * op, .040, .050, mat("#ffffff", .1, 2.5), .032)
                    patch(x * .985 + .04, z - .09 * op, .022, .026, mat("#ffffff", .1, 1.5), .032)
            arc = lambda t, up, th: [(t0, up(t0)) for t0 in t] + [(t0, up(t0) - th(t0)) for t0 in reversed(t)]
            T = [i / 8 - 1 for i in range(17)]
            patch(x, z, ew * 1.12, eh, dark, .030, arc(T, lambda a: math.sqrt(max(0, 1 - (a * .93) ** 2)) * 1.05 + (.10 if a * q > .6 else 0), lambda a: .20 + .14 * max(0, a * q)))
            patch(x, .30 + .02 * op, .20, .035, mat(s.d.get("hair", "#222222"), .8), .016, arc(T, lambda a: 1 - a * a + (-brow * a * q) * 5, lambda a: .9))
            if face in ("smile", "shy", "creepy", "sing", "scared", "cry", "sad"):
                patch(x * 1.28, -.40, .12, .045, mat("#f08a8a", .9, .05), .006)
            if face in ("cry",):
                patch(x * .95, -.50, .028, .20, mat("#cfe8ff", .05, .6), .022)
        T = [i / 8 - 1 for i in range(17)]
        zc = -.66
        cur = lambda a: (a * a - .45) * smile * 1.6
        if mo > .05:
            patch(0, zc, mw * 1.5, .085 * mo, mat("#5a1420", .5), .016); patch(0, zc - .03, mw * .9, .035 * mo, mat("#e07078", .5), .022)
        else:
            patch(0, zc, mw * 2.1, .035, mat("#7a2a30", .6), .014, [(a, cur(a) + .22) for a in T] + [(a, cur(a) - .22) for a in reversed(T)])
        patch(0, -.36, .022, .016, mat("#e0a898", .7), .035)
        if s.d.get("mole"):
            patch(.52, -.40, .018, .020, dark, .012)
        if s.d.get("glasses"):
            for q in (-1, 1):
                p = on(.40 * q, -.13, .13)
                bpy.ops.mesh.primitive_torus_add(major_radius=r * .27, minor_radius=r * .030, major_segments=40, minor_segments=8, rotation=(math.pi / 2, 0, q * .22))
                o = bpy.context.object; o.parent = e; o.location = p; o.data.materials.append(mat("#1c1c22", .3, metal=.6))
            limb(on(-.13, -.10, .19), on(.13, -.10, .19), r * .016, r * .016, mat("#1c1c22", .3, metal=.6), e)
        for q in (-1, 1):
            ball((q * r * .90, .01, -r * .16), r * .17, s.skin, e, (.45, .8, 1.15), 14)
        s.hair(c, e, on)
        return e

    def hair(s, c, e, on):
        r, m = s.hr, mat(s.d.get("hair", "#1d1626"), .34)
        long = s.d.get("hairstyle", "short") == "long"
        L = (.40 + .62 * c.get("hair_len", 1.0)) * (s.H / 1.62) if long else r * 1.15
        N, K = 120, 22
        v = []
        rnd = random.Random(7)
        jag = [rnd.random() for _ in range(N // 4 + 1)]
        for i in range(N):
            a = 2 * math.pi * i / N
            deg = abs(math.degrees(math.atan2(math.sin(a + math.pi / 2), math.cos(a + math.pi / 2))))   # 0 = 臉的正前方
            u = (i % 4) / 4
            tip = 1 - abs(u - .5) * 2                                                       # 每一束的尖端
            if deg < 46:
                end = -r * (.02 if long else .10) + r * (.10 * jag[i // 4] - .10 * tip if not long else -.04 * tip)
            elif deg < 72 and long:
                end = -r * 1.35 - r * .12 * tip
            else:
                end = -L - (r * .35 * tip if long else r * .30 * tip * jag[i // 4])
                if not long and deg < 80:
                    end = -r * (.55 + .2 * tip)
            for k in range(K + 1):
                t = k / K
                ph = min(1, t * 2.2) * math.pi / 2                                          # 前半段沿著頭頂的弧，後半段往下垂
                rad = r * 1.10 * math.sin(ph) if t < .4545 else r * 1.10
                z = r * 1.12 * math.cos(ph) if t < .4545 else 0
                if t >= .4545:
                    q = (t - .4545) / .5455
                    z = end * q if end < 0 else end * q
                    fall = -z / max(.01, L)
                    rad *= 1 + (.10 * math.sin(min(1, fall * 1.6) * math.pi) + (.18 * fall if long and deg > 72 else 0)) - (.30 * max(0, fall - .1) if not long else 0)
                    if deg < 46:
                        rad *= 1.0 - .03 * q
                ridge = 1 + .022 * math.cos(u * 2 * math.pi) * min(1, t * 2.5)              # 一束一束的起伏
                y = math.sin(a) * rad * ridge
                v.append((math.cos(a) * rad * ridge * .97, y * (1.0 if y < 0 else .92) + .006 + (.02 * t if y > 0 else 0), z))
        f = [(i * (K + 1) + k, i * (K + 1) + k + 1, ((i + 1) % N) * (K + 1) + k + 1, ((i + 1) % N) * (K + 1) + k) for i in range(N) for k in range(K)]
        o = mesh("hair", v, f, m, True, e)
        q = o.modifiers.new("t", "SOLIDIFY"); q.thickness = r * .05; q.offset = -1
        o.shape_key_add(name="Basis")                                                       # 飄髮：兩個方向的彎曲，之後每格調整
        for nm, dx, dy in (("sx", 1, 0), ("sy", 0, 1)):
            sk = o.shape_key_add(name=nm)
            for i, p in enumerate(sk.data):
                w = max(0, -p.co.z - r * .3) ** 1.35 * (1 + .35 * math.sin(i // (K + 1) * .35))
                p.co.x += dx * w * .55; p.co.y += dy * w * .55
            s.sway.append(sk); sk.slider_min = -2; sk.slider_max = 2
        if s.d.get("ribbon"):
            rm = mat(s.d["ribbon"], .5)
            p = Vector((r * .80, r * .10, r * .78))
            for q in (-1, 1):
                d1 = Vector((.35 * q, -.1, .30)) if q > 0 else Vector((-.42, -.1, .16))
                mesh("bow", [p, p + d1 * r * 1.2 + Vector((0, 0, r * .28)), p + d1 * r * 1.35 + Vector((0, -.012, 0)), p + d1 * r * 1.1 - Vector((0, 0, r * .28)), p + d1 * r * .6 + Vector((0, -.022, 0))], [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)], rm, False, e).modifiers.new("t", "SOLIDIFY").thickness = .005
                mesh("tail", [p, p + Vector((q * .02, -.01, -r * .75)), p + Vector((q * .05, -.01, -r * .70))], [(0, 1, 2)], rm, False, e).modifiers.new("t", "SOLIDIFY").thickness = .004
            ball(p, r * .10, rm, e, n=12)
        if s.d.get("hat"):
            hm = mat(s.d["hat"], .9)
            v, n = [], 32
            loft("hat", [(0, .01, r * .22, r * 1.17, r * 1.17), (0, .01, r * .48, r * 1.19, r * 1.19), (0, .01, r * .95, r * 1.0, r * 1.0), (0, .01, r * 1.28, r * .55, r * .55), (0, .01, r * 1.36, r * .08, r * .08)], hm, e)

    def tick(s, t, wind=1.0, seed=0):
        if s.sway:
            s.sway[0].value = wind * (.32 * math.sin(t * 1.7 + seed) + .14 * math.sin(t * 3.1 + seed * 2))
            s.sway[1].value = wind * (.12 + .16 * math.sin(t * 1.3 + 1 + seed))
        s.head.rotation_euler = (math.radians(1.5 * math.sin(t * .9 + seed)), math.radians(s.tilt + 2 * math.sin(t * .7 + seed)), 0)
        s.root.scale = (1, 1, 1 + .003 * math.sin(t * 1.9))
    tilt = 0


# ---------- 場景 ----------
SETS = {}


def stage(f):
    SETS[f.__name__] = f
    return f


def room(w, d, h, wall, floor, back=True):
    wm, fm = mat(wall, .9), mat(floor, .45)
    box(0, d / 2 - 1.5, -.05, w, d + 2, .05, fm)
    if back:
        box(0, d - 1.0, 0, w, .1, h, wm)
    return wm, fm


@stage
def classroom(o):
    room(9, 6, 3.2, "#b9a58c", "#7a5232", False)
    wm, fr, desk, leg = mat("#c9b69c", .9), mat("#5a3c26", .6), mat("#b9824e", .4), mat("#555a60", .4, metal=.5)
    y = 4.2
    box(0, y, 0, 9, .12, .95, wm); box(0, y, 2.55, 9, .12, .7, wm)
    for i in range(6):
        box(-4.5 + i * 1.8, y, .9, .10, .14, 1.7, fr)
    box(0, y, .93, 9, .22, .05, fr)
    box(0, 9, -1, 30, .1, 9, mat("#ff9a52", 1, 1.6))                                        # 窗外的夕陽天空
    ball((2.2, 8.6, 1.9), .55, mat("#fff0b8", 1, 14))
    for i in range(5):
        for j in range(2):
            x, yy = -3.2 + i * 1.6, 1.0 + j * 1.5
            box(x, yy, .68, .72, .48, .035, desk, bevel=.008); box(x, yy + .02, .54, .66, .42, .02, desk)
            for a in (-1, 1):
                for b in (-1, 1):
                    box(x + a * .31, yy + b * .19, 0, .025, .025, .68, leg)
            box(x, yy + .62, .40, .40, .38, .03, desk); box(x, yy + .80, .55, .40, .025, .24, desk)
            for a in (-1, 1):
                box(x + a * .17, yy + .62, 0, .022, .34, .40, leg)
    lamp("SUN", (3, 9, 4), 5, "#ffb060", look=(-1.5, 0, .3)); lamp("AREA", (-2, -3, 3), 90, "#7a86c8", 3, (0, 1, 1))
    return dict(world=("#5a4a68", .5))


@stage
def corridor(o):
    red = o.get("horror")
    fm, wm = mat("#4a1016" if red else "#8a6a48", .16), mat("#5a1a22" if red else "#c8b8a0", .85)
    box(0, 8, -.05, 3, 24, .05, fm); box(-1.5, 8, 0, .1, 24, 2.9, wm); box(1.5, 8, 0, .1, 24, 2.9, wm); box(0, 8, 2.9, 3, 24, .05, wm); box(0, 19.5, 0, 3, .1, 2.9, wm)
    for i in range(9):
        y = -1 + i * 2.2
        box(-1.44, y, .9, .03, 1.5, 1.4, mat("#ff2a30" if red else "#ffc070", 1, 2.2)); box(-1.42, y, .9, .05, .05, 1.4, mat("#2a1a18"))
        box(1.44, y, 0, .03, .9, 2.1, mat("#2a0a10" if red else "#7a5232", .6)); box(0, y, 2.86, .9, .18, .03, mat("#ff6a60" if red else "#fff0d8", 1, 2 if red else 1.2))
    lamp("AREA", (0, -2.5, 2.4), 25, "#ff5050" if red else "#ffd8a8", 1.5, (0, 3, 1))
    return dict(world=("#200408" if red else "#6a5a58", .3))


@stage
def road(o):
    box(0, 12, -.05, 5, 40, .05, mat("#4a4450", .8)); box(-5, 12, -.05, 5, 40, .10, mat("#6a5a50", .9)); box(5, 12, -.05, 5, 40, .10, mat("#6a5a50", .9))
    r = random.Random(4)
    for q in (-1, 1):
        for i in range(8):
            h, w = 3 + r.random() * 2.5, 2.6 + r.random()
            y = 1 + i * 4.2
            box(q * 5.4, y, 0, w, 3.6, h, mat(r.choice(["#7a4a3a", "#8a6a5a", "#5a4a58", "#94705a"]), .9)); mesh("roof", [(q * 5.4 - w * .6, y - 2, h), (q * 5.4 + w * .6, y - 2, h), (q * 5.4 + w * .6, y + 2, h), (q * 5.4 - w * .6, y + 2, h), (q * 5.4, y - 2, h + 1), (q * 5.4, y + 2, h + 1)], [(0, 1, 4), (1, 2, 5, 4), (2, 3, 5), (3, 0, 4, 5)], mat("#3a2a34", .8), False)
            box(q * (5.4 - w / 2 - .01), y, h * .5, .03, .8, .7, mat("#ffd890", 1, 2 if r.random() > .5 else .1))
        for i in range(5):
            limb((q * 2.9, 2 + i * 6, 0), (q * 2.9, 2 + i * 6, 5.2), .07, .05, mat("#2a2a30", .8)); box(q * 2.9, 2 + i * 6, 4.7, 1.0, .06, .06, mat("#2a2a30", .8))
    for x in (-3.3, -2.5, 2.5, 3.3):
        for i in range(4):
            a, b = Vector((x, 2 + i * 6, 4.75)), Vector((x, 8 + i * 6, 4.75))
            limb(a, (a + b) / 2 - Vector((0, 0, .3)), .008, .008, mat("#15151a")); limb((a + b) / 2 - Vector((0, 0, .3)), b, .008, .008, mat("#15151a"))
    ball((0, 60, 5), 5, mat("#ffe8a0", 1, 9)); box(0, 75, -8, 200, .1, 60, mat("#ff7a3a", 1, 1.3))
    lamp("SUN", (0, 30, 7), 4.5, "#ff9a50", look=(0, 0, 0)); lamp("AREA", (-1, -4, 3), 160, "#8a7ad0", 3, (0, 0, 1))
    return dict(world=("#c86a5a", .5))


@stage
def city(o):
    box(0, 12, -.05, 14, 40, .05, mat("#0a0c14", .06))                                      # 濕的路面會反射霓虹
    r = random.Random(9)
    for q in (-1, 1):
        for i in range(8):
            h, y = 6 + r.random() * 7, 1 + i * 3.4
            box(q * 5.2, y, 0, 3, 3.2, h, mat("#141a2c", .7))
            for k in range(int(h)):
                if r.random() > .4:
                    box(q * 3.68, y + r.uniform(-1, 1), .8 + k, .03, .5, .6, mat(r.choice(["#ffd890", "#8ab8ff"]), 1, 1.5))
            box(q * 3.4, y + .8, 1.8 + r.random() * 1.6, .10, .45, 1.5, mat(r.choice(["#ff2a6a", "#28d8ff", "#ff5a2a", "#b04aff", "#38ff9a"]), 1, 7))
    if o.get("umbrella"):
        f = Figure.__new__(Figure); f.H = .2; f.root = None
        f.umbrella(Vector((.5, .4, .18)), o["umbrella"] if isinstance(o["umbrella"], str) else "#d3142c")
    lamp("AREA", (-3, -2, 3), 130, "#ff4a8a", 1.5, (0, 0, 1)); lamp("AREA", (3, -1, 3), 130, "#3ab0ff", 1.5, (0, 0, 1)); lamp("AREA", (0, 4, 4), 160, "#8aa0ff", 2, (0, 0, 1.4))
    return dict(world=("#101a3a", .5))


def bed(x, y, m="#e8e4ea", w=1.5):
    wd = mat("#4a2e22", .5)
    box(x, y, .30, w, 2.0, .06, wd); box(x, y, .36, w * .97, 1.95, .20, mat(m, .9), bevel=.05); box(x, y + .98, 0, w, .06, 1.0, wd)
    for a in (-1, 1):
        box(x + a * w * .28, y + .72, .56, .55, .36, .12, mat("#ffffff", .95), bevel=.05)
        for b in (-1, 1):
            box(x + a * (w / 2 - .05), y + b * .93, 0, .08, .08, .32, wd)
    box(x, y - .25, .50, w * 1.02, 1.35, .09, mat("#8a1a2c", .9), bevel=.03)


@stage
def bedroom(o):
    room(6, 4, 2.8, "#3a3448", "#3a2820")
    bed(o.get("bed_x", 1.0), 1.7)
    box(-.35, 2.5, 0, .45, .4, .5, mat("#4a2e22", .5))
    on = o.get("lamp", 1)
    limb((-.35, 2.5, .5), (-.35, 2.5, .72), .02, .02, mat("#c8a060", .3, metal=.7)); loft("shade", [(-.35, 2.5, .70, .15, .15), (-.35, 2.5, .92, .10, .10)], mat("#ffe0a8", .9, 5 if on else 0), None, 24, False, 0)
    r = random.Random(3)
    for i in range(int(o.get("photos", 0))):
        x, z = -2.6 + r.random() * 5, 1.2 + r.random() * 1.3
        box(x, 2.94, z, .17, .012, .21, mat("#f4f0ea", .8), rot=0); box(x, 2.93, z + .05, .14, .012, .14, mat(r.choice(["#6a7a9a", "#8a6a5a", "#4a5a4a"]), .8)); ball((x, 2.922, z + .115), .028, mat("#5a3a2a"), None, (1, .2, 1.1), 10)
    box(-2.1, 2.93, 1.0, 1.1, .05, 1.2, mat("#7a9ae0", 1, 1.0))
    if on:
        lamp("POINT", (-.35, 2.2, 1.0), 55, "#ffb468", .12)
    lamp("AREA", (-2.4, 1.0, 2.4), 45, "#6a86ff", 1.2, (0, 0, .8)); lamp("AREA", (1.5, -3, 2), 22, "#9a80c0", 2, (0, 0, 1))
    return dict(world=("#161a34", .45))


@stage
def underbed(o):
    box(0, 1, -.05, 6, 6, .05, mat("#4a3020", .35)); box(0, 1.2, .34, 3, 2.4, .3, mat("#2a1a18", .9)); box(0, 2.6, 0, 6, .1, 2, mat("#1a1622", .9))
    box(0, .02, .22, 3, .02, .14, mat("#8a1a2c", .9))
    gm = mat("#1c1c22", .25, metal=.7)
    for q in (-1, 1):
        bpy.ops.mesh.primitive_torus_add(major_radius=.032, minor_radius=.0042, location=(q * .038, .35, .034), rotation=(math.pi / 2 - .25, 0, q * .1)); bpy.context.object.data.materials.append(gm)
    limb((-.008, .345, .04), (.008, .345, .04), .002, .002, gm); limb((-.07, .35, .036), (-.075, .48, .004), .002, .002, gm); limb((.07, .35, .036), (.075, .48, .004), .002, .002, gm)
    ball((.20, .30, .018), .018, mat("#d3203a", .12))
    for q in (-1, 1):
        mesh("wrap", [(.20 + q * .016, .30, .018), (.20 + q * .042, .29, .034), (.20 + q * .042, .31, .004)], [(0, 1, 2)], mat("#ff5a70", .3), False)
    lamp("AREA", (-.7, -.5, .28), 16, "#a8c0ff", .5, (.1, .35, 0)); lamp("SPOT", (.7, -.6, .30), 40, "#ffb070", .05, (.1, .35, .02))
    return dict(world=("#080a14", .3), cam=dict(target=(.05, .35, .05), dist=.75, height=.16))


@stage
def door(o):
    wm, dm = mat("#5a564e", .9), mat("#4a3428", .5)
    box(0, 2, -.05, 6, 8, .05, mat("#3a3634", .4)); box(-1.95, 1.0, 0, 3, .12, 2.8, wm); box(1.95, 1.0, 0, 3, .12, 2.8, wm); box(0, 1.0, 2.1, .95, .12, .7, wm)
    box(0, 5, 0, 5, .1, 2.8, mat("#e8c890", .9))
    h = bpy.data.objects.new("hinge", None); bpy.context.scene.collection.objects.link(h); h.location = (-.45, 1.0, 0)
    box(.45, 0, 0, .9, .05, 2.08, dm, h); ball((.82, -.05, 1.0), .03, mat("#c8a860", .2, metal=.9), h, n=14)
    lamp("AREA", (.3, 3.6, 2.3), 170, "#ffc070", 1.0, (0, 0, .8)); lamp("AREA", (-2, -3, 2.4), 20, "#6a80c0", 2, (0, 1, 1))
    a, b = two(o.get("open"), 1)

    def tick(p):
        h.rotation_euler = (0, 0, math.radians(95 * (a + (b - a) * ease(o.get("ease", "smooth"), p))))
    return dict(world=("#14182a", .4), tick=tick)


@stage
def windows(o):
    box(0, 6, 0, 9, 1, 14, mat("#1a2032", .85)); box(0, 0, -.05, 30, 14, .05, mat("#0a0c14", .08))
    W = []
    r = random.Random(5)
    for i in range(6):
        for j in range(8):
            x, z = -3.6 + i * 1.44, 1.0 + j * 1.55
            box(x, 5.47, z - .05, 1.0, .06, 1.1, mat("#2a3044", .7))
            m = bpy.data.materials.new("w"); m.use_nodes = True
            n = next(q for q in m.node_tree.nodes if q.type == "BSDF_PRINCIPLED"); n.inputs["Base Color"].default_value = rgb("#ffc870", .3); n.inputs["Emission Color"].default_value = rgb("#ffc870")
            box(x, 5.42, z, .86, .06, .95, m); W.append((r.random() if (i, j) != (3, 4) else .97, n))
    lamp("AREA", (-3, -4, 6), 260, "#6a90ff", 3, (0, 4, 4)); lamp("AREA", (2, -2, 3), 40, "#ff6a90", 1.5, (0, 0, 1.4))
    a, b = two(o.get("off"), 0)

    def tick(p):
        k = a + (b - a) * p
        for q, n in W:
            n.inputs["Emission Strength"].default_value = 3 if q > k else .02
    return dict(world=("#0c1430", .5), tick=tick)


@stage
def drawer(o):
    wd = mat("#a8703c", .5)
    box(0, .3, 0, .9, .7, .02, wd)
    for a in (-1, 1):
        box(a * .45, .3, 0, .02, .7, .16, wd)
    box(0, -.05, 0, .92, .02, .18, wd); box(0, .65, 0, .92, .02, .16, wd); box(0, .8, .2, 1.4, .8, .04, mat("#8a5a30", .5))
    a, b = two(o.get("n"), 16)
    r = random.Random(2); C = []
    for i in range(int(b)):
        e = bpy.data.objects.new("c", None); bpy.context.scene.collection.objects.link(e)
        ball((0, 0, 0), .035, mat("#d3203a", .12), e, n=20)
        for q in (-1, 1):
            mesh("w", [(q * .03, 0, 0), (q * .075, -.02, .02), (q * .075, .02, -.02)], [(0, 1, 2)], mat("#ff6a7c", .3), False, e)
        e.rotation_euler = (r.random(), r.random(), r.random() * 6); C.append((e, -.36 + r.random() * .72, .03 + r.random() * .5, .05 + .05 * (i // 10)))
    lamp("AREA", (.9, -.6, 1.2), 22, "#ffb060", .5, (0, .3, 0)); lamp("AREA", (-1, .5, 1.2), 5, "#90a0ff", 1, (0, .3, 0))

    def tick(p):
        k = a + (b - a) * p
        for i, (e, x, y, z) in enumerate(C):
            q = min(1, max(0, (k - i) * 1.5)) if i >= a else 1
            e.location = (x, y, z + (1 - q) ** 2 * .8 if q > 0 else 5)
    return dict(world=("#4a3040", .4), tick=tick, cam=dict(target=(0, .28, .04), dist=1.15, height=.85))


@stage
def musicbox(o):
    wd, gd = mat("#5a2418", .3), mat("#d8a850", .2, metal=1)
    box(0, 0, -.05, 6, 6, .05, mat("#2a1a20", .4)); box(0, 0, 0, .5, .4, .16, wd, bevel=.015); box(0, 0, .155, .46, .36, .012, mat("#8a1a2c", .9)); box(0, .22, .17, .5, .03, .36, wd)
    e = bpy.data.objects.new("turn", None); bpy.context.scene.collection.objects.link(e); e.location = (0, 0, .175)
    loft("plate", [(0, 0, 0, .15, .15), (0, 0, .012, .15, .15)], gd, e, 40, sub=0)
    for i in range(24):
        a = i * math.pi / 12
        ball((.142 * math.cos(a), .142 * math.sin(a), .014), .006, gd, e, n=8)
    lamp("SPOT", (.6, -1.2, 1.3), 30, "#ffd090", .1, (0, 0, .2)); lamp("AREA", (-1, .6, .8), 5, "#6a80ff", .6, (0, 0, .2))
    sp = o.get("spin", 1)

    def tick(p, t=0):
        e.rotation_euler = (0, 0, t * .9 * (sp if not o.get("stop") else max(0, 1 - p * 1.4)))
    return dict(world=("#180c14", .4), tick=tick, dolls=e, cam=dict(target=(0, 0, .25), dist=1.05, height=.40))


@stage
def void(o):
    c = {"red": ("#8a0f22", "#ff5060"), "white": ("#f0eef4", "#ffffff"), "black": ("#08080c", "#8a90b0"), "blue": ("#101c4a", "#7a90ff")}[o.get("color", "black")]
    n, v = 40, []
    for y, z in ((-6, 0), (3, 0), (4.4, .3), (5.4, 1.2), (6, 3), (6, 9)):
        v += [(-14 + 28 * i / n, y, z) for i in range(n + 1)]
    mesh("cyc", v, [(k * (n + 1) + i, k * (n + 1) + i + 1, (k + 1) * (n + 1) + i + 1, (k + 1) * (n + 1) + i) for k in range(5) for i in range(n)], mat(c[0], .25 if o.get("color") != "white" else .8), True)
    lamp("AREA", (-2.2, -2.5, 3), 150, "#fff0f0", 1.2, (0, 0, 1.1)); lamp("AREA", (2.2, 2.6, 2.6), 260, c[1], 1.0, (0, 0, 1.2)); lamp("AREA", (-2.4, 2.6, 2.2), 160, c[1], 1.0, (0, 0, 1.2))
    return dict(world=(c[0], .6))


@stage
def black(o):
    lamp("AREA", (2, 2, 2.6), 120, "#d0304a", 1, (0, 0, 1.2)); lamp("AREA", (-2.4, -2, 2.5), 30, "#a0b0ff", 1, (0, 0, 1.2))
    return dict(world=("#040408", .3))


# ---------- 拍攝 ----------
def gpu():
    """有顯示卡就用；回傳 (引擎, 裝置)"""
    try:
        pr = bpy.context.preferences.addons["cycles"].preferences
        for k in ("OPTIX", "CUDA", "HIP", "METAL", "ONEAPI"):
            try:
                pr.compute_device_type = k
            except TypeError:
                continue
            pr.get_devices()
            d = [x for x in pr.devices if x.type == k]
            if d:
                for x in pr.devices:
                    x.use = x.type == k
                return k
    except Exception:
        pass
    return None


def setup(size, fps, samples):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _M.clear()
    sc = bpy.context.scene
    try:
        import addon_utils
        addon_utils.enable("cycles")
    except Exception:
        pass
    sc.render.engine = "CYCLES"
    g = gpu()
    sc.cycles.device = "GPU" if g else "CPU"
    sc.cycles.samples = samples or (64 if g else 20)
    sc.cycles.use_denoising = True
    sc.cycles.max_bounces = 5; sc.cycles.diffuse_bounces = 2; sc.cycles.glossy_bounces = 3
    sc.cycles.caustics_reflective = sc.cycles.caustics_refractive = False
    sc.render.use_persistent_data = True
    sc.render.resolution_x, sc.render.resolution_y, sc.render.fps = *size, fps
    sc.render.image_settings.file_format = "PNG"
    sc.view_settings.view_transform = "AgX" if "AgX" in [i.identifier for i in sc.view_settings.bl_rna.properties["view_transform"].enum_items] or True else "Standard"
    try:
        sc.view_settings.look = "AgX - Medium High Contrast"
    except TypeError:
        pass
    return sc, g


def shoot(b, sh, out, a):
    sc, g = setup(a.size, a.fps, a.samples)
    dur = sh["t1"] - sh["t0"]
    o3 = {**sh.get("opt", {}), **sh.get("opt3d", {})}
    info = SETS.get(sh.get("scene3d", sh["scene"]), void)(o3)
    w = bpy.data.worlds.new("w"); sc.world = w; w.use_nodes = True
    bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs[0].default_value, bg.inputs[1].default_value = rgb(info["world"][0]), info["world"][1]
    acts = []
    for i, q in enumerate(sh.get("actors", [])):
        d = b["cast"][q["who"]]
        h = two(q.get("h"), 560 if q.get("age") == "child" else 800)
        f = Figure(d, q.get("age", "adult"), two(q.get("pose"), "stand")[1], two(q.get("face"), "neutral")[1])
        f.tilt = 9 if two(q.get("face"), "")[1] in ("creepy", "empty") else 0
        std = 560 if q.get("age") == "child" else 800
        if info.get("dolls"):                                                                # 音樂盒上的小人偶
            f.root.parent = info["dolls"]; an = q.get("orbit", [0, 0, 0, i * math.pi])[3]
            f.root.location = (.085 * math.cos(an), .085 * math.sin(an), .012); f.root.rotation_euler = (0, 0, an + math.pi); f.scale3 = .085
        else:
            f.scale3 = 1
        acts.append((f, q, h, std, i))
    cam = bpy.data.cameras.new("c"); co = bpy.data.objects.new("c", cam); sc.collection.objects.link(co); sc.camera = co
    cam.lens, cam.sensor_width = 40, 36
    tan = 36 * a.size[1] / a.size[0] / 2 / cam.lens
    C = sh.get("cam") or [{}]
    C = C if isinstance(C, list) else [C]
    c3 = sh.get("cam3d", {})
    yaw = two(c3.get("yaw"), None) if c3.get("yaw") is not None else ((-9, 7) if int("0" + "".join(filter(str.isdigit, sh["id"]))) % 2 else (8, -8))
    pit = two(c3.get("pitch"), 3)
    key = lamp("AREA", (0, 0, 0), 1, sh.get("key", "#fff2ea"), .8); kp = sh.get("key_power", 1.0) * (.35 if info.get("cam") else 1)
    cam.dof.use_dof = bool(acts) and not info.get("cam")
    cam.dof.aperture_fstop = c3.get("fstop", 2.8)

    def pose(p, t):
        for f, q, h, std, i in acts:
            if info.get("dolls"):
                f.root.scale = (f.scale3,) * 3; continue
            mv = q.get("move_at", [0, 1]); k = ease(q.get("move_ease", "linear"), (p - mv[0]) / max(1e-3, mv[1] - mv[0]))
            L = lambda v, d: two(v, d)[0] + (two(v, d)[1] - two(v, d)[0]) * k
            hh = L(q.get("h"), std)
            away = 0 if q.get("y3d") is not None else max(-1.5, min(6, (std / max(80, hh) - 1) * 3.2))   # 分鏡裡畫得小，就是站得遠
            f.root.location = ((L(q.get("x"), 960) - 960) / PX * (1 + away / 4.5), q.get("y3d", away + i * .35 * (1 if q.get("layer") != "behind" else 3)), .0)
            turn = L(q.get("turn"), 0) + (0 if q.get("view") != "back" else 0)
            f.root.rotation_euler = (0, 0, (math.pi if q.get("view") == "back" else 0) + turn * .9)
            f.tick(t, sh.get("wind", 1), i)
            if q.get("walk"):
                f.root.location.z = abs(math.sin(t * q["walk"] * math.pi * 2)) * .025
        if info.get("tick"):
            try:
                info["tick"](p, t)
            except TypeError:
                info["tick"](p)
        k = ease(sh.get("ease", "smooth"), p)
        R = []
        for c in (C[0], C[-1]):
            z = max(.5, c.get("zoom", 1))
            tx, tz = (c.get("x", 960) - 960) / PX, 1.0 + (540 - c.get("y", 540)) / PX
            ty = 0
            if c.get("on"):
                f = next(x[0] for x in acts if x[1]["who"] == c["on"])
                bpy.context.view_layer.update()
                hd = f.head.matrix_world.translation
                tx, ty, tz = hd.x - c.get("dx", 0) / PX, hd.y, hd.z - (.10 + c.get("dy", 0) / PX) / z ** .5
            R.append((tx, ty, tz, 1080 / PX / z / 2 / tan, c.get("rot", 0)))
        tx, ty, tz, dist, rot = (x + (y - x) * k for x, y in zip(*R))
        if info.get("cam"):
            m = info["cam"]; z = two([c.get("zoom", 1) for c in C]); zz = (z[0] + (z[1] - z[0]) * k)
            tx, ty, tz = m["target"]; dist = m["dist"] / max(.8, min(1.6, zz)); el = math.atan2(m["height"], m["dist"])
        else:
            el = math.radians(pit[0] + (pit[1] - pit[0]) * k)
        ya = math.radians(yaw[0] + (yaw[1] - yaw[0]) * k)
        s = sh.get("shake", .35) * .012 * dist
        P = Vector((tx + math.sin(ya) * dist * math.cos(el) + s * math.sin(t * 1.3), ty - math.cos(ya) * dist * math.cos(el), max(.06, tz + dist * math.sin(el) + s * math.sin(t * 1.7 + 1))))
        T = Vector((tx, ty, tz))
        co.matrix_world = Matrix.Translation(P) @ (T - P).to_track_quat("-Z", "Y").to_matrix().to_4x4() @ Matrix.Rotation(math.radians(rot), 4, "Z")
        kd = min(dist, 2.4)                                                                # 主角的臉永遠有一盞柔光，才不會黑掉
        kpos = T + (P - T).normalized() * kd + Vector((-.55 * kd, 0, .45 * kd)); key.matrix_world = Matrix.Translation(kpos) @ (T - kpos).to_track_quat("-Z", "Y").to_matrix().to_4x4()
        key.data.energy = 26 * kd * kd * kp; key.data.size = .5 * kd
        cam.dof.focus_distance = max(.2, (T - P).length)
        cam.clip_start = .02
    if a.still:
        d = out / "stills3d"; d.mkdir(exist_ok=True)
        pose(a.at, a.at * dur); sc.render.filepath = str(d / f"{sh['id']}.png"); bpy.ops.render.render(write_still=True)
        return d / f"{sh['id']}.png"
    import shutil, tempfile
    from common import ffmpeg
    d = out / "clips"; d.mkdir(exist_ok=True)
    tmp = Path(tempfile.mkdtemp())
    n = max(2, round(dur * a.fps))
    for i in range(n):
        pose(i / (n - 1), i / a.fps); sc.render.filepath = str(tmp / f"{i:05d}.png"); bpy.ops.render.render(write_still=True)
    part = d / f"{sh['id']}.part.mp4"
    subprocess.run([ffmpeg(), "-y", "-v", "error", "-framerate", str(a.fps), "-i", str(tmp / "%05d.png"), "-c:v", "libx264", "-crf", "14", "-pix_fmt", "yuv420p", str(part)], check=True)
    os.replace(part, d / f"{sh['id']}.mp4"); shutil.rmtree(tmp)
    return d / f"{sh['id']}.mp4"


def timing(b, d):
    """和 mv.py 一樣的時間寫法：秒數，或 L3-0.5 綁歌詞"""
    ly = b.get("lyrics") or []
    if isinstance(ly, str):
        ly = json.loads((d / ly).read_text("utf-8"))

    def when(v):
        if isinstance(v, (int, float)):
            return float(v)
        if str(v).startswith("B"):
            import beats
            return beats.when(v, beats.read(b, d))
        s = v[1:]; k = next((i for i, c in enumerate(s) if c in "+-"), len(s))
        return next(l["start"] for l in ly if l["n"] == int(s[:k])) + float(s[k:] or 0)
    S = b["shots"]
    for s in S:
        s["t0"] = when(s["start"])
    for s, n in zip(S, S[1:] + [None]):
        s["t1"] = n["t0"] if n else b["duration"]
    return b


def main():
    from common import utf8
    utf8()
    av = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("file"); p.add_argument("--shots"); p.add_argument("--still", action="store_true"); p.add_argument("--at", type=float, default=.6); p.add_argument("--fps", type=int, default=24)
    p.add_argument("--size", default="1920x1080"); p.add_argument("--samples", type=int, default=0); p.add_argument("--redo", action="store_true")
    a = p.parse_args(av)
    a.size = tuple(int(x) for x in a.size.split("x"))
    f = Path(a.file).resolve()
    b = timing(json.loads(f.read_text("utf-8")), f.parent)
    only = a.shots.split(",") if a.shots else None
    for s in b["shots"]:
        if only and s["id"] not in only or s["scene"] == "phone":                            # 手機聊天畫面本來就是平面的，交給 mv.py 畫
            continue
        if not a.still and not a.redo and (f.parent / "clips" / f"{s['id']}.mp4").exists():
            continue
        print("鏡頭", s["id"], shoot(b, s, f.parent, a), flush=True)


if __name__ == "__main__":
    main()
