"""film3d.py 的合成：場景底片（光線追蹤）＋重投影運鏡＋動畫上色的演員＋倒影、影子、景深、雨、光暈。"""
import ctypes, math, os, shutil, subprocess, tempfile, time
from pathlib import Path
import numpy as np
import cv2
from common import MusicError, ffmpeg

HERE = Path(__file__).resolve().parent
F = lambda a: a.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
I = lambda a: a.ctypes.data_as(ctypes.POINTER(ctypes.c_int))


class Mat(ctypes.Structure):
    _fields_ = [("px", ctypes.POINTER(ctypes.c_uint8)), ("w", ctypes.c_int), ("h", ctypes.c_int), ("f", ctypes.c_float * 3), ("mode", ctypes.c_int), ("type", ctypes.c_int), ("cut", ctypes.c_float), ("ink", ctypes.c_int)]


class Cam(ctypes.Structure):
    _fields_ = [("pos", ctypes.c_float * 3), ("R", ctypes.c_float * 9), ("f", ctypes.c_float), ("cx", ctypes.c_float), ("cy", ctypes.c_float), ("W", ctypes.c_int), ("H", ctypes.c_int)]


class Lit(ctypes.Structure):
    _fields_ = [(k, ctypes.c_float * 3) for k in ("key", "back", "fill", "seat", "eye", "ck", "cb", "cf", "cs", "ce", "amb", "gnd", "head")] + [("sbias", ctypes.c_float), ("expo", ctypes.c_float)]


def lib():
    so = Path(tempfile.gettempdir()) / f"toon_{int((HERE / 'toon.c').stat().st_mtime)}{'.dll' if os.name == 'nt' else '.so'}"
    if not so.exists():
        cc = next((c for c in ("gcc", "clang", "cc") if shutil.which(c)), None)
        if not cc:
            raise MusicError("需要 C 編譯器（gcc 或 clang）才能用混合畫法；有顯示卡的電腦可以改用 film3d.py shoot。")
        t = so.with_suffix(f".{os.getpid()}"); r = subprocess.run([cc, "-O3", "-march=native", "-ffast-math", "-fopenmp", "-shared", "-fPIC", str(HERE / "toon.c"), "-o", str(t), "-lm"], capture_output=True, text=True)
        if r.returncode:
            raise MusicError("動畫上色器編譯失敗：" + r.stderr[-300:])
        os.replace(t, so)
    return ctypes.CDLL(str(so))


def kind(nm, mode):
    """材質名字 → (上色方式, 要不要描邊)"""
    t = 5 if "Highlight" in nm else 4 if "EyeIris" in nm or "EyeWhite" in nm or "Eyel" in nm or "Brow" in nm else 2 if "Face_" in nm or "Mouth" in nm else 3 if "HAIR" in nm else 1 if "SKIN" in nm else 6 if "METAL" in nm else 7 if "GLASS" in nm else 0
    return t, int(mode != 2 and t in (0, 1, 2, 3) and "Mouth" not in nm)


def cam_of(co, W, H, k=1):
    m = np.array(co.matrix_world, np.float64); R = m[:3, :3] / np.linalg.norm(m[:3, :3], axis=0)
    c = Cam(); c.pos[:] = m[:3, 3]; c.R[:] = [*R[:, 0], *R[:, 1], *(-R[:, 2])]
    c.f = co.data.lens / 36 * W * k; c.cx, c.cy, c.W, c.H = W * k / 2, H * k / 2, W * k, H * k
    return c


# ---------- 底片 ----------
def times(s):
    return s.get("plates") or ([0.0, 1.0] if len(s["cam"]) > 1 or s.get("lights") else [0.5])


def plates(sc, d, T, pose, a):
    import bpy, OpenEXR
    o = d / "plates"; o.mkdir(exist_ok=True)
    vl = sc.view_layers[0]; vl.use_pass_z = True; vl.pass_alpha_threshold = .5
    sc.camera.data.dof.use_dof = False
    full = sc.render.resolution_x, sc.render.resolution_y
    for s in T:
        near = all("orbit" in c and c["orbit"][2] <= 2.1 and c.get("lens", 35) >= 45 and c.get("fstop", 2.8) <= 3 for c in s["cam"])   # 臉部特寫：背景會糊掉，用小張的就夠
        sc.render.resolution_x, sc.render.resolution_y = (int(x * .56) // 2 * 2 for x in full) if near else full
        for i, p in enumerate(times(s)):
            f = o / f"{s['id']}_{i}"
            if Path(f"{f}.npy").exists() and not a.redo:
                continue
            t0 = time.time(); pose(s, p, p * (s["t1"] - s["t0"])); sc.camera.data.dof.use_dof = False
            im = sc.render.image_settings; tmp = str(o / f"_{os.getpid()}.exr")
            try:
                im.media_type = "MULTI_LAYER_IMAGE"
            except Exception:
                pass
            im.file_format = "OPEN_EXR_MULTILAYER"; im.color_depth = "32"; sc.render.filepath = tmp
            bpy.ops.render.render(write_still=True)
            z = next(v.pixels for q in OpenEXR.File(tmp, separate_channels=True).parts for k, v in q.channels.items() if k.lower().endswith(("depth.z", "depth.v")))
            try:
                im.media_type = "IMAGE"
            except Exception:
                pass
            im.file_format = "PNG"; im.color_depth = "8"; im.color_mode = "RGB"
            bpy.data.images["Render Result"].save_render(f"{f}.png", scene=sc)
            np.save(f"{f}.npy", np.minimum(np.asarray(z, np.float32).reshape(sc.render.resolution_y, -1), 6e4).astype(np.float16)); os.remove(tmp)
            print(f"底片 {s['id']} {i + 1}/{len(times(s))}，{time.time() - t0:.0f} 秒", flush=True)


# ---------- 演員 ----------
class Paint:
    """從 Blender 拿到這一格的模型形狀，交給 C 上色"""

    def __init__(s, act):
        import bpy
        s.act, s.L, s.keep = act, lib(), []
        s.U, s.mt, s.idx, mats = [], [], [], []
        dg = bpy.context.evaluated_depsgraph_get()
        order = {"HairBack": 3}
        for o in act.mesh:
            me = o.data; me.calc_loop_triangles(); n = len(me.loop_triangles)
            li = np.empty(n * 3, np.int32); me.loop_triangles.foreach_get("loops", li); mi = np.empty(n, np.int32); me.loop_triangles.foreach_get("material_index", mi)
            vi = np.empty(len(me.loops), np.int32); me.loops.foreach_get("vertex_index", vi)
            uv = np.empty(len(me.loops) * 2, np.float32); me.uv_layers[0].data.foreach_get("uv", uv); uv = uv.reshape(-1, 2)
            base = len(mats); ok = np.ones(n, bool)
            for j, sl in enumerate(o.material_slots):
                m = sl.material; nm = m.name; src = next((p for p in act.meta["materials"] if nm.startswith(p["name"])), {})
                im = next((x.image for x in m.node_tree.nodes if x.type == "TEX_IMAGE"), None)
                px = np.empty(im.size[0] * im.size[1] * 4, np.float32); im.pixels.foreach_get(px); px = (px * 255 + .5).astype(np.uint8); s.keep.append(px)
                M = Mat(); M.px = px.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8)); M.w, M.h = im.size; f = src.get("pbrMetallicRoughness", {}).get("baseColorFactor", [1, 1, 1, 1]); M.f[:] = f[:3]
                M.mode = {"OPAQUE": 0, "MASK": 1, "BLEND": 2}[src.get("alphaMode", "OPAQUE")]; M.cut = src.get("alphaCutoff", .5)
                if "HairBack" in nm:
                    M.mode, M.cut = 1, .45
                M.type, M.ink = kind(nm, M.mode)
                if "EyeExtra" in nm:
                    ok &= mi != j
                mats.append(M)
            li = li.reshape(-1, 3)[ok]; s.idx.append((o, li.ravel(), vi)); s.U.append(uv[li.ravel()]); s.mt.append(mi[ok] + base)
        s.U = np.ascontiguousarray(np.concatenate(s.U), np.float32); s.mt = np.ascontiguousarray(np.concatenate(s.mt), np.int32); s.M = (Mat * len(mats))(*mats); s.nt = len(s.mt)

    def shape(s):
        import bpy
        dg = bpy.context.evaluated_depsgraph_get(); P, N = [], []
        for o, li, vi in s.idx:
            e = o.evaluated_get(dg); me = e.data; W = np.array(e.matrix_world, np.float32)
            v = np.empty(len(me.vertices) * 3, np.float32); me.vertices.foreach_get("co", v); v = v.reshape(-1, 3) @ W[:3, :3].T + W[:3, 3]
            n = np.empty(len(me.loops) * 3, np.float32); me.corner_normals.foreach_get("vector", n); n = n.reshape(-1, 3) @ np.linalg.inv(W[:3, :3])
            n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-9
            P.append(v[vi[li]]); N.append(n[li])
        s.P, s.N = np.ascontiguousarray(np.concatenate(P), np.float32), np.ascontiguousarray(np.concatenate(N), np.float32)
        s.shaded = False                                                                    # 換姿勢後，陰影要重算

    def paint(s, cam, lit, W, H, k=2, mir=0, ink=.0032):
        R, C = np.array(cam.R, np.float32).reshape(3, 3), np.array(cam.pos, np.float32)          # 只畫演員所在的範圍
        v = s.P.reshape(-1, 3)[::7] * np.float32([1, 1, -1 if mir else 1]) - C; q = v @ R.T; f = q[:, 2] > .1
        O, Z = np.zeros((H, W, 4), np.float32), np.full((H, W), 1e9, np.float32)
        if not f.any():
            return O, Z
        u, w = cam.cx + cam.f * q[f, 0] / q[f, 2], cam.cy - cam.f * q[f, 1] / q[f, 2]; pad = 14 + .05 * cam.f / q[f, 2].min()
        x0, x1, y0, y1 = (0, W, 0, H) if not f.all() else (max(0, int(u.min() - pad)), min(W, int(u.max() + pad)), max(0, int(w.min() - pad)), min(H, int(w.max() + pad)))
        if x1 - x0 < 2 or y1 - y0 < 2:
            return O, Z
        c = Cam.from_buffer_copy(cam); c.f, c.cx, c.cy, c.W, c.H = cam.f * k, (cam.cx - x0) * k, (cam.cy - y0) * k, (x1 - x0) * k, (y1 - y0) * k
        o, z = np.empty((c.H, c.W, 4), np.float32), np.empty((c.H, c.W), np.float32)
        s.L.toon(s.nt, F(s.P), F(s.N), F(s.U), I(s.mt), s.M, ctypes.byref(c), ctypes.byref(lit), ctypes.c_float(ink), mir, F(o), F(z), 0 if s.shaded else 1); s.shaded = True                                   # 倒影可能比人物先畫，誰先畫誰建陰影
        if k == 2:
            o = cv2.resize(o, (x1 - x0, y1 - y0), interpolation=cv2.INTER_AREA); z = np.minimum(np.minimum(z[::2, ::2], z[1::2, ::2]), np.minimum(z[::2, 1::2], z[1::2, 1::2]))
        O[y0:y1, x0:x1], Z[y0:y1, x0:x1] = o, z
        return O, Z

    def shadow(s, cam, l, gz, W, H):
        o = np.empty((H, W), np.float32); s.L.ground_shadow(s.nt, F(s.P), I(s.mt), s.M, F(np.array(l, np.float32)), ctypes.byref(cam), ctypes.c_float(gz), F(o)); return o


def light_of(S, now, s, cam):
    import street3d
    L = Lit(); hd = now["hd"]; L.head[:] = [hd.x, hd.y, hd.z + .02]; L.sbias, L.expo = .028, 1
    C = dict(key=("#ffd6ae", .74), back=("#a9cdf2", .80), fill=("#ffb4cc", .20), seat=("#fff0d0", .10))
    for n, f, c in (("key", "key", "ck"), ("back", "back", "cb"), ("fill", "fill", "cf"), ("seat", "seat", "cs")):
        l = S["lamps"][n]["light"]; p = l.location; getattr(L, f)[:] = list(p)
        look = (hd - p); fall = min(1.25, (3.4 / max(.8, look.length)) ** 1.5); ax = l.matrix_world.to_3x3() @ hd.__class__((0, 0, -1)); an = math.degrees(math.acos(max(-1, min(1, ax.normalized().dot(look.normalized())))))
        cone = 1 if n in ("fill",) else max(.0, min(1, (34 - an) / 12))
        k = now["lights"][n] * C[n][1] * fall * cone; col = street3d.rgb(C[n][0]); getattr(L, c)[:] = [x * k for x in col[:3]]
    if s.get("local"):                                                                      # 離開片場時，旁邊的光源（販賣機、路燈）
        q = s["local"]; L.key[:] = q["pos"]; c = street3d.rgb(q["color"]); L.ck[:] = [x * q.get("k", 1) for x in c[:3]]
    y = now["sky"]; n = now["neon"]
    mix = lambda a, b: [p + (q - p) * y for p, q in zip(a, b)]
    L.amb[:] = mix([.125 + .02 * n, .115, .215 + .02 * n], [.92, .80, .90]); L.gnd[:] = mix([.10 + .05 * n, .070, .10 + .02 * n], [.52, .44, .48])
    e = [cam.pos[i] for i in range(3)]; L.eye[:] = [e[0], e[1], e[2] + .3]; k = s.get("eye", 1.0) * .13; L.ce[:] = [k, k * .95, k * .9]
    return L


def disc(r):
    n = int(math.ceil(r)) * 2 + 1; y, x = np.mgrid[:n, :n] - n // 2; k = np.clip(r + .5 - np.sqrt(x * x + y * y), 0, 1).astype(np.float32); return k / k.sum()


def defocus(im, z, fd, coef):
    """景深：coef = 對焦無窮遠時的模糊半徑（像素）。前景的模糊會溢出邊緣，亮點散成圓形光斑。"""
    H, W = z.shape; zz = np.clip(z, .05, 5000)
    c = coef * np.abs(zz - fd) / zz; near = zz < fd * .97
    if c.max() < .8:
        return im
    hq = cv2.resize(im, (W // 2, H // 2), interpolation=cv2.INTER_AREA); q4 = cv2.resize(hq, (W // 4, H // 4), interpolation=cv2.INTER_AREA)
    cn = np.where(near, c, 0).astype(np.float32); sm = cv2.resize(cn, (W // 4, H // 4), interpolation=cv2.INTER_AREA); r = min(9, max(1, sm.max() / 4 * .8)); g = cv2.dilate(sm, np.ones((int(r) * 2 + 1,) * 2)); g = cv2.GaussianBlur(g, (0, 0), max(1, r * .6)); c = np.maximum(np.where(near, 0, c), cv2.resize(g, (W, H)))
    c = cv2.GaussianBlur(np.minimum(c, 34).astype(np.float32), (0, 0), 1.2)
    R = [0, 1.6, 4, 9, 18, 34]; o = im.copy(); prev = im
    lv = [im]
    for x in R[1:]:
        if x > c.max() * 1.9 and len(lv) > 1:
            lv.append(lv[-1]); continue
        lv.append(cv2.filter2D(im, -1, disc(x)) if x < 2 else cv2.resize(cv2.filter2D(hq, -1, disc(x / 2)), (W, H)) if x < 10 else cv2.resize(cv2.filter2D(q4, -1, disc(x / 4)), (W, H), interpolation=cv2.INTER_CUBIC))
    for i in range(len(R) - 1):
        k = np.clip((c - R[i]) / (R[i + 1] - R[i]), 0, 1)[..., None]
        if k.max() > 0:
            o = o * (1 - k) + lv[i + 1] * k
    return o


class Rain:
    def __init__(s, seed=5):
        r = np.random.default_rng(seed); n = 1500; s.x = r.uniform(-7, 7, n); s.y = r.uniform(-10, 7, n); s.z = r.uniform(0, 7, n); s.v = r.uniform(7.5, 9.5, n); s.r = r

    def draw(s, im, z, cam, t, k):
        H, W = z.shape; R = np.array(cam.R).reshape(3, 3); C = np.array(cam.pos)
        h = (s.z - s.v * t) % 7; ov = np.zeros((H, W), np.uint8)
        def pj(x, y, zz):
            e = np.stack([x, y, zz], 1) - C; q = e @ R.T; d = np.maximum(q[:, 2], .02); return cam.cx + cam.f * q[:, 0] / d, cam.cy - cam.f * q[:, 1] / d, q[:, 2]
        ax, ay, az = pj(s.x, s.y, h); bx, by, bz = pj(s.x + .02, s.y, h + .30)
        for i in np.nonzero((az > .5) & (bz > .5) & (ax > -200) & (ax < W + 200) & (np.minimum(ay, by) < H) & (np.maximum(ay, by) > 0))[0]:
            if 0 <= int(ay[i]) < H and 0 <= int(ax[i]) < W and z[int(ay[i]), int(ax[i])] < az[i]:
                continue
            cv2.line(ov, (int(ax[i] * 8), int(ay[i] * 8)), (int(bx[i] * 8), int(by[i] * 8)), int(min(230, 40 + 260 / az[i])), 1 if az[i] > 2.2 else 2, cv2.LINE_AA, 3)
        q = np.random.default_rng(int(t * 24)); n = 260; x, y = q.uniform(-6, 6, n), q.uniform(-7, 1.4, n); px, py, pz = pj(x, y, np.zeros(n)); a = q.uniform(.02, .09, n)   # 地上的水花
        for i in np.nonzero((pz > .6) & (px > 0) & (px < W) & (py > 0) & (py < H))[0]:
            if abs(z[int(py[i]), int(px[i])] - pz[i]) < .25:
                rr = a[i] * cam.f / pz[i]; tilt = max(.12, abs(cam.pos[2]) / pz[i]); cv2.ellipse(ov, (int(px[i]), int(py[i])), (max(1, int(rr)), max(1, int(rr * tilt))), 0, 0, 360, int(150 * (1 - a[i] / .1)) + 20, 1, cv2.LINE_AA)
        lum = cv2.resize(cv2.GaussianBlur(cv2.resize(im, (W // 8, H // 8), interpolation=cv2.INTER_AREA), (0, 0), 9), (W, H))
        return im + (ov.astype(np.float32) / 255)[..., None] * (lum * 1.5 + .045) * k


def haze(im, z, sky, k=1.0):
    """遠的東西染上夜色，畫面才有空氣感"""
    c = np.float32([.200, .085, .300]) * (1 - sky) + np.float32([1.05, .72, .66]) * sky; f = (1 - np.exp(-np.maximum(z - 7, 0) / 42)) * .62 * k; f = np.where(z > 900, f * .25, f)[..., None].astype(np.float32); return im * (1 - f) + c * f


def grade(im, sky, k=1.0):
    """City Pop 色調：暗部偏藍紫、亮部偏暖粉、飽和一點、四角微暗"""
    l = (im @ np.float32([.25, .62, .13]))[..., None]; im = l + (im - l) * (1 + .20 * k); s = np.clip(1 - l * 3.2, 0, 1) * (1 - .7 * sky); h = np.clip(l * 1.6 - .35, 0, 1)
    im = im * (1 + k * (s * np.float32([.02, -.05, .22]) + h * np.float32([.05, -.01, -.02]))) + k * s * np.float32([.0035, .0012, .0105]); return np.maximum(im, 0)


def draw(sc, d, T, pose, now, act, S, co, a, b):
    P = Paint(act); L = P.L; W, H = (int(x) for x in a.size.split("x")); rain = Rain()
    L.decode.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]; L.encode.argtypes = L.decode.argtypes
    yy, xx = np.mgrid[:H, :W].astype(np.float32); vg = (1 - .20 * np.clip(((xx / W - .5) ** 2 * 1.1 + (yy / H - .5) ** 2 * 1.5) * 2 - .18, 0, 1))[..., None]
    for s in T:
        dur = s["t1"] - s["t0"]; N = max(2, round(dur * a.fps)); out = d / "clips" / f"{s['id']}.mp4"; t0 = time.time()
        if out.exists() and not a.redo and not a.still:
            continue
        tp = times(s); pl = []
        for i, p in enumerate(tp):
            f = d / "plates" / f"{s['id']}_{i}"; im = cv2.imread(f"{f}.png")
            if im is None:
                raise MusicError(f"鏡頭 {s['id']} 還沒有底片，先跑 film3d.py plates。")
            im = np.ascontiguousarray(im[:, :, ::-1]); h, w = im.shape[:2]; c = np.empty((h, w, 3), np.float32); L.decode(c.size, im.ctypes.data, c.ctypes.data)
            z = np.load(f"{f}.npy").astype(np.float32); z[~np.isfinite(z)] = 5000
            pose(s, p, p * dur); pl.append((c, np.ascontiguousarray(z), cam_of(co, w, h)))
        X, Zb, tm = [np.empty((H, W, 3), np.float32) for _ in range(3)], [np.empty((H, W), np.float32) for _ in range(3)], np.empty((H, W, 2), np.float32)
        (d / "clips").mkdir(exist_ok=True); part = out.with_suffix(".part.mp4"); ff = None
        ks = [min(N - 1, int(a.at * (N - 1)))] if a.still else range(N)
        for k in ks:
            p = k / (N - 1); pose(s, p, k / a.fps); cam = cam_of(co, W, H)
            j = max(0, min(len(tp) - 2, next((q for q in range(len(tp) - 1) if p <= tp[q + 1]), len(tp) - 2))) if len(tp) > 1 else 0
            use = [j, j + 1] if len(tp) > 1 else [0]; w = min(1, max(0, (p - tp[j]) / (tp[j + 1] - tp[j]))) if len(tp) > 1 else 0
            for q, u in enumerate(use):
                c, z, cm = pl[u]; L.warp(F(c), F(z), ctypes.byref(cm), ctypes.byref(cam), F(X[q]), F(Zb[q]), F(tm))
            if len(use) > 1:
                L.blend2(W * H, F(X[0]), F(Zb[0]), F(X[1]), F(Zb[1]), ctypes.c_float(w), F(X[2]), F(Zb[2])); im, z = X[2].copy(), Zb[2].copy()
            else:
                im, z = X[0].copy(), Zb[0].copy()
            hole = z > 1e8
            if hole.any():                                                                  # 兩張底片都沒拍到的縫，用旁邊較遠的顏色補
                m = (~hole).astype(np.float32); f1 = im * m[..., None]
                for r in (3, 9, 27, 81):
                    g, gm = cv2.blur(f1, (r * 2 + 1,) * 2), cv2.blur(m, (r * 2 + 1,) * 2); fill = hole & (gm > .02); im[fill] = (g[fill] / gm[fill][:, None]); m = np.where(fill, 1, m).astype(np.float32); hole = hole & ~fill; f1 = im * m[..., None]
                    if not hole.any():
                        break
                z[z > 1e8] = 60
            im = haze(im, z, now["sky"], b.get("haze", 1.0)).astype(np.float32)
            if not now["hide"]:
                P.shape(); li = light_of(S, now, s, cam); gz = s.get("ground_z", 0.0)
                R = np.array(cam.R).reshape(3, 3); wz = cam.pos[2] + z * (R[2, 2] + (xx + .5 - cam.cx) / cam.f * R[0, 2] - (yy + .5 - cam.cy) / cam.f * R[1, 2]); gr = np.clip(1 - np.abs(wz - gz) / .035, 0, 1) * (z < 60)
                sh = 0
                for n, dk in (("key", .60), ("back", .42)):
                    v = now["lights"][n]
                    if v > .02 and not s.get("local"):
                        q = P.shadow(cam, list(S["lamps"][n]["light"].location), gz, W, H); sh = sh + cv2.GaussianBlur(q, (0, 0), 2.2) * dk * v
                if not np.isscalar(sh):
                    im *= (1 - np.clip(sh, 0, .8) * gr)[..., None]
                hp = act.bone("leftFoot").translation, act.bone("rightFoot").translation     # 腳下的接觸陰影
                for q in hp:
                    e = np.array([q.x, q.y, gz]) - np.array(cam.pos[:]); qz = e @ R[2]
                    if qz > .2:
                        u, v = cam.cx + cam.f * (e @ R[0]) / qz, cam.cy - cam.f * (e @ R[1]) / qz; r = .13 * cam.f / qz; im *= (1 - .55 * np.exp(-(((xx - u) / r) ** 2 + ((yy - v) / (r * max(.18, abs(cam.pos[2]) / qz))) ** 2)) * gr)[..., None]
                if gz < .05 and cam.pos[2] > .05:
                    mi, _ = P.paint(cam, li, W, H, 1, 1); mi = cv2.GaussianBlur(mi, (0, 0), sigmaX=1.6, sigmaY=5.0)   # 濕地上的倒影
                    wet = .30 + .28 * (.5 + .5 * np.sin(xx * .004 + 1) * np.cos(yy * .011)); k2 = (mi[..., 3] * gr * wet)[..., None]; im = im * (1 - k2 * .75) + mi[..., :3] * (gr * wet)[..., None]
            coef = now["lens"] ** 2 / (now["fstop"] * max(.05, now["fd"] * 1000 - now["lens"])) / 36 * W / 2 * s.get("dof", 1.15)
            im = defocus(im, z, now["fd"], coef)
            if not now["hide"]:
                o, za = P.paint(cam, li, W, H, 2)
                al = o[..., 3] * np.clip((z * 1.004 + .03 - za) / .03, 0, 1); al[o[..., 3] <= 0] = 0
                hz = (now["hd"] - co.matrix_world.translation).length; ca = coef * abs(hz - now["fd"]) / hz
                rgb = o[..., :3] * (al / np.maximum(o[..., 3], 1e-4))[..., None]
                if ca > 1:
                    kd = disc(min(26, ca)); rgb = cv2.filter2D(rgb, -1, kd); al = cv2.filter2D(al, -1, kd)
                wrap = cv2.resize(cv2.GaussianBlur(cv2.resize(im, (W // 4, H // 4), interpolation=cv2.INTER_AREA), (0, 0), 5), (W, H)); ed = cv2.GaussianBlur(al, (0, 0), 5)
                rgb = rgb + wrap * (al * np.clip(1 - ed, 0, 1) * .7)[..., None]                # 背景的光包住輪廓，人才會真的在場景裡
                im = im * (1 - al)[..., None] + rgb; z = np.where(al > .5, np.minimum(z, hz), z)
            if s.get("rain"):
                im = rain.draw(im, z, cam, now["T"], s["rain"])
            sm = cv2.resize(im, (W // 4, H // 4), interpolation=cv2.INTER_AREA); lu = sm @ np.float32([.3, .55, .15]); br = np.minimum(sm, 3) * (np.maximum(lu - .60, 0) / np.maximum(lu, 1e-3))[..., None]; gl = (cv2.GaussianBlur(br, (0, 0), 6) * .40 + cv2.GaussianBlur(br, (0, 0), 28) * .40) * (1 + now.get("glow", 0) + 1.5 * max(0, now.get("pulse", 0)))
            if now.get("pulse"):                                                            # 跟著鼓點微微變亮
                im = im * np.float32(1 + .35 * now["pulse"])
            im = im + cv2.resize(gl, (W, H), interpolation=cv2.INTER_CUBIC)
            im = (grade(im, now["sky"], b.get("grade", 1.0)) * vg).astype(np.float32)
            m = np.maximum(np.maximum(im[..., 0], im[..., 1]), im[..., 2])[..., None]; im = im * np.where(m > .62, (.62 + .38 * (1 - np.exp(-(m - .62) / .38))) / np.maximum(m, 1e-4), 1); im = im + np.clip(m - 1, 0, 3) * .10   # 亮部柔和收斂，不會死白
            im = np.ascontiguousarray(im, np.float32); u8 = np.empty((H, W, 3), np.uint8); L.encode(u8.size, im.ctypes.data, u8.ctypes.data)
            if a.still:
                (d / "stills").mkdir(exist_ok=True); cv2.imwrite(str(d / "stills" / f"{s['id']}.jpg"), u8[:, :, ::-1], [1, 93]); print(f"鏡頭 {s['id']} 試拍，{time.time() - t0:.1f} 秒", flush=True); break
            if ff is None:
                ff = subprocess.Popen([ffmpeg(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(a.fps), "-i", "-", "-c:v", "libx264", "-crf", "13", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(part)], stdin=subprocess.PIPE)
            ff.stdin.write(u8.tobytes())
        if ff:
            ff.stdin.close()
            if ff.wait():
                raise MusicError(f"鏡頭 {s['id']} 編碼失敗")
            os.replace(part, out); print(f"鏡頭 {s['id']} 完成，{N} 格，每格 {(time.time() - t0) / N:.2f} 秒", flush=True)
