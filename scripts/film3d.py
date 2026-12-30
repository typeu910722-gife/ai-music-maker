"""高畫質 3D MV：真的街景、真的燈光、有骨架和表情的演員。
  python film3d.py mouth 影片.json                 （一般 Python）從歌詞算出嘴型，存成 mouth.json
  python film3d.py plates 影片.json [--shots a,b]  場景用 Blender 光線追蹤算「定點底片」，每個鏡頭 1 到 5 張
  python film3d.py draw 影片.json [--shots a,b]    把底片接成運鏡，演員用動畫上色器逐格畫上去，輸出 clips/
  python film3d.py check 影片.json                 開算前自動檢查：臉有沒有被擋住、切到、太小（一支片約 1 到 3 分鐘）
  python film3d.py shoot 影片.json                 有顯示卡時：每一格都整張用 Blender 算（最真實、最慢）
  共用選項 [--still] [--at .5] [--size 1920x1080] [--fps 24] [--samples 8] [--part 0/2] [--redo]
除了 mouth，都要用裝了 bpy、numpy、pillow、opencv-python-headless、OpenEXR 的 Python 執行，或 blender -b -P film3d.py -- …
每個鏡頭輸出 clips/<鏡號>.mp4，之後用 mv.py 剪接、上字幕。格式見 references/film3d.md。"""
import argparse, json, math, os, random, shutil, subprocess, sys, tempfile, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def ease(k, x):
    x = min(1, max(0, x))
    return x if k == "linear" else x * x if k == "in" else 1 - (1 - x) ** 2 if k == "out" else x * x * (3 - 2 * x)


def key(L, p, mix, kind="smooth"):
    """L = [[時間0~1, 值], …]，取 p 這一刻的值"""
    if not isinstance(L, list) or not L or not isinstance(L[0], list) or len(L[0]) != 2 or not isinstance(L[0][0], (int, float)):
        return L
    if p <= L[0][0]:
        return L[0][1]
    for (a, x), (b, y) in zip(L, L[1:]):
        if p <= b:
            return mix(x, y, ease(kind, (p - a) / max(1e-6, b - a)))
    return L[-1][1]


SIZES = dict(close=(1.7, 55, -.09), medium=(2.5, 45, -.24), full=(4.4, 35, -.62))
MOVES = ("static", "push_in", "pull_out", "arc", "crane_up", "crane_down", "truck", "dolly_zoom", "low")


def moves(s):
    """運鏡範本 → 攝影機位置。"move":"arc" 或 {"name":"arc","size":"medium","angle":10,"side":1,"amount":1}"""
    m = s.get("move")
    if not m or s.get("cam"):
        return s
    m = dict(name=m) if isinstance(m, str) else m; n = m["name"]
    if n not in MOVES or m.get("size", "medium") not in SIZES:
        raise SystemExit(f"鏡頭 {s['id']} 的運鏡看不懂：{m}（可用：{' '.join(MOVES)}；size：{' '.join(SIZES)}）")
    d, lens, z = SIZES[m.get("size", "medium")]; a, k, sd = m.get("angle", 0), m.get("amount", 1), m.get("side", 1)
    c = lambda an=0, el=2, r=1.0, x=0.0, ln=1.0: dict(orbit=[a + an * sd, el, round(d * r, 3)], lens=round(lens * ln, 1), look="head", off=[x * sd, 0, z], fstop=m.get("fstop", 2.8))
    far = 1 + 1.2 * k
    s["cam"] = dict(static=[c(-1), c(1)], push_in=[c(0, 3, 1 + .45 * k), c()], pull_out=[c(), c(0, 3, 1 + .45 * k)], arc=[c(-28 * k), c(28 * k)], crane_up=[c(-4, -3, 1.05), c(4, 26 * k, 1 + .6 * k)], crane_down=[c(4, 26 * k, 1 + .6 * k), c(-4, 0, 1.05)],
                    truck=[c(0, 2, 1, -.55 * k), c(0, 2, 1, .55 * k)], dolly_zoom=[c(), c(0, 2, far, 0, far)], low=[c(-8, -9, 1.0), c(8, -6, .92)])[n]
    if n in ("arc", "crane_up", "crane_down", "truck", "dolly_zoom"):
        s.setdefault("plates", [0, .25, .5, .75, 1])
    return s


def mouth(fn):
    """每個字的韻母 → 嘴型。有 onsets（每句的字開始時間）就用，沒有就平均分配。"""
    from pypinyin import lazy_pinyin, Style
    b = json.loads(Path(fn).read_text("utf-8")); d = Path(fn).parent
    L = json.loads((d / b["lyrics"]).read_text("utf-8")); out = []
    for l in L:
        W = [c for c in l["text"] if c.strip()]
        fin = lazy_pinyin("".join(W), style=Style.FINALS, strict=False)
        T = l.get("onsets") or [l["start"] + (l["end"] - l["start"]) * i / len(W) for i in range(len(W))]
        for i, (c, f, t) in enumerate(zip(W, fin, T)):
            e = T[i + 1] if i + 1 < len(T) else l["end"]
            m = f.replace("ü", "v")
            v = "A" if "a" in m else "O" if m in ("o", "uo", "ou", "iou", "iu", "ong", "iong") else "E" if "e" in m else "U" if m[:1] in ("u", "v") else "I"
            out.append([round(t, 3), round(min(e, t + 1.6), 3), v, "I" if m.endswith("i") and m != "i" else "U" if m.endswith(("o", "u")) and v == "A" else None])
    (d / "mouth.json").write_text(json.dumps(out), "utf-8"); return len(out)


def vowels(M, t):
    w = {}
    for a, e, v, v2 in M:
        if a - .06 <= t <= e:
            k = min(1, (t - a + .06) / .09) * min(1, max(0, (e - t) / .12)); n = (t - a) / max(.05, e - a)
            q = dict(A=.72, O=.62, U=.6, E=.42, I=.30)[v]
            if v2 and n > .55:
                w[v] = max(w.get(v, 0), k * q * (1 - (n - .55) * 1.6)); w[v2] = max(w.get(v2, 0), k * .3 * (n - .55) * 2)
            else:
                w[v] = max(w.get(v, 0), k * q * (1 - .35 * n))
    return w


def blink(t, seed=0):
    r = random.Random(seed); x = 1.3
    while x < t + .3:
        if 0 <= t - x < .16:
            return 1 - abs((t - x) / .08 - 1)
        x += r.uniform(1.8, 4.6)
    return 0


def shoot(a):
    import bpy
    from mathutils import Matrix, Vector
    import actor3d, street3d
    from common import ffmpeg
    fn = Path(a.file).resolve(); d = fn.parent; b = json.loads(fn.read_text("utf-8"))
    if not a.still and not a.shots and a.cmd in ("draw", "shoot"):                              # 背景可以先算，人物跟著歌走，要等歌定案
        import project
        project.gate(fn, d / b["audio"] if b.get("audio") else None)
    import stage3d
    ly = b.get("lyrics"); stage3d.timing(b, d)
    import beats
    BT = beats.read(b, d); b["shots"] = [moves(s) for s in b["shots"]]
    M = json.loads((d / "mouth.json").read_text("utf-8")) if (d / "mouth.json").exists() else []
    bpy.ops.wm.read_factory_settings(use_empty=True); stage3d._M.clear()
    sc = bpy.context.scene
    try:
        import addon_utils
        addon_utils.enable("cycles"); addon_utils.enable("io_scene_gltf2")
    except Exception:
        pass
    model, who = d / b["actor"], b.get("actor_name")
    if not model.is_file():                                                                 # 不是檔案路徑，就當成角色名字
        import character
        c = character.get(b["actor"]); model, who = c["model_file"], who or b["actor"]
        if not model:
            raise SystemExit(f"角色「{b['actor']}」找不到模型檔，請重新執行 character.py new。")
    S = street3d.corner(*(b.get("fonts") or [street3d.find_font()] * 2), title=b.get("title"), actor=who)
    act = actor3d.Actor(str(Path(model).resolve()), .0022 if a.cmd == "shoot" else 0)
    size = tuple(int(x) for x in a.size.split("x"))
    sc.render.engine = "BLENDER_EEVEE" if a.engine == "eevee" else "CYCLES"
    g = None
    if a.engine == "cycles" and a.cmd not in ("draw", "check"):
        g = stage3d.gpu(); c = sc.cycles; c.device = "GPU" if g else "CPU"; c.samples = a.samples or (96 if g else 20); c.use_denoising = True; c.denoiser = "OPENIMAGEDENOISE"
        c.use_adaptive_sampling = True; c.adaptive_threshold = .04; c.max_bounces = 4; c.diffuse_bounces = 1; c.glossy_bounces = 2; c.transparent_max_bounces = 10; c.transmission_bounces = 0
        c.caustics_reflective = c.caustics_refractive = False; c.sample_clamp_indirect = 3; c.sample_clamp_direct = 12; c.use_light_tree = True; c.light_sampling_threshold = .02
        sc.render.use_persistent_data = True
        for o in bpy.data.objects:
            if o.type == "LIGHT":
                o.visible_camera = False
    elif a.cmd not in ("draw", "check"):
        sc.eevee.taa_render_samples = a.samples or 24
        for k, v in (("use_raytracing", True), ("use_shadows", True)):
            try:
                setattr(sc.eevee, k, v)
            except Exception:
                pass
    sc.render.resolution_x, sc.render.resolution_y = size; sc.render.fps = a.fps; sc.render.image_settings.file_format = "PNG"; sc.render.image_settings.compression = 15
    sc.view_settings.view_transform = "AgX"
    try:
        sc.view_settings.look = b.get("look", "AgX - Medium High Contrast")
    except TypeError:
        pass
    sc.view_settings.exposure = b.get("exposure", .75)
    cam = bpy.data.cameras.new("c"); co = bpy.data.objects.new("c", cam); sc.collection.objects.link(co); sc.camera = co; cam.sensor_width = 36; cam.clip_start = .03; cam.clip_end = 400
    cam.dof.use_dof = True; cam.dof.aperture_blades = 7
    # 臉永遠有一點眼神光
    eye = street3d.light("AREA", (0, -1, 1.6), 1, "#fff0e6", .35); eye.visible_camera = False if hasattr(eye, "visible_camera") else None
    lp = lambda x, y, k: actor3d.lerp(x, y, k)

    now = {}

    def pose(s, p, t):
        """p = 這個鏡頭 0~1，t = 秒（從鏡頭開始）"""
        T = s["t0"] + t; A = s.get("actor", {})
        yaw, loc = key(A.get("yaw", 0), p, lp), key(A.get("loc", [0, 0, 0]), p, lp, A.get("move", "linear"))
        P = A.get("pose", "stand")
        P = key([[k, actor3d.full(v)] for k, v in P], p, lp) if isinstance(P, list) else actor3d.full(P)
        if A.get("groove"):                                                                 # 跟著拍子搖
            bt = T * b.get("bpm", 100) / 60 * math.pi; k = A["groove"]; q = math.sin(bt / 2); dn = abs(math.cos(bt / 2)) ** 2
            P = {**P, "hip": [P["hip"][0] + .035 * k * q, P["hip"][1], P["hip"][2] - .022 * k * dn, P["hip"][3] + 5 * k * q, P["hip"][4] - 2.5 * k * q], "spine": [P["spine"][0] + 2 * k * dn, P["spine"][1] + 4 * k * q, P["spine"][2] - 7 * k * q], "head": [P["head"][0] + 4 * k * dn, P["head"][1] - 5 * k * q, P["head"][2]]}
        if A.get("walk"):
            w, _ = actor3d.walk(T, A["walk"], A.get("stride", .27)); P = {**P, **w, "head": P["head"]}
        if A.get("walk_until") is not None and p > A["walk_until"]:
            P = actor3d.full(A.get("then", "relaxed"))
        act.apply(P, loc, yaw, T, A.get("wind", .7))
        hide = A.get("hide", False)
        for o in act.mesh:
            o.hide_render = hide or a.cmd == "plates"
        f = A.get("face", "neutral")
        f = key([[k, dict(actor3d.FACES[v], _=0)] for k, v in f], p, lp) if isinstance(f, list) else dict(actor3d.FACES[f])
        f.pop("_", None)
        act.face(f, vowels(M, T) if A.get("sing") else None, 0 if A.get("noblink") else blink(T, 3))
        L = {k: key(v, p, lp, "linear") for k, v in s.get("lights", {}).items()}
        R = {**b.get("react", {}), **s.get("react", {})}                                    # 跟著鼓點：底片固定不動，只在 draw 和 shoot 時作用
        hit = beats.level(BT, T) if BT and a.cmd in ("draw", "shoot") else 0; hi = beats.level(BT, T, "high") if BT and a.cmd in ("draw", "shoot") else 0
        if a.cmd == "shoot" and hit:
            L = {k: L.get(k, 1.0) * (1 + R.get("light", 0) * (hit - .4)) for k in ("key", "back", "fill", "seat")}
        street3d.set_lights(S, L, T, s.get("tl", "r"), key(s.get("neon", 1.0), p, lp) * (1 + (R.get("neon", 0) * (hi - .4) if a.cmd == "shoot" and BT else 0)), key(s.get("street", 1.0), p, lp)); street3d.set_sky(S, key(s.get("sky", 0), p, lp)); sc.view_settings.exposure = b.get("exposure", .75) + .35 * key(s.get("sky", 0), p, lp)
        bpy.context.view_layer.update()
        hd = act.bone("head").translation + Vector((0, 0, .07))
        C = s["cam"]; C = C if isinstance(C, list) else [C]
        n = len(C); W = [[c.get("t", i / max(1, n - 1)), c] for i, c in enumerate(C)]

        allorb = all("orbit" in c for c in C)

        def solve(c):
            lk = c.get("look", "head"); tg = hd if lk == "head" else act.bone("hips").translation if lk == "hips" else Vector(lk)
            tg = tg + Vector(c.get("off", (0, 0, 0)))
            orb = None
            if "orbit" in c:                                                                # [繞著主角的角度, 仰角, 距離]
                ya, el, di = c["orbit"]; ya, el = math.radians(ya + (yaw if c.get("follow") else 0)), math.radians(el); ps = tg + Vector((math.sin(ya) * math.cos(el), -math.cos(ya) * math.cos(el), math.sin(el))) * di; orb = [ya, el, di]
            else:
                ps = Vector(c["pos"])
            return dict(**({"orb": orb} if orb and allorb else {}), pos=list(ps), tgt=list(tg), lens=c.get("lens", 35), f=c.get("fstop", 2.8), roll=c.get("roll", 0), fd=(ps - (hd if c.get("focus", "head") == "head" and not hide else tg if c.get("focus", "head") in ("head", "look") else Vector(c["focus"]))).length)
        q = key([[k, solve(c)] for k, c in W], p, lp, s.get("ease", "smooth"))
        sh = (s.get("shake", .5) + 3 * R.get("shake", 0) * hit) * .006; q["lens"] *= 1 + .06 * R.get("zoom", 0) * hit
        ps, tg = Vector(q["pos"]), Vector(q["tgt"])
        if "orb" in q:                                                                      # 繞拍走圓弧，不走直線，才不會中途貼到臉上
            ya, el, di = q["orb"]; ps = tg + Vector((math.sin(ya) * math.cos(el), -math.cos(ya) * math.cos(el), math.sin(el))) * di
        if not hide and all(c.get("focus", "head") == "head" for c in C):
            q["fd"] = (ps - hd).length                                                      # 焦點跟著臉，不會中途失焦
        ps += Vector((sh * math.sin(T * 1.1) + sh * .5 * math.sin(T * 2.7), 0, sh * math.sin(T * 1.5 + 1))); ps.z = max(.08, ps.z)
        co.matrix_world = Matrix.Translation(ps) @ (tg - ps).to_track_quat("-Z", "Y").to_matrix().to_4x4() @ Matrix.Rotation(math.radians(q["roll"] + s.get("shake", .5) * .25 * math.sin(T * .9)), 4, "Z")
        cam.lens = q["lens"]; cam.dof.focus_distance = max(.1, q["fd"]); cam.dof.aperture_fstop = q["f"]
        now.update(pulse=R.get("light", 0) * (hit - .4) if hit else 0, glow=R.get("neon", 0) * hi, T=T, hd=hd.copy(), hide=hide, lights={k: key(s.get("lights", {}).get(k, 1.0), p, lp, "linear") for k in ("key", "back", "fill", "seat")}, sky=key(s.get("sky", 0), p, lp), neon=key(s.get("neon", 1.0), p, lp), street=key(s.get("street", 1.0), p, lp), fd=q["fd"], fstop=q["f"], lens=q["lens"])
        v = (ps - hd).normalized(); eye.location = hd + v * 1.3 + Vector((0, 0, .35)); eye.rotation_euler = (hd - eye.location).to_track_quat("-Z", "Y").to_euler(); eye.data.energy = s.get("eye", 1.6) * (0 if hide or a.cmd == "plates" else 1)

    only = a.shots.split(",") if a.shots else None
    T = [s for s in b["shots"] if (not only or s["id"] in only) and s.get("cam")]
    i, n = (int(x) for x in a.part.split("/"))
    if a.cmd == "check":
        return check(sc, T, pose, now, act, co)
    if a.cmd == "plates":
        import comp3d
        return comp3d.plates(sc, d, T[i::n], pose, a)
    if a.cmd == "draw":
        import comp3d
        keep = {*act.mesh, act.arm, act.root, co, *(l["light"] for l in S["lamps"].values())}   # 場景已經在底片裡了，拿掉才跑得快
        for o in list(sc.collection.objects):
            if o not in keep and o.type in ("MESH", "CURVE", "LIGHT"):
                sc.collection.objects.unlink(o)
        return comp3d.draw(sc, d, T[i::n], pose, now, act, S, co, a, b)
    for s in T[i::n]:
        dur = s["t1"] - s["t0"]; t0 = time.time()
        if a.still:
            o = d / "stills"; o.mkdir(exist_ok=True); pose(s, a.at, a.at * dur); sc.render.filepath = str(o / f"{s['id']}.png"); bpy.ops.render.render(write_still=True); print(f"鏡頭 {s['id']} 試拍 {time.time() - t0:.1f} 秒", flush=True); continue
        o = d / "clips"; o.mkdir(exist_ok=True); out = o / f"{s['id']}.mp4"
        if out.exists() and not a.redo:
            continue
        fr = d / "frames3d" / s["id"]; fr.mkdir(parents=True, exist_ok=True)
        if a.redo:
            shutil.rmtree(fr); fr.mkdir()
        N = max(2, round(dur * a.fps))
        for k in range(N):                                                                  # 每格存檔，中斷了可以接著算
            f = fr / f"{k:04d}.png"
            if f.exists():
                continue
            pose(s, k / (N - 1), k / a.fps); sc.render.filepath = str(fr / "tmp.png"); bpy.ops.render.render(write_still=True); os.replace(fr / "tmp.png", f)
        part = o / f"{s['id']}.part.mp4"
        subprocess.run([ffmpeg(), "-y", "-v", "error", "-framerate", str(a.fps), "-i", str(fr / "%04d.png"), "-c:v", "libx264", "-crf", "12", "-preset", "fast", "-pix_fmt", "yuv420p", str(part)], check=True)
        os.replace(part, out); print(f"鏡頭 {s['id']} 完成，{N} 格，每格 {(time.time() - t0) / N:.1f} 秒", flush=True)


def check(sc, T, pose, now, act, co):
    """每個鏡頭看 5 個時間點：從攝影機往臉射幾條線，看有沒有東西擋著；再看頭的位置和大小"""
    import bpy
    from bpy_extras.object_utils import world_to_camera_view as proj
    from mathutils import Vector
    bad = 0
    for o in [*act.mesh, *(o for o in sc.objects if o.name.startswith("beam"))]:
        o.hide_viewport = True                                                              # 演員自己和看得穿的光束不算遮擋
    for s in T:
        dur = s["t1"] - s["t0"]; R = {}; seen = 0
        for p in (0, .25, .5, .75, 1):
            pose(s, p, p * dur)
            if now["hide"]:
                continue
            bpy.context.view_layer.update(); dg = bpy.context.evaluated_depsgraph_get(); hd = now["hd"]; o = co.matrix_world.translation; side = co.matrix_world.to_3x3() @ Vector((1, 0, 0))
            top, chin = proj(sc, co, hd + Vector((0, 0, .17))), proj(sc, co, hd - Vector((0, 0, .10))); size = abs(top.y - chin.y)
            if chin.z <= 0 or not (-.02 < chin.x < 1.02) or top.y < 0 or chin.y > 1:
                continue                                                                    # 頭不在畫面裡
            seen += 1; at = f"{p:.0%}"
            if (hd - o).length < .45:
                R.setdefault("攝影機太貼近臉", []).append(at)
            if top.y > 1.0 and size < .45 and chin.y < .95:
                R.setdefault("頭頂被切到", []).append(at)
            if chin.x < .06 or chin.x > .94:
                R.setdefault("人太靠邊", []).append(at)
            hit = {}
            for q in (hd, hd + side * .06, hd - side * .06, hd + Vector((0, 0, .09)), hd - Vector((0, 0, .06))):
                v = q - o; ok, _, _, _, ob, _ = sc.ray_cast(dg, o, v.normalized(), distance=max(.01, v.length - .22))
                if ok:
                    hit[ob.name] = hit.get(ob.name, 0) + 1
            if sum(hit.values()) >= 2:
                R.setdefault("臉被場景裡的東西擋住", []).append(at)
        if R:
            bad += 1; print(f"鏡頭 {s['id']}：" + "；".join(f"{k}（{'、'.join(v)}）" for k, v in R.items()), flush=True)
        elif not seen and not s.get("actor", {}).get("hide") and s.get("actor", {}).get("sing"):
            bad += 1; print(f"鏡頭 {s['id']}：主角在唱，但臉一直不在畫面裡", flush=True)
    print(f"檢查完 {len(T)} 個鏡頭，{bad} 個要看一下。" + ("有些可能是故意的（例如前景走過），打開試拍圖確認。" if bad else ""), flush=True)


def main():
    from common import utf8
    utf8()
    av = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cmd", choices=["mouth", "check", "plates", "draw", "shoot"]); p.add_argument("file"); p.add_argument("--shots"); p.add_argument("--still", action="store_true"); p.add_argument("--at", type=float, default=.5); p.add_argument("--size", default="1920x1080"); p.add_argument("--fps", type=int, default=24)
    p.add_argument("--samples", type=int, default=0); p.add_argument("--engine", choices=["cycles", "eevee"], default="cycles"); p.add_argument("--part", default="0/1"); p.add_argument("--redo", action="store_true")
    a = p.parse_args(av)
    print(mouth(a.file)) if a.cmd == "mouth" else shoot(a)


if __name__ == "__main__":
    main()
