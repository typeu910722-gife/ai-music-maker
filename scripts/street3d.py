"""高畫質 3D 場景：深夜街角的露天片場。由 film3d.py 呼叫。
原點是演員的站位；攝影機在 -Y 那側；身後 +Y 是轉角的店面。"""
import math, os, random, tempfile
import bpy
import paint2d
from mathutils import Matrix, Vector
from PIL import Image, ImageDraw, ImageFont, ImageFilter

_M = {}
FONT = {}


CJK = [("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 3), ("C:/Windows/Fonts/msjhbd.ttc", 0), ("C:/Windows/Fonts/msjh.ttc", 0), ("/System/Library/Fonts/PingFang.ttc", 0), ("/System/Library/Fonts/STHeiti Medium.ttc", 0), ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", 0)]


def find_font():
    """分鏡沒指定字型時，找這台電腦上有的中文字型"""
    f = next(((p, i) for p, i in CJK if os.path.exists(p)), None)
    if not f:
        raise SystemExit("找不到中文字型。請安裝 Noto Sans CJK，或在分鏡的 fonts 填字型檔路徑。")
    return f



def font(k, size):
    f = FONT[k]
    return ImageFont.truetype(f[0], size, index=f[1]) if isinstance(f, (list, tuple)) else ImageFont.truetype(f, size)


def rgb(h, k=1.0):
    h = h.lstrip("#"); f = lambda c: c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4
    return tuple(f(int(h[i:i + 2], 16) / 255) * k for i in (0, 2, 4)) + (1.0,)


def link(o):
    bpy.context.scene.collection.objects.link(o); return o


def mat(c="#888888", rough=.6, metal=0.0, glow=0.0, coat=0.0, noise=0.0, scale=8.0):
    k = (c, rough, metal, glow, coat, noise, scale)
    if k in _M:
        return _M[k]
    m = bpy.data.materials.new("s%d" % len(_M)); m.use_nodes = True
    N, L = m.node_tree.nodes, m.node_tree.links
    b = next(n for n in N if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = rgb(c); b.inputs["Roughness"].default_value = rough; b.inputs["Metallic"].default_value = metal
    if coat:
        b.inputs["Coat Weight"].default_value = coat; b.inputs["Coat Roughness"].default_value = .08
    if glow:
        b.inputs["Emission Color"].default_value = rgb(c); b.inputs["Emission Strength"].default_value = glow
    if noise:                                                                               # 髒污、深淺不均，水泥和牆面才不會像塑膠
        co, n = N.new("ShaderNodeTexCoord"), N.new("ShaderNodeTexNoise"); n.inputs["Scale"].default_value = scale; n.inputs["Detail"].default_value = 6
        L.new(co.outputs["Object"], n.inputs["Vector"])
        r = N.new("ShaderNodeMix"); r.data_type = "RGBA"; r.inputs[6].default_value = rgb(c, 1 - noise); r.inputs[7].default_value = rgb(c, 1 + noise * .6)
        L.new(n.outputs[0], r.inputs[0]); L.new(r.outputs[2], b.inputs["Base Color"])
        bp = N.new("ShaderNodeBump"); bp.inputs["Strength"].default_value = .25; bp.inputs["Distance"].default_value = .02; L.new(n.outputs[0], bp.inputs["Height"]); L.new(bp.outputs[0], b.inputs["Normal"])
    _M[k] = m
    return m


def mesh(v, f, m, smooth=False, name="o"):
    d = bpy.data.meshes.new(name); d.from_pydata([tuple(p) for p in v], [], f); d.update(); d.materials.append(m)
    if smooth:
        d.polygons.foreach_set("use_smooth", [True] * len(d.polygons))
    return link(bpy.data.objects.new(name, d))


def box(x, y, z, w, d, h, m, rot=0, bevel=0.0, tilt=0):
    v = [(a * w / 2, b * d / 2, e * h) for e in (0, 1) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    o = mesh(v, [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)], m)
    o.location = (x, y, z); o.rotation_euler = (math.radians(tilt), 0, math.radians(rot))
    if bevel:
        q = o.modifiers.new("b", "BEVEL"); q.width = bevel; q.segments = 3; q.harden_normals = False
        o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons)); q.harden_normals = True
    return o


def tube(pts, r, m, n=10):
    c = bpy.data.curves.new("t", "CURVE"); c.dimensions = "3D"; c.bevel_depth = r; c.bevel_resolution = max(1, n // 4)
    s = c.splines.new("POLY"); s.points.add(len(pts) - 1)
    for p, q in zip(s.points, pts):
        p.co = (*q, 1)
    s.use_smooth = True
    c.materials.append(m)
    c.use_fill_caps = True
    return link(bpy.data.objects.new("t", c))


def cyl(x, y, z, r0, r1, h, m, n=24, axis=None):
    v = [(r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n), q) for q, r in ((0, r0), (h, r1)) for i in range(n)]
    f = [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)] + [tuple(range(n))[::-1], tuple(range(n, 2 * n))]
    o = mesh(v, f, m, True); o.location = (x, y, z)
    if axis:
        o.rotation_euler = Vector(axis).to_track_quat("Z", "Y").to_euler()
    q = o.modifiers.new("e", "EDGE_SPLIT"); q.split_angle = math.radians(40)
    return o


def ball(p, r, m):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=r, location=p, segments=24, ring_count=12); o = bpy.context.object; o.data.materials.append(m); bpy.ops.object.shade_smooth(); return o


def picture(im, x, y, z, w, h, rot=0, glow=0.0, tilt=0, rough=.6, alpha=False):
    """把一張圖貼在直立的板子上，面向 -Y"""
    f = os.path.join(tempfile.gettempdir(), f"pic_{len(bpy.data.images)}_{random.randrange(10 ** 9)}.png"); im.save(f)
    m = bpy.data.materials.new("p"); m.use_nodes = True
    N, L = m.node_tree.nodes, m.node_tree.links; b = next(n for n in N if n.type == "BSDF_PRINCIPLED"); t = N.new("ShaderNodeTexImage"); t.image = bpy.data.images.load(f); t.image.pack(); os.remove(f)
    L.new(t.outputs[0], b.inputs["Base Color"]); b.inputs["Roughness"].default_value = rough
    if glow:
        L.new(t.outputs[0], b.inputs["Emission Color"]); b.inputs["Emission Strength"].default_value = glow
    if alpha:
        L.new(t.outputs[1], b.inputs["Alpha"])
    o = mesh([(-w / 2, 0, 0), (w / 2, 0, 0), (w / 2, 0, h), (-w / 2, 0, h)], [(0, 1, 2, 3)], m)
    u = o.data.uv_layers.new(); [setattr(u.data[i], "uv", q) for i, q in enumerate(((0, 0), (1, 0), (1, 1), (0, 1)))]
    o.location = (x, y, z); o.rotation_euler = (math.radians(tilt), 0, math.radians(rot)); o["glow"] = glow
    return o


def text_im(lines, size, fg="#ffffff", bg=None, wh=None, vertical=False, font_="bold", pad=.3, halo=None):
    f = font(font_, size)
    L = lines.split("\n")
    if vertical:
        L = [c for c in L[0]]
    sp = int(size * 1.12)
    w = max(int(f.getlength(l)) for l in L); h = sp * len(L)
    W, H = wh or (int(w + size * pad * 2), int(h + size * pad * 2))
    im = Image.new("RGBA", (W, H), bg or (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    def put(d):
        for i, l in enumerate(L):
            d.text((W / 2, H / 2 + (i - (len(L) - 1) / 2) * sp), l, font=f, fill=fg, anchor="mm")
    if halo:
        g = Image.new("RGBA", (W, H), (0, 0, 0, 0)); put(ImageDraw.Draw(g)); im.alpha_composite(g.filter(ImageFilter.GaussianBlur(size * .12)))
    put(d)
    return im


def light(kind, p, power, color="#ffffff", size=.3, look=None, spot=45, blend=.35):
    d = bpy.data.lights.new("L", kind); d.energy = power; d.color = rgb(color)[:3]
    if kind == "AREA":
        d.size = size
    elif kind == "SUN":
        d.angle = size
    else:
        d.shadow_soft_size = size
    if kind == "SPOT":
        d.spot_size = math.radians(spot); d.spot_blend = blend
    o = link(bpy.data.objects.new("L", d)); o.location = p
    if look is not None:
        o.rotation_euler = (Vector(look) - Vector(p)).to_track_quat("-Z", "Y").to_euler()
    o["on"] = power
    return o


def beam(p, look, length, r0, r1, color, k=.5):
    """看得見的光束：一個越遠越淡的發光圓錐，比真的算霧快非常多"""
    m = bpy.data.materials.new("beam"); m.use_nodes = True
    N, L = m.node_tree.nodes, m.node_tree.links; N.clear()
    out, tr, em, ad, tc, sx, lw = (N.new("ShaderNode" + n) for n in ("OutputMaterial", "BsdfTransparent", "Emission", "AddShader", "TexCoord", "SeparateXYZ", "LayerWeight"))
    em.inputs[0].default_value = rgb(color)
    L.new(tc.outputs["Object"], sx.inputs[0])
    a = N.new("ShaderNodeMapRange"); a.inputs[1].default_value = 0; a.inputs[2].default_value = length; a.inputs[3].default_value = 1; a.inputs[4].default_value = 0; L.new(sx.outputs[2], a.inputs[0])
    p2 = N.new("ShaderNodeMath"); p2.operation = "POWER"; p2.inputs[1].default_value = 1.8; L.new(a.outputs[0], p2.inputs[0])
    lw.inputs[0].default_value = .5; iv = N.new("ShaderNodeMath"); iv.operation = "SUBTRACT"; iv.inputs[0].default_value = 1; L.new(lw.outputs["Facing"], iv.inputs[1])
    e2 = N.new("ShaderNodeMath"); e2.operation = "POWER"; e2.inputs[1].default_value = 2.2; L.new(iv.outputs[0], e2.inputs[0])
    mu = N.new("ShaderNodeMath"); mu.operation = "MULTIPLY"; L.new(p2.outputs[0], mu.inputs[0]); L.new(e2.outputs[0], mu.inputs[1])
    m2 = N.new("ShaderNodeMath"); m2.operation = "MULTIPLY"; m2.inputs[1].default_value = k; m2.name = "K"; L.new(mu.outputs[0], m2.inputs[0])
    lp = N.new("ShaderNodeLightPath"); m3 = N.new("ShaderNodeMath"); m3.operation = "MULTIPLY"; L.new(m2.outputs[0], m3.inputs[0]); L.new(lp.outputs["Is Camera Ray"], m3.inputs[1])
    L.new(m3.outputs[0], em.inputs[1]); L.new(tr.outputs[0], ad.inputs[0]); L.new(em.outputs[0], ad.inputs[1]); L.new(ad.outputs[0], out.inputs[0])
    n = 40; v = [(r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n), q) for q, r in ((0, r0), (length, r1)) for i in range(n)]
    o = mesh(v, [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)], m, True, "beam"); o.location = p
    o.rotation_euler = (Vector(look) - Vector(p)).to_track_quat("Z", "Y").to_euler(); o["beam"] = k
    o.visible_shadow = o.visible_diffuse = o.visible_glossy = False
    return o


# ---------- 片場器材 ----------
def stand(x, y, h, m, spread=.42):
    tube([(x, y, .30), (x, y, h)], .016, m); tube([(x, y, .30), (x, y, h * .55)], .022, m)
    for i in range(3):
        a = i * 2.094 + .5
        tube([(x, y, .62), (x + spread * math.cos(a), y + spread * math.sin(a), .02)], .012, m); tube([(x, y, .30), (x + spread * .5 * math.cos(a), y + spread * .5 * math.sin(a), .34)], .008, m)
    for z in (h * .55, h * .8):
        cyl(x, y, z - .02, .028, .028, .05, mat("#c82a3a", .4))


def fresnel(x, y, h, look, color, power, name, S, spot=52, k=.10):
    """片場聚光燈：燈身、鏡片、四片遮光葉、真的燈光、看得見的光束"""
    bl, si = mat("#16161a", .45, .3, noise=.2), mat("#8a8d94", .3, .9)
    stand(x, y, h, si)
    P = Vector((x, y, h + .12)); d = (Vector(look) - P).normalized(); q = d.to_track_quat("Z", "Y")
    def at(o, off):
        o.matrix_world = Matrix.Translation(P + q @ Vector(off)) @ q.to_matrix().to_4x4() @ o.matrix_world
    b = cyl(0, 0, 0, .15, .15, .30, bl); at(b, (0, 0, -.16))
    c = cyl(0, 0, 0, .10, .15, .10, bl); at(c, (0, 0, -.26))
    for i in range(5):
        r = cyl(0, 0, 0, .158, .158, .012, bl); at(r, (0, 0, -.14 + i * .045))
    ln = bpy.data.materials.new("lens"); ln.use_nodes = True; n = next(z for z in ln.node_tree.nodes if z.type == "BSDF_PRINCIPLED"); n.inputs["Base Color"].default_value = rgb(color); n.inputs["Emission Color"].default_value = rgb(color); n.inputs["Emission Strength"].default_value = 14
    l = cyl(0, 0, 0, .128, .118, .02, ln); at(l, (0, 0, .14))
    for i in range(4):
        a = i * math.pi / 2; w = .13 if i % 2 else .17
        u, v = Vector((math.cos(a), math.sin(a), 0)), Vector((-math.sin(a), math.cos(a), 0))
        pts = [u * .15 - v * w + Vector((0, 0, .15)), u * .15 + v * w + Vector((0, 0, .15)), u * .30 + v * w * 1.25 + Vector((0, 0, .34)), u * .30 - v * w * 1.25 + Vector((0, 0, .34))]
        o = mesh(pts, [(0, 1, 2, 3)], bl); o.modifiers.new("s", "SOLIDIFY").thickness = .006; at(o, (0, 0, 0))
    tube([P + q @ Vector((.18, 0, 0)), P + q @ Vector((.18, 0, 0)) * .5 + Vector((x, y, h)) * .5 + Vector((0, 0, -.02)), Vector((x, y, h))], .010, si)
    L = light("SPOT", tuple(P + d * .20), power, color, .10, look, spot, .45)
    B = beam(tuple(P + d * .16), look, 6.5, .12, 6.5 * math.tan(math.radians(spot / 2)) * .72, color, k)
    S.setdefault("lamps", {})[name] = dict(light=L, beam=B, lens=n, power=power, k=k, glow=14.0)


def softbox(x, y, h, look, color, power, name, S, size=.9):
    stand(x, y, h, mat("#8a8d94", .3, .9))
    P = Vector((x, y, h + .1)); d = (Vector(look) - P).normalized(); q = d.to_track_quat("Z", "Y"); s = size / 2
    ln = bpy.data.materials.new("soft"); ln.use_nodes = True; n = next(z for z in ln.node_tree.nodes if z.type == "BSDF_PRINCIPLED"); n.inputs["Base Color"].default_value = rgb(color); n.inputs["Emission Color"].default_value = rgb(color); n.inputs["Emission Strength"].default_value = 5
    f = mesh([P + q @ Vector(v) for v in ((-s, -s, .30), (s, -s, .30), (s, s, .30), (-s, s, .30))], [(0, 1, 2, 3)], ln)
    e = [(-s, -s, .32), (s, -s, .32), (s, s, .32), (-s, s, .32), (-.10, -.10, 0), (.10, -.10, 0), (.10, .10, 0), (-.10, .10, 0)]
    g = mesh([P + q @ Vector(v) for v in e], [(0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7), (4, 5, 6, 7)], mat("#121216", .7)); g.modifiers.new("s", "SOLIDIFY").thickness = .008
    box(*(P - d * .12), .2, .2, .2, mat("#1a1a20", .5), bevel=.02).location.z -= .1
    L = light("AREA", tuple(P + d * .36), power, color, size, look)
    S.setdefault("lamps", {})[name] = dict(light=L, beam=None, lens=n, power=power, k=0, glow=5.0)


def folding_chair(x, y, rot=0, color="#c9cdd6", S=None):
    m, f = mat(color, .35, .2), mat("#6a6e78", .3, .9)
    a = math.radians(rot); c, s = math.cos(a), math.sin(a)
    T = lambda p: (x + p[0] * c - p[1] * s, y + p[0] * s + p[1] * c, p[2])
    for q in (-1, 1):
        tube([T((q * .21, -.24, .0)), T((q * .21, .02, .44)), T((q * .21, .20, .84))], .011, f); tube([T((q * .19, .26, .0)), T((q * .19, -.18, .44))], .011, f)
    for z, d in ((0, 0),):
        o = box(0, 0, 0, .42, .40, .025, m, bevel=.01); o.location = T((0, 0, .44)); o.rotation_euler.z = a
        o = box(0, 0, 0, .42, .02, .20, m, bevel=.008, tilt=-20); o.location = T((0, .155, .66)); o.rotation_euler.z = a
    tube([T((-.21, .20, .84)), T((.21, .20, .84))], .011, f)


def director_chair(x, y, rot, label, cloth="#14141a"):
    w, c = mat("#6a4026", .45, noise=.25), mat(cloth, .9)
    a = math.radians(rot); co, s = math.cos(a), math.sin(a); T = lambda p: (x + p[0] * co - p[1] * s, y + p[0] * s + p[1] * co, p[2])
    for q in (-1, 1):
        tube([T((-q * .26, q * .16, .03)), T((q * .26, q * .16, .60))], .016, w); tube([T((q * .26, -.17, .03)), T((q * .26, .17, .03))], .018, w)
        tube([T((q * .27, -.17, .60)), T((q * .27, .17, .60))], .016, w); tube([T((q * .27, .15, .60)), T((q * .27, .20, 1.10))], .016, w); tube([T((q * .27, -.15, .60)), T((q * .27, -.15, .80))], .015, w)
        tube([T((q * .27, -.20, .81)), T((q * .27, .18, .81))], .022, w)
        tube([T((q * .26, -q * .16, .60)), T((-q * .26, -q * .16, .03))], .016, w)
    n = 10; v = []
    for i in range(n + 1):
        u = i / n; z = .60 - .05 * math.sin(math.pi * u); v += [T((-.26 + .52 * u, -.17, z)), T((-.26 + .52 * u, .17, z))]
    mesh(v, [(2 * i, 2 * i + 2, 2 * i + 3, 2 * i + 1) for i in range(n)], c, True).modifiers.new("s", "SOLIDIFY").thickness = .008
    p = picture(text_im(label, 110, "#f4f0e6", "#14141a", (760, 300)), 0, 0, 0, .52, .205, 0, 0, 0, .9); q = T((0, .21, .88)); p.location = q; p.rotation_euler.z = a + math.pi
    p2 = picture(text_im(label, 110, "#f4f0e6", "#14141a", (760, 300)), 0, 0, 0, .52, .205, 0, 0, 0, .9); p2.location = T((0, .20, .88)); p2.rotation_euler.z = a


def film_camera(x, y, look, h=1.45):
    bl, si, gl = mat("#15151a", .4, .3), mat("#7a7e86", .3, .9), mat("#101828", .05, .2, coat=1)
    for i in range(3):
        a = i * 2.094 + 1.57; tube([(x, y, h - .12), (x + .52 * math.cos(a), y + .52 * math.sin(a), .02)], .022, si)
    cyl(x, y, h - .14, .07, .09, .10, bl)
    d = (Vector(look) - Vector((x, y, h))); r = math.degrees(math.atan2(d.y, d.x)) + 90
    a = math.radians(r); T = lambda p: (x + p[0] * math.cos(a) - p[1] * math.sin(a), y + p[0] * math.sin(a) + p[1] * math.cos(a), h + p[2])
    for p, s, m in (((0, .02, 0), (.17, .40, .22), bl), ((0, .22, .02), (.14, .10, .18), mat("#26262e", .5)), ((.12, .02, .06), (.03, .16, .11), bl)):
        o = box(0, 0, 0, *s, m, bevel=.015); o.location = T(p); o.rotation_euler.z = a
    f = Vector((math.sin(a), -math.cos(a), 0))
    for dd, r0, r1, l, m in ((.18, .055, .06, .16, bl), (.34, .075, .085, .05, bl), (.375, .068, .068, .012, gl)):
        cyl(*(Vector(T((0, 0, .11))) + f * dd), r0, r1, l, m, axis=f)
    o = box(0, 0, 0, .24, .10, .15, bl, bevel=.006); o.location = T((0, -.44, .04)); o.rotation_euler.z = a
    for q in (-.16, .16):
        c = cyl(0, 0, 0, .11, .11, .05, bl); c.location = T((-.025, q * .9 + .02, .33)); c.rotation_euler = (0, math.pi / 2, a)
    ball(T((-.10, -.10, .19)), .012, mat("#ff2020", .3, glow=12))


def monitor(x, y, rot, S):
    stand(x, y, 1.02, mat("#8a8d94", .3, .9), .3); a = math.radians(rot)
    o = box(x, y, 1.02, .62, .06, .38, mat("#101014", .4), rot, .01)
    im = Image.new("RGB", (640, 384), "#0a1020"); d = ImageDraw.Draw(im); d.rectangle((30, 24, 610, 360), outline="#c8d0e0", width=2); d.line((300, 192, 340, 192), fill="#ffffff", width=2); d.line((320, 172, 320, 212), fill="#ffffff", width=2); d.ellipse((44, 36, 64, 56), fill="#ff3030"); d.text((74, 34), "拍攝中", font=font("bold", 24), fill="#ffffff"); d.text((44, 318), "00:00:00", font=font("bold", 26), fill="#ffffff")
    p = picture(im, 0, 0, 0, .56, .33, 0, 1.6); f = Vector((math.sin(a), -math.cos(a), 0)); p.location = Vector((x, y, 1.045)) + f * .034; p.rotation_euler.z = a


INFO = dict(title="今晚開拍", actor="主角", poster="今晚開拍")


def fit(s, size, width):
    """字太長就縮小，不會跑出場記板或海報"""
    f = font("bold", size); w = f.getlength(s)
    return f if w <= width else font("bold", max(12, int(size * width / w)))


def clapper(p, rot, S, flat=False):
    W, H = 900, 640; im = Image.new("RGB", (W, H), "#17171c"); d = ImageDraw.Draw(im); f = lambda s: font("bold", s)
    for i in range(10):
        d.polygon([(i * 110 - 40, 0), (i * 110 + 15, 0), (i * 110 - 40, 90), (i * 110 - 95, 90)], fill="#f2f0ea")
    for y in (220, 350, 480):
        d.line((30, y, W - 30, y), fill="#d8d4c8", width=3)
    d.text((40, 118), INFO["title"], font=fit(INFO["title"], 72, 820), fill="#f6f2e8"); d.text((40, 250), "演員", font=f(40), fill="#a8a498"); d.text((170, 238), INFO["actor"], font=fit(INFO["actor"], 66, 280), fill="#ff6f8e"); d.text((470, 250), "導演", font=f(40), fill="#a8a498"); d.text((600, 238), "——", font=f(60), fill="#f6f2e8")
    d.text((40, 380), "場景", font=f(40), fill="#a8a498"); d.text((170, 368), "街角・夜", font=f(62), fill="#f6f2e8"); d.text((40, 515), "第", font=f(48), fill="#a8a498"); d.text((130, 500), "104", font=f(78), fill="#f6f2e8"); d.text((330, 515), "次", font=f(48), fill="#a8a498"); d.text((520, 515), "觀眾", font=f(40), fill="#a8a498"); d.text((650, 500), "0", font=f(78), fill="#ff6f8e")
    o = picture(im, *p, .34, .242, rot, 0, -90 if flat else 0, .5); return o


# ---------- 街角 ----------
def ground(S):
    m = bpy.data.materials.new("asphalt"); m.use_nodes = True
    N, L = m.node_tree.nodes, m.node_tree.links; b = next(n for n in N if n.type == "BSDF_PRINCIPLED")
    co = N.new("ShaderNodeNewGeometry"); big, fine = N.new("ShaderNodeTexNoise"), N.new("ShaderNodeTexNoise")
    big.inputs["Scale"].default_value = .55; big.inputs["Detail"].default_value = 3; fine.inputs["Scale"].default_value = 60; fine.inputs["Detail"].default_value = 2
    L.new(co.outputs["Position"], big.inputs["Vector"]); L.new(co.outputs["Position"], fine.inputs["Vector"])
    r = N.new("ShaderNodeMapRange"); r.inputs[1].default_value = .46; r.inputs[2].default_value = .60; r.inputs[3].default_value = .42; r.inputs[4].default_value = .035; r.name = "WET"; L.new(big.outputs[0], r.inputs[0]); L.new(r.outputs[0], b.inputs["Roughness"])
    c = N.new("ShaderNodeMix"); c.data_type = "RGBA"; c.inputs[6].default_value = rgb("#26272e"); c.inputs[7].default_value = rgb("#3a3b44"); L.new(fine.outputs[0], c.inputs[0]); L.new(c.outputs[2], b.inputs["Base Color"])
    bs = N.new("ShaderNodeMapRange"); bs.inputs[1].default_value = .46; bs.inputs[2].default_value = .58; bs.inputs[3].default_value = .35; bs.inputs[4].default_value = .02; L.new(big.outputs[0], bs.inputs[0])
    bp = N.new("ShaderNodeBump"); bp.inputs["Distance"].default_value = .01; L.new(bs.outputs[0], bp.inputs["Strength"]); L.new(fine.outputs[0], bp.inputs["Height"]); L.new(bp.outputs[0], b.inputs["Normal"])
    mesh([(-60, -40, 0), (60, -40, 0), (60, 90, 0), (-60, 90, 0)], [(0, 1, 2, 3)], m); S["wet"] = r
    wl = mat("#d8d8d2", .5, noise=.3, scale=20)
    for i in range(9):                                                                      # 斑馬線
        box(-9.4 + i * .95, -.2 - 1.6, .001, .48, 3.4, .004, wl)
    for i in range(12):
        box(-5.9, -20 + i * 7.5 + (3 if i > 2 else 0), .001, .14, 2.6, .004, wl)
    box(6, -4.6, .001, 22, .12, .004, mat("#d8b030", .5, noise=.3)); box(6, -4.85, .001, 22, .12, .004, mat("#d8b030", .5, noise=.3))
    cu, sw = mat("#8a8a90", .7, noise=.3, scale=5), mat("#5a5a62", .55, noise=.25, scale=2.2)
    box(9.5, 13.6, 0, 26, 24, .13, sw); box(9.5, 1.55, 0, 26, .16, .15, cu); box(-3.55, 13.6, 0, .16, 24, .15, cu)
    for i in range(14):
        box(-3.0 + i * 1.7, 13.6, .1305, .012, 24, .002, mat("#33333a", .8))
    for i in range(14):
        box(9.5, 2.0 + i * 1.7, .1305, 26, .012, .002, mat("#33333a", .8))


def building(x, y, w, d, floors, wall, S, r, sign=None, lit=.35, front=True):
    m, fr = wall_mat(wall, "tile" if w < 9 else "slab"), mat("#22232a", .4, .3)
    H = floors * 3.1 + .6
    box(x, y + d / 2, .1, w, d, H, m); box(x, y + d / 2, H + .1, w + .25, d + .25, .22, mat("#3a3b44", .8))
    n = max(2, int(w / 1.75))
    for side in ((0,) if front == 1 else (0, 1)):
        nn = n if side == 0 else max(2, int(d / 2.2))
        for f in range(1, floors):
            for i in range(nn):
                on = r.random() < lit
                c = r.choice(["#ffd59a", "#ffe7c0", "#bfd8ff", "#ffc27a"]) if on else "#141a28"
                a = mat(c, .12 if not on else .5, 0, r.choice([1.2, 1.8, 2.4]) if on else 0, 0 if on else .6)
                if side == 0:
                    px = x - w / 2 + (i + .5) * w / n; box(px, y - .01, .6 + f * 3.1, 1.16, .10, 1.56, fr); panel(win_mat(r.randrange(10), on) if on else win_mat(r.randrange(2), False), px, y - .07, .66 + f * 3.1, 1.06, 1.44); box(px, y - .10, .55 + f * 3.1, 1.30, .22, .06, mat("#6a6c76", .7))
                    if r.random() < .28:
                        box(px + .2, y - .28, f * 3.1 - .02, .78, .30, .54, mat("#a8aab0", .6, noise=.15), bevel=.02); cyl(px + .1, y - .43, f * 3.1 + .25, .19, .19, .012, mat("#26262c", .6), axis=(0, -1, 0))
                else:
                    py = y + (i + .5) * d / nn; q = -1 if front == 2 else 1
                    box(x + q * (w / 2 + .01), py, .6 + f * 3.1, .10, 1.16, 1.56, fr); panel(win_mat(r.randrange(10), on) if on else win_mat(r.randrange(2), False), x + q * (w / 2 + .07), py, .66 + f * 3.1, 1.06, 1.44, 270 if q < 0 else 90)
    return H


def shutter(x, y, w, h, c="#7c828c"):
    m = mat(c, .45, .5, noise=.15); n = int(h / .085); v = []
    for i in range(n * 2 + 1):
        z = .14 + h * i / (n * 2); v += [(x - w / 2, y - (.022 if i % 2 else 0), z), (x + w / 2, y - (.022 if i % 2 else 0), z)]
    mesh(v, [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(n * 2)], m, True)


def neon(t, x, y, z, h, color, S, rot=0, vertical=False, power=6, name=None, board=True):
    im = text_im(t, 200, color, None, None, vertical, "round", .35, True); w = h * im.width / im.height
    if board:
        o = box(x, y, z, w + .10, .09, h + .10, mat("#0e0e14", .4), rot, .02)
    a = math.radians(rot); p = picture(im, x + math.sin(a) * .055, y - math.cos(a) * .055, z + .05, w, h, rot, power, 0, .4, True)
    S.setdefault("neon", {})[name or t] = (p, power)
    l = light("AREA", (x + math.sin(a) * .5, y - math.cos(a) * .5, z + h / 2), 16 * h, color, h * .7, (x + math.sin(a) * 4, y - math.cos(a) * 4, .6)); l.visible_camera = False
    S.setdefault("neon_l", []).append(l)


def vending(x, y, S):
    box(x, y + .38, .13, 1.0, .72, 1.86, mat("#e8eaf0", .3, coat=.5), bevel=.03); r = random.Random(4)
    box(x, y + .015, .92, .86, .04, .98, mat("#dff0ff", .3, 0, 2.6))
    for j in range(3):
        for i in range(8):
            cyl(x - .365 + i * .104, y - .03, .97 + j * .32, .034, .034, .17, mat(r.choice(["#e0303a", "#2a9a5a", "#f0b020", "#2a6ad8", "#f4f4f4", "#7a3a20", "#e86a9a"]), .3), 12)
        box(x, y - .02, .945 + j * .32, .86, .10, .015, mat("#c0c8d4", .4))
        box(x, y - .04, .90 + j * .32, .80, .01, .035, mat("#40c8ff", .4, 0, 3))
    box(x, y + .01, .30, .62, .06, .24, mat("#1a1a20", .5)); box(x + .30, y + .01, .62, .20, .05, .22, mat("#2a2a32", .4))
    picture(text_im("冷飲 熱飲", 90, "#ffffff", "#d8283a", (900, 150)), x, y - .012, 1.92 - .13 + .02, .86, .13, 0, 1.2)
    l = light("AREA", (x, y - .25, 1.4), 26, "#cfe8ff", .9, (x, y - 3, .4)); l.visible_camera = False; S["vend"] = l


def street_lamp(x, y, S, arm=1, power=190, real=True):
    m = mat("#33353e", .4, .6); tube([(x, y, 0), (x, y, 5.6), (x + arm * .25, y, 6.0), (x + arm * 1.3, y, 6.15)], .055, m, 12); cyl(x, y, 0, .13, .09, .5, m)
    box(x + arm * 1.45, y, 6.08, .62, .24, .10, m, bevel=.02); g = mat("#ffcf8a", .4, 0, 18); box(x + arm * 1.45, y, 6.062, .50, .18, .02, g)
    if real:
        L = light("SPOT", (x + arm * 1.45, y, 6.0), power, "#ffbe78", .12, (x + arm * 1.45, y, 0), 118, .6); S.setdefault("street", []).append(L)
        B = beam((x + arm * 1.45, y, 6.05), (x + arm * 1.45, y, 0), 6.0, .16, 2.6, "#ffbe78", .055); S.setdefault("street_b", []).append(B)


def traffic(x, y, S, arm=-1):
    m = mat("#3a3c46", .4, .6); tube([(x, y, .1), (x, y, 5.0), (x + arm * .3, y, 5.3), (x + arm * 2.9, y, 5.35)], .06, m, 12)
    bx = x + arm * 2.4; box(bx, y, 5.0, 1.16, .20, .42, mat("#1c1e24", .5), bevel=.04); S["tl"] = {}
    for i, (k, c) in enumerate((("g", "#20ffb0"), ("y", "#ffc020"), ("r", "#ff2a30"))):
        q = bpy.data.materials.new("tl"); q.use_nodes = True; n = next(z for z in q.node_tree.nodes if z.type == "BSDF_PRINCIPLED"); n.inputs["Base Color"].default_value = rgb(c, .08); n.inputs["Emission Color"].default_value = rgb(c); n.inputs["Emission Strength"].default_value = 0
        cyl(bx - .36 + i * .36, y - .10, 5.21, .135, .135, .02, q, axis=(0, -1, 0)); cyl(bx - .36 + i * .36, y - .10, 5.21, .15, .15, .10, mat("#101014", .6), axis=(0, -1, 0)).modifiers.new("w", "WIREFRAME").thickness = .001
        l = light("POINT", (bx - .36 + i * .36, y - .45, 5.15), 0, c, .1); S["tl"][k] = (n, l)
    box(x, y - .10, 2.35, .30, .16, .62, mat("#1c1e24", .5), bevel=.03)


def pole(x, y, S, h=8.2):
    c = mat("#7a7a80", .85, noise=.25); cyl(x, y, 0, .17, .12, h, c); m = mat("#3a3c44", .5, .4)
    for z in (h - .5, h - 1.2):
        box(x, y, z, 1.7, .09, .09, m)
        for q in (-.7, -.25, .25, .7):
            cyl(x + q, y, z + .09, .035, .045, .12, mat("#d8d8dc", .3))
    cyl(x + .34, y - .05, h - 2.7, .22, .22, .75, mat("#8a8c94", .5, .3)); box(x, y - .16, 1.6, .26, .02, .5, mat("#d8c040", .6))


def wire(a, b, sag=.5, r=.011):
    a, b = Vector(a), Vector(b); tube([a.lerp(b, i / 14) - Vector((0, 0, sag * math.sin(math.pi * i / 14))) for i in range(15)], r, mat("#0c0c10", .6), 4)


def awning(x, y, z, w, c1, c2):
    n = int(w / .24); v = []
    for i in range(n):
        x0 = x - w / 2 + i * w / n; x1 = x0 + w / n
        mesh([(x0, y, z), (x1, y, z), (x1, y - .85, z - .42), (x0, y - .85, z - .42), (x1, y - .85, z - .60), (x0, y - .85, z - .60)], [(0, 1, 2, 3), (3, 2, 4, 5)], mat(c1 if i % 2 else c2, .85))


# ---------- 動畫背景的材質 ----------
WIN = []                                                                                    # 天亮要關掉的窗戶燈


def art(im, key=None, glow=0.0, rough=.7, alpha=False):
    """貼圖材質；同一個 key 只做一次"""
    if key is not None and ("art", key) in _M:
        return _M[("art", key)]
    f = os.path.join(tempfile.gettempdir(), f"art_{random.randrange(10 ** 9)}.png"); im.save(f)
    m = bpy.data.materials.new("art"); m.use_nodes = True; N, L = m.node_tree.nodes, m.node_tree.links; b = next(n for n in N if n.type == "BSDF_PRINCIPLED"); t = N.new("ShaderNodeTexImage"); t.image = bpy.data.images.load(f); t.image.pack(); os.remove(f)
    L.new(t.outputs[0], b.inputs["Base Color"]); b.inputs["Roughness"].default_value = rough
    if glow:
        L.new(t.outputs[0], b.inputs["Emission Color"]); b.inputs["Emission Strength"].default_value = glow
    if alpha:
        L.new(t.outputs[1], b.inputs["Alpha"])
    if key is not None:
        _M[("art", key)] = m
    return m


def panel(m, x, y, z, w, h, face=0, cell=None):
    """直立的貼圖板。face：0 朝 -Y、90 朝 +X、180 朝 +Y、270 朝 -X"""
    a = math.radians(face); c, s = math.cos(a), math.sin(a); o = mesh([(x - w / 2 * c, y - w / 2 * s, z), (x + w / 2 * c, y + w / 2 * s, z), (x + w / 2 * c, y + w / 2 * s, z + h), (x - w / 2 * c, y - w / 2 * s, z + h)], [(0, 1, 2, 3)], m)
    u = o.data.uv_layers.new(); [setattr(u.data[i], "uv", q) for i, q in enumerate(((0, 0), (1, 0), (1, 1), (0, 1)))]
    return o


def wall_mat(c, kind="tile"):
    """有磁磚線、雨水痕跡、深淺不均的外牆"""
    k = ("wall", c, kind)
    if k in _M:
        return _M[k]
    m = bpy.data.materials.new("wall"); m.use_nodes = True; N, L = m.node_tree.nodes, m.node_tree.links; b = next(n for n in N if n.type == "BSDF_PRINCIPLED"); g = N.new("ShaderNodeNewGeometry"); sp = N.new("ShaderNodeSeparateXYZ"); L.new(g.outputs["Position"], sp.inputs[0])
    ad = N.new("ShaderNodeMath"); L.new(sp.outputs[0], ad.inputs[0]); L.new(sp.outputs[1], ad.inputs[1]); cb = N.new("ShaderNodeCombineXYZ"); L.new(ad.outputs[0], cb.inputs[0]); L.new(sp.outputs[2], cb.inputs[1])
    br = N.new("ShaderNodeTexBrick"); L.new(cb.outputs[0], br.inputs["Vector"]); br.inputs["Color1"].default_value = rgb(c, 1.12); br.inputs["Color2"].default_value = rgb(c, .82); br.inputs["Mortar"].default_value = rgb(c, .42); br.inputs["Scale"].default_value = 1
    br.inputs["Brick Width"].default_value, br.inputs["Row Height"].default_value, br.inputs["Mortar Size"].default_value = dict(tile=(.30, .15, .006), brick=(.24, .085, .008), slab=(1.2, .62, .010))[kind]; br.inputs["Mortar Smooth"].default_value = .3
    sc = N.new("ShaderNodeVectorMath"); sc.operation = "MULTIPLY"; sc.inputs[1].default_value = (1.6, 1.6, .16); L.new(g.outputs["Position"], sc.inputs[0]); n = N.new("ShaderNodeTexNoise"); n.inputs["Scale"].default_value = 1.7; n.inputs["Detail"].default_value = 5; L.new(sc.outputs[0], n.inputs["Vector"])
    r = N.new("ShaderNodeMapRange"); r.inputs[1].default_value, r.inputs[2].default_value, r.inputs[3].default_value, r.inputs[4].default_value = .30, .70, .52, 1.18; L.new(n.outputs[0], r.inputs[0]); mx = N.new("ShaderNodeMix"); mx.data_type = "RGBA"; mx.blend_type = "MULTIPLY"; mx.inputs[0].default_value = 1; L.new(br.outputs[0], mx.inputs[6]); L.new(r.outputs[0], mx.inputs[7]); L.new(mx.outputs[2], b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = .62; bp = N.new("ShaderNodeBump"); bp.inputs["Strength"].default_value = .35; bp.inputs["Distance"].default_value = .01; bp.invert = True; L.new(br.outputs[1], bp.inputs["Height"]); L.new(bp.outputs[0], b.inputs["Normal"]); _M[k] = m
    return m


def win_mat(i, lit):
    m = art(paint2d.window(i, lit), ("win", i, lit), 1.35 if lit else .10, .25)
    if lit and m not in [w for w, _ in WIN]:
        WIN.append((m, 1.35))
    return m


def leaves(x, y, z, r0, n, rnd, cols=("#2f6a46", "#3f8a52", "#23523c", "#5aa060"), up=.7, size=.10):
    """一叢葉子"""
    for k, c in enumerate(cols):
        V, F = [], []
        for i in range(n // len(cols)):
            a, e, q = rnd.uniform(0, 6.283), rnd.uniform(-.1, 1.35), r0 * rnd.uniform(.55, 1); d = Vector((math.cos(a) * math.cos(e), math.sin(a) * math.cos(e), math.sin(e) * up)); p = Vector((x, y, z)) + d * q; t = d.cross(Vector((rnd.uniform(-1, 1), rnd.uniform(-1, 1), .3))).normalized(); s = size * rnd.uniform(.7, 1.3); u = (d + Vector((0, 0, -.35))).normalized(); j = len(V)
            V += [p, p + u * s * .5 + t * s * .26, p + u * s * 1.05, p + u * s * .5 - t * s * .26]; F.append((j, j + 1, j + 2, j + 3))
        mesh(V, F, mat(c, .55), name="leaf")


def potted(x, y, h, rnd, pot="#b05a3a", kind=0):
    r = .13 + .05 * h; cyl(x, y, .13, r * .78, r, .24 + .10 * h, mat(pot, .7, noise=.2)); z = .13 + .24 + .10 * h
    if kind == 0:
        leaves(x, y, z, .16 + .20 * h, int(70 + 90 * h), rnd)
    else:                                                                                   # 高的闊葉
        for i in range(9):
            a = i * 2.4 + rnd.random(); L_ = h * rnd.uniform(.7, 1); p = [(x, y, z - .04)] + [(x + math.cos(a) * L_ * .42 * t, y + math.sin(a) * L_ * .42 * t, z + L_ * (t - .38 * t * t)) for t in (.35, .7, 1)]; tube(p, .007, mat("#3a6a3a", .6), 4); leaves(*p[-1], .10 * h + .04, 12, rnd, size=.20 * h + .05)


def bicycle(x, y, rot, c="#3aa0a8"):
    a = math.radians(rot); T = lambda u, z, v=0: (x + u * math.cos(a) - v * math.sin(a), y + u * math.sin(a) + v * math.cos(a), z + .13); f, k, s = mat(c, .35, .3, coat=.4), mat("#16161a", .6), mat("#b8bcc4", .25, .9)
    for u in (-.52, .52):
        tube([T(u + .33 * math.cos(t), .34 + .33 * math.sin(t)) for t in [i * math.pi / 16 for i in range(33)]], .017, k, 6)
        for i in range(12):
            t = i * math.pi / 6; tube([T(u, .34), T(u + .32 * math.cos(t), .34 + .32 * math.sin(t))], .0018, s, 4)
    B, H_, W, S_ = (-.08, .30), (.36, .82), (-.52, .34), (-.20, .80)
    for p, q in ((B, H_), (B, S_), (S_, H_), (W, B), (W, S_)):
        tube([T(*p), T(*q)], .015, f, 6)
    tube([T(.52, .34), T(.40, .70), T(.35, .90)], .014, f, 6); tube([T(.35, .90, -.26), T(.40, .95, -.10), T(.40, .95, .10), T(.35, .90, .26)], .011, s, 6); o = box(0, 0, 0, .24, .13, .05, k, rot, .02); o.location = T(-.22, .86); o = box(0, 0, 0, .30, .24, .22, mat("#8a6a44", .8, noise=.3), rot, .01); o.location = T(.58, .72)


def bulbs(a, b, n, sag=.55, color="#ffd08a", S=None, r=.035):
    """一串小燈泡"""
    a, b = Vector(a), Vector(b); P = [a.lerp(b, i / (n * 2)) - Vector((0, 0, sag * math.sin(math.pi * i / (n * 2)))) for i in range(n * 2 + 1)]; tube(P, .006, mat("#101014", .6), 4); g = mat(color, .3, 0, 13); k = mat("#1a1a1e", .5)
    for p in P[1::2]:
        cyl(p.x, p.y, p.z - .045, .012, .012, .045, k, 6); ball((p.x, p.y, p.z - .07), r, g)
    for i in range(3):
        q = P[int((i + .5) / 3 * len(P))]; l = light("POINT", (q.x, q.y, q.z - .25), 16, color, .5); l.visible_camera = False
        if S is not None:
            S.setdefault("street", []).append(l)


def dress(S, r):
    """把轉角佈置成有人生活的街：咖啡店、壁畫鐵門、唱片行、盆栽、腳踏車、串燈、管線"""
    F = lambda s: font("bold", s); y = 5.2; wood, dark = mat("#5a3420", .55, noise=.3, scale=5), mat("#1c1a20", .45, .3)
    # 咖啡店
    im = paint2d.interior(1500, 900, 2); m = art(im, "cafe", .95, .3); panel(m, -1.95, y - .105, .95, 1.92, 1.62); panel(art(paint2d.interior(620, 1000, 7), "cafe2", .85, .3), -.44, y - .105, .38, .62, 2.05)
    for x0, x1, z0, z1 in ((-2.98, -.90, .82, .95), (-2.98, -.90, 2.56, 2.70), (-3.02, -2.90, .13, 2.75), (-1.00, -.88, .13, 2.75), (-1.98, -1.93, .95, 2.56), (-.86, -.02, 2.42, 2.70), (-.84, -.74, .13, 2.45), (-.14, -.04, .13, 2.45), (-.80, -.08, .30, .42)):
        box((x0 + x1) / 2, y - .15, z0, x1 - x0, .10, z1 - z0, wood, bevel=.008)
    box(-1.95, y - .14, .13, 1.95, .08, .72, wood)
    for i in range(6):
        box(-2.78 + i * .33, y - .185, .20, .26, .02, .55, mat("#6e4228", .5, noise=.25), bevel=.01)
    cyl(-.16, y - .24, 1.25, .012, .012, .30, mat("#d8b060", .25, .9)); o = panel(art(text_im("營業中", 90, "#fff4dc", "#8a3a28", (340, 170)), "open", .3), -.44, y - .165, 1.62, .34, .17); box(-1.95, y - .26, 2.44, .001, .001, .001, wood)
    l = light("AREA", (-1.7, y - .55, 1.75), 62, "#ffb060", 1.8, (-1.4, y - 4, 0)); l.visible_camera = False; S.setdefault("street", []).append(l)
    for i in range(7):                                                                      # 門口小燈
        ball((-2.85 + i * .44, y - .92, 2.38), .022, mat("#ffd08a", .3, 0, 11))
    # 壁畫鐵門
    im = paint2d.mural(); m = art(im, "mural", .14, .5); n = 31; V, UV, Fc = [], [], []
    for i in range(n * 2 + 1):
        t = i / (n * 2); z = .16 + 2.62 * t; yy = y - .075 - (.020 if i % 2 else 0); V += [(.28, yy, z), (2.82, yy, z)]; UV += [(0, t), (1, t)]
    Fc = [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(n * 2)]; o = mesh(V, Fc, m, True, "mural"); u = o.data.uv_layers.new(); [setattr(u.data[k], "uv", UV[v]) for k, v in enumerate(q.vertex_index for q in o.data.loops)]
    for x in (.22, 2.88):
        box(x, y - .10, .13, .10, .10, 2.72, dark)
    box(1.55, y - .12, 2.76, 2.78, .22, .26, mat("#3a3a48", .4, .5, noise=.2), bevel=.02)
    for i in range(3):                                                                      # 門上方的小投射燈
        x = .75 + i * .8; tube([(x, y - .1, 3.10), (x, y - .42, 3.16), (x, y - .50, 3.08)], .012, dark); cyl(x, y - .50, 2.98, .06, .03, .10, dark); ball((x, y - .50, 2.985), .035, mat("#ffe0b0", .3, 0, 16)); l = light("SPOT", (x, y - .52, 2.96), 34, "#ffd2a0", .05, (x, y - .08, 1.4), 78, .7); l.visible_camera = False; S.setdefault("street", []).append(l)
    # 磚柱
    bk = wall_mat("#8a5048", "brick")
    for x, w in ((.10, .26), (3.05, .30), (6.42, .34), (-3.16, .30)):
        box(x, y - .10, .13, w, .24, 2.92, bk)
    # 唱片行：真的封面、暖光、吊掛的黑膠
    gx = 4.75; panel(art(paint2d.grad(700, 500, [(0, "#8a4a2a"), (.5, "#e8a860"), (1, "#7a3a24")]), "rec", .60, .5), gx, y - .085, .60, 2.86, 2.06)
    for q in range(3):
        z = .72 + q * .62; box(gx, y - .13, z - .035, 2.8, .10, .03, wood)
        for i in range(7):
            m = art(paint2d.album(q * 7 + i), ("album", q * 7 + i), .42, .35); panel(m, gx - 1.17 + i * .39, y - .15, z, .34, .34)
    for i, x in enumerate((-1.1, -.35, .4, 1.1)):
        z = 2.50 - .05 * (i % 2); cyl(gx + x, y - .20, z, .11, .11, .006, mat("#101014", .2, coat=.8), 32, axis=(.25 * (-1) ** i, -1, 0)); cyl(gx + x, y - .209, z, .038, .038, .006, mat(["#ff5a8a", "#ffc040", "#40c8d8", "#f4ead8"][i], .4), 20, axis=(.25 * (-1) ** i, -1, 0))
    # 海報
    for k, (a1, a2, px, dz) in enumerate((("今夜公演", INFO["poster"], .70, 0), ("尋找", "一位觀眾", 1.42, .05), ("深夜放送", "FM 104.0", 2.14, -.02))):
        panel(art(paint2d.poster(k, a1, a2, F), ("poster", k), .10, .6), px + .13, y - .115, 1.06 + dz, .62, .877)
        for q in (-1, 1):
            box(px + .13 + q * .27, y - .118, 1.06 + dz + .84, .09, .002, .035, mat("#f0e6c8", .6), rot=0, tilt=0)
    # 立牌、盆栽、腳踏車、箱子、信箱、瓦斯表
    picture(paint2d.chalk(F, ["今晚", "咖啡 80", "布丁 60", "等你 免費"]), -1.02, 3.90, .15, .56, .86, 8, .22, -9, .8); box(-1.02, 3.925, .14, .58, .02, .88, wood, 8, tilt=-9); box(-1.00, 4.20, .14, .56, .02, .88, wood, 8, tilt=10)
    for x, yy, h, pot, k in ((-2.75, 4.62, .9, "#b05a3a", 1), (-2.35, 4.72, .35, "#e8dcc8", 0), (-1.55, 4.72, .45, "#4a6a7a", 0), (.16, 4.70, .75, "#c87a4a", 1), (3.02, 4.62, .55, "#e8dcc8", 0), (3.02, 4.30, .22, "#b05a3a", 0), (6.30, 4.55, 1.0, "#3a4a58", 1), (5.95, 4.62, .35, "#c87a4a", 0)):
        potted(x, yy, h, r, pot, k)
    bicycle(4.30, 4.42, 3)
    cr = [mat(c, .55, noise=.15) for c in ("#d8483a", "#e8b030", "#3a78b8")]
    for i, (x, z, a) in enumerate(((6.02, .13, 6), (6.05, .43, -5), (5.60, .13, 14))):
        for q in range(3):
            box(x, 4.05, z + q * .095, .46, .34, .055, cr[i], a, .008)
    box(-3.34, 4.4, .13, .001, .001, .001, wood)
    # 二樓：雨遮、晒衣、冷氣管、落水管、電錶、電線
    p = mat("#8a8c94", .5, .4)
    for x in (-3.05, 7.9):
        tube([(x, y - .10, .13), (x, y - .10, 12.4)], .045, p, 8)
        for z in range(1, 12, 2):
            box(x, y - .10, z, .13, .14, .04, dark)
    for x, z in ((.9, 5.9), (4.3, 5.9), (-1.6, 9.0), (6.2, 9.0)):
        V = [(x - .75, y, z), (x + .75, y, z), (x + .75, y - .62, z - .22), (x - .75, y - .62, z - .22)]; mesh(V, [(0, 1, 2, 3)], mat(r.choice(["#3f7a6a", "#a84a3a", "#4a6aa0"]), .6, noise=.2)).modifiers.new("s", "SOLIDIFY").thickness = .02
    for x in (-1.35, 5.6):                                                                 # 陽台和衣服
        z = 3.85; box(x, y - .42, z, 1.7, .84, .08, mat("#6a6a78", .8, noise=.2)); [tube([(x - .82 + i * .137, y - .82, z + .08), (x - .82 + i * .137, y - .82, z + .92)], .009, dark, 4) for i in range(13)]; tube([(x - .85, y - .82, z + .92), (x + .85, y - .82, z + .92)], .018, dark, 6); tube([(x - .8, y - .5, z + 1.75), (x + .8, y - .5, z + 1.75)], .006, p, 4)
        for i, c in enumerate(r.sample(["#e8e4dc", "#d86a7a", "#5a8ab8", "#e8c060", "#6ab0a0"], 4)):
            w = .26 + .1 * (i % 2); box(x - .55 + i * .37, y - .5, z + 1.18 - .1 * (i % 2), w, .015, .56 + .1 * (i % 2), mat(c, .9, noise=.12), rot=r.uniform(-6, 6))
        potted_z = potted
    for i in range(5):                                                                      # 牆上的配線和電錶
        tube([(3.05 + i * .035, y - .235, 2.2), (3.05 + i * .035, y - .235, 3.0 + i * .08), (2.0 - i * .3, y - .10, 3.05 + i * .10)], .008, dark, 4)
    box(3.05, y - .27, 1.72, .22, .10, .32, mat("#a8aab2", .5, .3), bevel=.015); cyl(3.05, y - .33, 1.92, .07, .07, .02, mat("#e8f0f4", .1, coat=1), axis=(0, -1, 0))
    # 串燈：從路燈拉到屋簷
    bulbs((-3.9, 3.2, 4.4), (1.6, 5.0, 4.35), 15, .55, S=S); bulbs((1.6, 5.0, 4.35), (7.9, 3.4, 4.7), 15, .55, S=S); bulbs((-3.9, 3.2, 4.4), (3.4, 1.7, 4.9), 15, .5, S=S)
    # 人行道：導盲磚、水溝蓋、人孔蓋
    ye = mat("#d8a838", .7, noise=.2)
    for i in range(44):
        box(-3.2 + i * .30, 2.35, .131, .285, .285, .006, ye)
    for i in range(9):
        box(-2.4 + i * 1.2, 1.50, .02, .5, .22, .012, mat("#3a3c44", .45, .7))
    cyl(-1.9, -4.9, .001, .36, .36, .008, mat("#3c3e46", .4, .8), 36); cyl(3.6, .75, .001, .33, .33, .008, mat("#3c3e46", .4, .8), 36)
    # 對街和側街的店面
    N_ = ["深夜食堂", "喫茶月光", "花與書", "雜貨舖"]; fm = [art(paint2d.shopfront(i, F, N_[i]), ("shop", i), .95, .4) for i in range(4)]
    for m in fm:
        WIN.append((m, .95))
    for i in range(5):
        x = -22 + i * 11.5; panel(fm[(i + 1) % 4], x, -14.90, .12, 8.4, 3.0, 180); l = light("AREA", (x, -14.2, 1.8), 60, "#ffb070", 3.0, (x, -8, 0)); l.visible_camera = False
    for i in range(6):
        panel(fm[i % 4], -10.42, -4.7 + i * 9.2, .12, 7.4, 2.9, 90)
        if i:
            panel(fm[(i + 2) % 4], -3.34, 9.6 + i * 9.0, .14, 7.4, 2.9, 270)
    for i, c in enumerate(("#ff6a4a", "#ff6a4a", "#ff6a4a", "#ff6a4a")):                    # 對街的燈籠
        ball((-13.4 + i * 1.2, -14.6, 2.75), .19, mat(c, .5, 0, 3.2)); cyl(-13.4 + i * 1.2, -14.6, 2.92, .06, .06, .05, dark)


def corner(font_bold, font_round, detail=1, title=None, actor=None):
    """整個街角片場。片名和演員名字會寫在場記板和海報上。回傳 S，裡面有每一盞燈和招牌，之後可以逐格開關。"""
    FONT.update(bold=font_bold, round=font_round); _M.clear(); WIN.clear()
    INFO.update(title=title or "今晚開拍", actor=actor or "主角", poster=title or "今晚開拍")
    S = {}
    r = random.Random(11)
    ground(S)
    # 轉角店面（演員身後）
    building(2.4, 5.2, 11.4, 7, 4, "#8a6a7a", S, r, lit=.55, front=2)
    y = 5.2
    box(2.4, y - .06, 3.0, 11.5, .20, .50, mat("#24242e", .6)); box(2.4, y - .02, .13, 11.4, .06, .35, mat("#3a3a44", .7))
    box(-1.55, y - .03, .13, 2.9, .10, 2.7, mat("#1c1c24", .5)); awning(-1.55, y - .05, 3.02, 3.0, "#c83a5a", "#f4ead8")
    gx = 4.75                                                                               # 打烊但亮著燈的唱片行櫥窗
    box(gx, y - .03, .13, 3.1, .10, 2.75, mat("#20222c", .5))
    for q in (-1.4, 0, 1.4):
        box(gx + q, y - .16, .55, .05, .05, 2.2, mat("#101016", .4, .5))
    l = light("AREA", (gx, y - .4, 1.8), 42, "#ffc88a", 1.6, (gx, y - 4, 0)); l.visible_camera = False; S["window"] = l
    vending(3.0 - .15 + .15, y - .62, S) if False else vending(7.15, y - .80, S)
    neon("不夜街", -1.55, y - .26, 3.10, .50, "#ff5a8a", S, power=7)
    neon("轉角唱片", gx, y - .26, 3.04, .50, "#54e0ff", S, power=7)
    neon("喫茶", -3.05, y - .75, 2.6, 1.5, "#ffb648", S, rot=0, vertical=True, power=6)
    neon("待", 8.35, y - .55, 4.6, 1.1, "#b070ff", S, power=5)
    neon("晚安", 2.35, y - .20, 4.65, .7, "#7affc8", S, power=4)
    # 左邊往後延伸的街
    pal = ["#5a5c7a", "#7a5a66", "#4e6478", "#7a6a5a", "#4a5478"]
    for i in range(6):
        building(-14.2, -9 + i * 9.2, 7.5, 8.6, r.choice([4, 5, 6, 7]), pal[i % 5], S, r, lit=.34, front=3)
        if i:
            building(1.2, 5.4 + i * 9.0, 9, 8.4, r.choice([4, 5, 6]), pal[(i + 2) % 5], S, r, lit=.3, front=2)
    building(17.5, 5.2, 12, 8, 5, "#46424e", S, r, lit=.3, front=1); building(30, 5.2, 11, 8, 7, "#3c4250", S, r, lit=.3, front=1)
    for i in range(5):                                                                      # 對街，攝影機背後（反打鏡頭會看到）
        o = r.choice([4, 5, 6, 7]); x = -22 + i * 11.5; building(x, -22, 10.8, 7, o, pal[i], S, r, lit=0)
        for f in range(1, o):
            for k in range(5):
                on = r.random() < .34; panel(win_mat(r.randrange(10), True) if on else win_mat(r.randrange(2), False), x - 4.2 + k * 2.1, -14.94, .6 + f * 3.1, 1.12, 1.48, 180)
        shutter(x, -14.94, 7, 2.7, r.choice(["#5a606c", "#6c6460"])) if False else box(x, -14.95, .1, 7.6, .06, 2.7, mat(r.choice(["#4a505c", "#5c5450"]), .5, .4))
    for t, x, z, c in (("深夜食堂", -10, 3.3, "#ff7a4a"), ("營業終了", 1.5, 3.2, "#8ad0ff"), ("月", 13, 5, "#ffe08a")):
        im = text_im(t, 200, c, None, None, False, "round", .35, True); h = .9; p = picture(im, x, -14.85, z, h * im.width / im.height, h, 180, 5, 0, .4, True)
    for i, (yy, fl) in enumerate(((-14, 6), (-3, 5), (8, 8), (19, 6), (31, 9))):              # 橫向馬路的盡頭
        building(47 + (i % 2) * 2, yy, 9, 9.5, fl, pal[i % 5], S, r, lit=.36, front=2)
    for i, yy in enumerate((-16, -4)):
        building(-32, yy, 9, 10, 6 + i, pal[i], S, r, lit=.3, front=3)
    for px in (.12, 3.0):                                                                    # 牆上的小壁燈
        cyl(px, y - .16, 2.72, .05, .11, .16, mat("#2a2a30", .4, .6)); ball((px, y - .16, 2.70), .055, mat("#ffd9a0", .4, 0, 20)); L_ = light("POINT", (px, y - .34, 2.55), 38, "#ffc58a", .08); S.setdefault("street", []).append(L_)
    for i in range(10):                                                                     # 遠方天際線
        building(-46 + i * 10 + r.random() * 4, 62 + r.random() * 12, 9, 6, r.randint(9, 17), r.choice(["#2a3046", "#303650", "#262c40"]), S, r, lit=.4, front=1)
    ball((-30, 80, 46), 0.01, mat("#ffffff"))
    dress(S, random.Random(5))
    street_lamp(-3.9, 3.2, S, -1); street_lamp(-3.9, 16, S, -1, 170); street_lamp(-3.9, 30, S, -1, 150); street_lamp(-10.1, 9, S, 1, 150); street_lamp(-10.1, 23, S, 1, 150); street_lamp(12.5, 1.2, S, 1, 170)
    traffic(-3.85, 1.35, S, -1)
    pole(-3.2, 7.6, S); pole(-3.2, 24, S); pole(10.6, 1.9, S); pole(-9.8, -6.5, S)
    for q in (-.7, -.25, .25, .7):
        for z in (7.82, 7.12):
            wire((-3.2 + q, 7.6, z), (-3.2 + q, 24, z)); wire((-3.2 + q, 7.6, z), (10.6 + q, 1.9, z), .7); wire((-9.8 + q, -6.5, z), (-3.2 + q, 7.6, z), .6)
    # 片場
    fresnel(-2.7, -1.9, 2.25, (0, 0, 1.15), "#ffd2a0", 520, "key", S, 46, .045)
    fresnel(2.3, 3.0, 2.75, (0, 0, 1.25), "#7ac8ff", 620, "back", S, 48, .060)
    softbox(2.7, -1.6, 1.85, (0, 0, 1.2), "#ffb0c8", 46, "fill", S)
    fresnel(-3.0, -4.6, 2.5, (-1.15, -3.2, .5), "#fff0d0", 260, "seat", S, 26, .06)
    film_camera(1.05, -4.3, (0, 0, 1.3)); director_chair(2.35, -4.0, 25, "導演"); monitor(3.1, -3.5, 40, S)
    folding_chair(-1.15, -3.2, 180, "#f0e8dc")                                              # 留給「你」的位子，朝向舞台
    for j in range(2):
        for i in range(6):
            folding_chair(-3.4 + i * 1.15 + r.uniform(-.06, .06), -6.2 - j * 1.15 + r.uniform(-.06, .06), 180 + r.uniform(-7, 7))
    tp = mat("#ff4f7c", .6)                                                                  # 地上的站位膠帶
    box(0, .10, .002, .42, .05, .003, tp); box(0, -.10, .002, .05, .36, .003, tp)
    cs, al = mat("#1a1a20", .6), mat("#a8acb4", .35, .8)
    for x, yy, w, d, h, a in ((-3.6, -2.7, .9, .5, .5, 12), (-3.75, -3.35, .6, .45, .36, -8), (3.7, -2.4, .8, .5, .62, 20)):
        box(x, yy, .01, w, d, h, cs, a, .02)
        for q in (-1, 1):
            box(x, yy, .01 + h * (.5 + q * .47), w + .02, d + .02, .02, al, a)
    box(1.75, -2.65, .01, .50, .30, .20, mat("#a8794a", .6, noise=.2), 14); clapper((1.75, -2.80, .215), 14, S); S["clap"] = (1.75, -2.65)
    ck = mat("#0a0a0e", .5)
    for a in ([(-2.7, -1.9, .015), (-3.0, -2.4, .015), (-2.4, -3.0, .015), (-1.9, -3.9, .015), (-.6, -4.7, .015), (1.0, -4.6, .015)], [(2.3, 3.0, .015), (2.9, 2.0, .015), (2.5, .6, .015), (3.1, -.6, .015), (3.4, -2.2, .015)], [(2.7, -1.6, .015), (3.3, -1.9, .015), (3.6, -2.4, .015)]):
        o = tube(a, .012, ck); o.data.splines[0].type = "POLY"
        s = o.data; P = [p.co.copy() for p in s.splines[0].points]; s.splines.clear(); n = s.splines.new("NURBS"); n.points.add(len(P) - 1); n.order_u = 4; n.use_endpoint_u = True
        for p, q in zip(n.points, P):
            p.co = q
    for x, yy in ((-4.4, -4.6), (4.6, -3.2), (-4.6, .4), (4.6, .2)):                        # 三角錐
        cyl(x, yy, .03, .15, .025, .62, mat("#ff5a2a", .5)); cyl(x, yy, .28, .098, .072, .12, mat("#f4f4f4", .4)); box(x, yy, 0, .36, .36, .03, mat("#26262c", .7))
    im = text_im("拍攝中\n請勿喧嘩", 110, "#ffffff", "#d8283a", (700, 420)); picture(im, 4.3, -1.7, .45, .62, .37, 25, 0, -8); tube([(4.0, -1.8, 0), (4.12, -1.70, .9)], .012, al); tube([(4.55, -1.55, 0), (4.5, -1.60, .9)], .012, al)
    # 月亮與夜空的大面積柔光
    S["moon"] = light("SUN", (0, 0, 30), .42, "#8aa8ff", .25, (9, 16, 0)); S["dawn"] = light("SUN", (-22, -30, 34), 0, "#ffc79a", .05, (0, 0, 0))
    w = bpy.data.worlds.new("w"); bpy.context.scene.world = w; w.use_nodes = True
    N, L = w.node_tree.nodes, w.node_tree.links; bg = next(n for n in N if n.type == "BACKGROUND"); g, se, cr = N.new("ShaderNodeTexCoord"), N.new("ShaderNodeSeparateXYZ"), N.new("ShaderNodeValToRGB")
    L.new(g.outputs["Generated"], se.inputs[0]); L.new(se.outputs[2], cr.inputs[0]); sm = N.new("ShaderNodeVectorMath"); sm.operation = "MULTIPLY"; sm.inputs[1].default_value = (1.4, 1.4, 5.0); L.new(g.outputs["Generated"], sm.inputs[0]); cn = N.new("ShaderNodeTexNoise"); cn.inputs["Scale"].default_value = 1.5; cn.inputs["Detail"].default_value = 7; L.new(sm.outputs[0], cn.inputs["Vector"])
    cm = N.new("ShaderNodeMapRange"); cm.inputs[1].default_value, cm.inputs[2].default_value, cm.inputs[3].default_value, cm.inputs[4].default_value = .50, .68, 0, .75; L.new(cn.outputs[0], cm.inputs[0]); mx = N.new("ShaderNodeMix"); mx.data_type = "RGBA"; mx.inputs[7].default_value = rgb("#7a4a9a"); L.new(cm.outputs[0], mx.inputs[0]); L.new(cr.outputs[0], mx.inputs[6])
    st = N.new("ShaderNodeTexVoronoi"); st.inputs["Scale"].default_value = 90; L.new(g.outputs["Generated"], st.inputs["Vector"]); sr = N.new("ShaderNodeMapRange"); sr.inputs[1].default_value, sr.inputs[2].default_value, sr.inputs[3].default_value, sr.inputs[4].default_value = .035, .055, 1, 0; L.new(st.outputs["Distance"], sr.inputs[0]); ss = N.new("ShaderNodeMath"); ss.operation = "MULTIPLY"; ss.inputs[1].default_value = 1; L.new(sr.outputs[0], ss.inputs[0]); S["stars"] = ss
    ad = N.new("ShaderNodeMix"); ad.data_type = "RGBA"; ad.blend_type = "ADD"; ad.inputs[0].default_value = 1; L.new(mx.outputs[2], ad.inputs[6]); L.new(ss.outputs[0], ad.inputs[7]); L.new(ad.outputs[2], bg.inputs[0]); S["sky"] = (cr, bg); S["cloud"] = mx
    e = cr.color_ramp.elements; e[0].position, e[1].position = .0, .55; e.new(.12); S["bg"] = bg
    S["steps"] = SKY
    set_sky(S, 0)
    return S


SKY = {0: (("#a0408a", "#3a2a80", "#0c1036"), 1.15), 1: (("#ffb896", "#b8a4d0", "#5a78b4"), 4.6)}     # 0 深夜、1 清晨


def set_sky(S, k):
    a, b = SKY[0], SKY[1]; cr, bg = S["sky"]
    for e, x, y in zip(cr.color_ramp.elements, a[0], b[0]):
        e.color = [p + (q - p) * k for p, q in zip(rgb(x), rgb(y))]
    bg.inputs[1].default_value = a[1] + (b[1] - a[1]) * k
    if "dawn" in S:
        S["dawn"].data.energy = 5.0 * max(0, k - .5) / .5; S["moon"].data.energy = S["moon"]["on"] * (1 - k)
        S["stars"].inputs[1].default_value = max(0, 1 - k * 1.6); S["cloud"].inputs[7].default_value = [p + (q - p) * k for p, q in zip(rgb("#7a4a9a"), rgb("#ffd8c8"))]
        for m, e_ in WIN:
            next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Emission Strength"].default_value = e_ * max(.10, 1 - k * .9)
        for q, m in _M.items():                                                             # 天亮後，大樓的窗和路燈就關了
            if len(q) == 7 and q[3] and q[0] in ("#ffd59a", "#ffe7c0", "#bfd8ff", "#ffc27a", "#ffcf8a", "#ffd9a0"):
                next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Emission Strength"].default_value = q[3] * max(.04, 1 - k * 1.1)


def set_lights(S, lv, t=0.0, tl="r", neon_k=1.0, street=1.0):
    """lv = {key, back, fill, seat: 0~1}；tl 是紅綠燈的顏色"""
    for n, L in S["lamps"].items():
        k = lv.get(n, 1.0); L["light"].data.energy = L["power"] * k; L["lens"].inputs["Emission Strength"].default_value = L["glow"] * k
        if L["beam"]:
            L["beam"].data.materials[0].node_tree.nodes["K"].inputs[1].default_value = L["k"] * k; L["beam"].hide_render = k <= .01
    for k, (n, l) in S["tl"].items():
        n.inputs["Emission Strength"].default_value = 16 if k == tl else 0; l.data.energy = 28 if k == tl else 0
    for i, (k, (p, pw)) in enumerate(S["neon"].items()):
        f = neon_k * (1 if i != 0 or (t * 7.3) % 5.1 > .35 else .25)                         # 有一塊招牌偶爾閃
        next(n for n in p.data.materials[0].node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Emission Strength"].default_value = pw * f; S["neon_l"][i].data.energy = S["neon_l"][i]["on"] * f
    for l in S["street"]:
        l.data.energy = l["on"] * street
    for b in S["street_b"]:
        b.data.materials[0].node_tree.nodes["K"].inputs[1].default_value = b["beam"] * street
