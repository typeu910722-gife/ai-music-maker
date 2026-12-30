"""自動畫 MV：角色設定 + 分鏡腳本（JSON） + 歌曲 + 歌詞時間 -> 影片。
  python mv.py check  分鏡.json                檢查分鏡有沒有寫錯
  python mv.py cast   分鏡.json -o 角色.png     角色設定圖
  python mv.py sheet  分鏡.json -o 分鏡表.jpg   每個鏡頭抓一格，先看過再算整支
  python mv.py script 分鏡.json -o 腳本.md      文字版腳本
  python mv.py render 分鏡.json -o MV.mp4 [--shots 3,4]  輸出影片
  python mv.py align  歌曲.wav 歌詞.txt -o 歌詞.json     抓每一句的開始時間（需要 faster-whisper）"""
import argparse, json, math, os, random, re, subprocess, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
import skia
import people
from people import col, fill, figure, grad, line, path, candy, lerp, blend, FACES, FBASE, POSES, PBASE, P
from scenes import SCENES, X0, X1, Y0, Y1, blur, glow
from common import MusicError, ffmpeg, load, utf8

W, H = 1920, 1080
SC = 1.2
FONTS = dict(sans=["Noto Sans CJK TC", "Microsoft JhengHei", "PingFang TC", "Noto Sans TC", "WenQuanYi Zen Hei", "Arial Unicode MS"],
             serif=["Noto Serif CJK TC", "Noto Serif TC", "PMingLiU", "Songti TC", "Noto Sans CJK TC", "Microsoft JhengHei"],
             hand=["LXGW WenKai TC", "DFKai-SB", "BiauKai", "Noto Serif CJK TC", "Microsoft JhengHei", "PingFang TC"])
_F = {}


def fonts():
    if not _F:
        m = skia.FontMgr()
        for k, names in FONTS.items():
            for n in names:
                tf = m.matchFamilyStyle(n, skia.FontStyle.Bold() if k != "hand" else skia.FontStyle.Normal())
                if tf and skia.Font(tf, 20).textToGlyphs("愛")[0]:
                    _F[k] = tf
                    break
            else:
                raise MusicError("找不到中文字型，請先安裝 Noto Sans TC（Google Fonts 免費下載）")
    return _F


def ease(k, x):
    x = min(1, max(0, x))
    return {"linear": x, "in": x * x, "out": 1 - (1 - x) ** 2, "snap": 1 - (1 - x) ** 5}.get(k, x * x * (3 - 2 * x))


def two(v, d=None):
    if v is None:
        v = d
    return v if isinstance(v, list) and len(v) == 2 else [v, v]


def load_board(fn):
    fn = Path(fn)
    b = json.loads(fn.read_text("utf-8"))
    b["_dir"] = str(fn.parent.resolve())
    ly = b.get("lyrics", [])
    if isinstance(ly, str):
        ly = json.loads((fn.parent / ly).read_text("utf-8"))
    b["lyrics"] = ly
    err = []

    def when(v, i):
        if isinstance(v, (int, float)):
            return float(v)
        if re.fullmatch(r"B\d+([+-][\d.]+)?", str(v)):
            import beats
            try:
                return beats.when(v, beats.read(b, fn.parent))
            except MusicError as e:
                err.append(f"第 {i + 1} 個鏡頭：{e}"); return 0.0
        m = re.fullmatch(r"L(\d+)([+-][\d.]+)?", str(v))
        if not m or not 1 <= int(m[1]) <= len(ly):
            err.append(f"第 {i + 1} 個鏡頭的時間看不懂：{v}（寫秒數；L3、L3-0.5 代表第 3 句歌詞；B9 代表第 9 小節）")
            return 0.0
        return max(0.0, ly[int(m[1]) - 1]["start"] + float(m[2] or 0))
    S = b["shots"]
    for i, s in enumerate(S):
        s.setdefault("id", str(i + 1))
        s["t0"] = when(s.get("start", 0), i)
    end = float(b["duration"])
    for i, s in enumerate(S):
        s["t1"] = S[i + 1]["t0"] if i + 1 < len(S) else end
        if s["t1"] - s["t0"] < .3:
            err.append(f"鏡頭 {s['id']} 只有 {s['t1'] - s['t0']:.2f} 秒，太短或順序錯了")
        if s["scene"] not in SCENES:
            err.append(f"鏡頭 {s['id']} 沒有這個場景：{s['scene']}（可用：{' '.join(SCENES)}）")
        for a in s.get("actors", []):
            if a["who"] not in b["cast"]:
                err.append(f"鏡頭 {s['id']} 的角色 {a['who']} 不在 cast 裡")
            for k, T in (("pose", POSES), ("face", FACES)):
                for q in two(a.get(k), "stand" if k == "pose" else "neutral"):
                    if isinstance(q, str) and q not in T:
                        err.append(f"鏡頭 {s['id']} 沒有這個{'姿勢' if k == 'pose' else '表情'}：{q}（可用：{' '.join(T)}）")
    if S[0]["t0"] > .01:
        err.append("第一個鏡頭要從 0 秒開始")
    if err:
        raise MusicError("分鏡有問題：\n" + "\n".join(err))
    return b


class Cel:
    """會動的動畫畫格：景深視差 + 頭髮飄動 + 呼吸 + 眨眼 + 對嘴。人物動作一秒 12 格，運鏡維持滿格，這是日本動畫的做法。"""

    def __init__(s, d, sh, b):
        import cv2
        s.cv, s.s, s.b = cv2, sh, b
        g = lambda k: d / f"{sh.get('cel', sh['id'])}{k}.png"
        rd = lambda k: cv2.imread(str(g(k)))[:, :, ::-1].copy() if g(k).exists() else None
        s.base, s.blink, s.talk = rd(""), rd("_blink"), rd("_talk")
        s.small = 4
        w, h = W // s.small, H // s.small
        dp = cv2.imread(str(g("_depth")), 0)
        s.dep = cv2.resize(dp, (w, h)).astype(np.float32) / 255 if dp is not None else np.zeros((h, w), np.float32)
        s.yy, s.xx = np.mgrid[0:h, 0:w].astype(np.float32)
        near = np.clip((s.dep - .35) / .3, 0, 1)
        im = cv2.resize(s.base, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32)
        hs = cv2.cvtColor(im.astype(np.uint8), cv2.COLOR_RGB2HSV)
        hair = ((hs[..., 2] < sh.get("hair_dark", 80)).astype(np.float32)) * near             # 近處的深色區域當作頭髮
        fb = sh.get("face_box")
        if fb:                                                                             # 臉和頭頂不動，離臉越遠的髮尾越會飄
            fx, fy, fw, fh = (v / s.small for v in fb)
            r = np.hypot((s.xx - fx - fw / 2) / fw, (s.yy - fy - fh / 2) / fh)
            hair *= np.clip((r - .75) / .9, 0, 1) * np.clip((s.yy - fy - fh * .2) / fh, 0, 1)
            s.body = near * np.clip((s.yy - fy) / fh, 0, 1.2)
        else:
            hair *= .5
            s.body = near * .6
        s.hair = cv2.GaussianBlur(hair, (0, 0), 7)
        s.scr = np.full((H, W, 4), 255, np.uint8)

    def draw(s, c, t, p, cam, T):
        cv, sh = s.cv, s.s
        x, y, z, rot = cam
        tt = math.floor(t * 12) / 12
        im = s.base
        q = (tt + sh.get("blink_at", 1.1)) % 3.4
        if s.blink is not None and q > 3.2 and "blink" in sh.get("acting", ["blink", "talk"]):
            im = s.blink
        elif s.talk is not None and s.singing(T):
            im = s.talk if math.floor(T * 7.5) % 2 == 0 else s.base
        wind = sh.get("wind", 1.0)
        ph = s.yy * .055 - tt * 3.1 + s.xx * .02
        dx = s.hair * wind * (3.4 * np.sin(ph) + 1.6 * np.sin(ph * 1.9 + 1))                      # 縮小座標的像素
        dy = s.hair * wind * 1.0 * np.sin(ph * 1.3) + s.body * .55 * math.sin(tt * 1.9)
        px, py = (x - 960) / s.small, (y - 540) / s.small
        k = sh.get("parallax", .16)
        d0 = s.dep - .45                                                                    # 近的移動多、遠的移動少
        a = math.radians(rot)
        w, h = W / s.small, H / s.small
        zz = 1 / (z * (1 + k * .5 * (z - 1) * d0))
        ux, uy = s.xx - w / 2, s.yy - h / 2
        mx = (ux * math.cos(a) + uy * math.sin(a)) * zz + w / 2 + px * (1 + k * d0) + sh.get("drift", 1) * 5 * k * d0 * math.sin(t * .7) + dx
        my = (-ux * math.sin(a) + uy * math.cos(a)) * zz + h / 2 + py * (1 + k * d0) + dy
        mx, my = (cv.resize(m, (W, H), interpolation=cv.INTER_LINEAR) * s.small + (s.small - 1) / 2 for m in (mx, my))
        s.scr[..., :3] = cv.remap(im, mx, my, cv.INTER_LINEAR if z < 1.25 else cv.INTER_CUBIC, borderMode=cv.BORDER_REFLECT_101)
        c.drawImage(skia.Image.fromarray(s.scr, colorType=skia.kRGBA_8888_ColorType, copy=False), 0, 0)

    def singing(s, T):
        if "talk" not in s.s.get("acting", ["blink", "talk"]):
            return False
        return any(L["start"] <= T < L["end"] for L in s.b["lyrics"])


class Clip:
    """已經會動的片段（clips/<鏡號>.mp4，例如 ComfyUI 的 Wan 2.2 圖生影片）。自動配合鏡頭長度，太短就用一秒 12 格左右播，這本來就是日本動畫的格數。"""

    def __init__(s, fn, sh):
        import cv2
        s.cv, s.s, s.dur = cv2, sh, sh["t1"] - sh["t0"]
        cap = cv2.VideoCapture(str(fn))
        s.fps, s.f = cap.get(cv2.CAP_PROP_FPS) or 24, []
        a, z = sh.get("clip_trim", [0, None])
        while True:
            ok, im = cap.read()
            if not ok:
                break
            s.f.append(cv2.cvtColor(im, cv2.COLOR_BGR2RGB))
        cap.release()
        s.f = s.f[a:z]
        if not s.f:
            raise MusicError(f"片段打不開：{fn}")
        if sh.get("clip_reverse"):
            s.f = s.f[::-1]
        s.rate = sh.get("clip_fps") or min(s.fps, max(8, len(s.f) / s.dur))
        s.scr = np.full((H, W, 4), 255, np.uint8)
        s.last = None

    def draw(s, c, t, p, cam, T):
        cv = s.cv
        i = min(len(s.f) - 1, max(0, int(t * s.rate + 1e-6)))
        im = s.f[i]
        h, w = im.shape[:2]
        x, y, z, rot = cam
        k = max(W / w, H / h) * z
        a = math.radians(rot); ca, sa = math.cos(a) / k, math.sin(a) / k
        cx, cy = w / 2 + (x - 960) * w / W, h / 2 + (y - 540) * h / H                         # 目的座標反推來源座標
        M = np.float32([[ca, sa, cx - ca * W / 2 - sa * H / 2], [-sa, ca, cy + sa * W / 2 - ca * H / 2]])
        o = cv.warpAffine(im, M, (W, H), flags=cv.INTER_CUBIC | cv.WARP_INVERSE_MAP, borderMode=cv.BORDER_REFLECT_101)
        g = cv.GaussianBlur(o, (0, 0), 1.6)
        s.scr[..., :3] = cv.addWeighted(o, 1.55, g, -.55, 0)                                  # 放大後把線條收乾淨
        c.drawImage(skia.Image.fromarray(s.scr, colorType=skia.kRGBA_8888_ColorType, copy=False), 0, 0)


class Shot:
    def __init__(s, b, sh):
        s.b, s.s, s.dur = b, sh, sh["t1"] - sh["t0"]
        d, nm = Path(b["_dir"]), sh.get("cel", sh["id"])
        s.clip = (d / "clips" / f"{nm}.mp4").exists() and not sh.get("no_clip")
        s.cel = Clip(d / "clips" / f"{nm}.mp4", sh) if s.clip else Cel(d / "cels", sh, b) if (d / "cels" / f"{nm}.png").exists() else None
        op = dict(sh.get("opt", {}))
        if op.get("bg"):
            op["bg"] = str(Path(b["_dir"]) / op["bg"])
        sc = SCENES[sh["scene"]](op, fonts())
        s.sc, s.layers = sc, []
        s.light = {**sc["light"], **sh.get("light", {})}
        s.fx = [tuple(f) if isinstance(f, (list, tuple)) else (f, 1.0) for f in (sh["fx"] if "fx" in sh else [] if s.cel else sc["fx"])] + [tuple(f) if isinstance(f, list) else (f, 1.0) for f in sh.get("fx_add", [])]
        dof = sh.get("dof", 0)
        for L in ([] if s.cel else sc["layers"]):
            if not isinstance(L[0], str):
                d, fn, bl = L
                bl += dof * (1 if d < .99 else .0)
                sf = skia.Surface(int((X1 - X0) * SC), int((Y1 - Y0) * SC))
                c = sf.getCanvas()
                c.scale(SC, SC); c.translate(-X0, -Y0)
                if bl:
                    c.saveLayer(None, P(ImageFilter=skia.ImageFilters.Blur(bl * SC, bl * SC, skia.TileMode.kClamp)))
                fn(c)
                if bl:
                    c.restore()
                s.layers.append(("img", d, sf.makeImageSnapshot()))
            else:
                s.layers.append(L)
        r = random.Random(sh["id"])
        s.parts = [(r.random(), r.random(), r.random(), r.random()) for _ in range(260)]
        n = np.random.default_rng(3).integers(0, 256, (540, 960), np.uint8)
        g = np.dstack([n, n, n, np.full_like(n, 255)])
        s.grain = skia.Image.fromarray(np.ascontiguousarray(g), colorType=skia.kBGRA_8888_ColorType)

    def val(s, v, d, x):
        a, b = two(v, d)
        return lerp(a, b, x)

    def actor(s, a, p, t):
        """某一刻的位置、姿勢、表情"""
        u0, u1 = a.get("at", [0, 1])
        k = ease(a.get("ease", "smooth"), (p - u0) / max(1e-3, u1 - u0))
        mv = a.get("move_at", [0, 1])
        km = ease(a.get("move_ease", "linear"), (p - mv[0]) / max(1e-3, mv[1] - mv[0]))
        g = lambda T, B, v, d: blend(*[(T[q] if isinstance(q, str) else {kk: tuple(vv) if isinstance(vv, list) else vv for kk, vv in q.items()}) for q in two(v, d)], k, B)
        pose, face = g(POSES, PBASE, a.get("pose"), "stand"), g(FACES, FBASE, a.get("face"), "neutral")
        if face["eye"] > .3 and not a.get("noblink"):                                    # 眨眼
            q = (t + 1.7 * len(a["who"])) % 3.9
            if q < .16:
                face["eye"] *= abs(q - .08) / .08
        kid = a.get("age", "adult") == "child"
        h = s.val(a.get("h"), 560 if kid else 800, km)
        x, y = s.val(a.get("x"), 960, km), s.val(a.get("y"), 1000, km)
        if a.get("orbit"):
            rx, ry, sp, ph = a["orbit"]
            an = t * sp + ph
            x, y = x + rx * math.cos(an), y + ry * math.sin(an)
            h *= 1 + .16 * math.sin(an)
        wk = a.get("walk")
        return dict(x=x, y=y, h=h, pose=pose, face=face, turn=s.val(a.get("turn"), 0, k), view=a.get("view", "front"),
                    walk=(t * wk) % 1 if wk else None, props=tuple(a.get("props", ())), age=a.get("age", "adult"))

    def camera(s, p, t):
        cs = (s.s.get("cel_cam") or [{"zoom": 1.04}, {"zoom": 1.14}]) if s.cel else s.s.get("cam") or [{}]
        if s.clip:                                                                       # 片段自己有動作，運鏡收一半，也少放大一點保持清楚
            cs = s.s.get("clip_cam") or [{**q, "zoom": 1 + (q.get("zoom", 1) - 1) * .45} for q in (cs if isinstance(cs, list) else [cs])]
        cs = cs if isinstance(cs, list) else [cs]
        k = ease(s.s.get("ease", "smooth"), p)
        out = []
        for c in (cs[0], cs[-1]):
            x, y, z = c.get("x", 960), c.get("y", 540), c.get("zoom", 1)
            if c.get("on") and not s.cel:                                                              # 鏡頭鎖定某個角色的臉
                a = next(q for q in s.s["actors"] if q["who"] == c["on"])
                A = s.actor(a, p if c.get("follow", 1) else 0, t)
                kid = A["age"] == "child"
                u = A["h"] / ((1.62 + 1.22 + .06 + 1.06) if kid else 5.5)
                hip = A["pose"]["hip"] * .92 * (1.62 if kid else 2.78)
                tall = (1.62 + 1.22 + .06) if kid else (4.53 if s.b["cast"][a["who"]].get("body", "f") == "f" else 4.72)
                lean = math.radians(A["pose"]["lean"] * (-1 if A["turn"] < -.1 else 1))
                x, y = A["x"] + math.sin(lean) * u * 1.5 + c.get("dx", 0), A["y"] - (tall - hip + .42) * u + c.get("dy", 0)
            out.append((x, y, z, c.get("rot", 0)))
        x, y, z, r = (lerp(a, b, k) for a, b in zip(*out))
        z = math.exp(lerp(math.log(out[0][2]), math.log(out[1][2]), k))
        sh = s.s.get("shake", .35)                                                       # 手持鏡頭的微微晃動
        x += sh * (7 * math.sin(t * 1.1) + 4 * math.sin(t * 2.7 + 1)) / z ** .5; y += sh * (5 * math.sin(t * 1.4 + 2) + 3 * math.sin(t * 3.1)) / z ** .5
        return x, y, z, r + sh * .15 * math.sin(t * .9)

    def frame(s, c, T):
        """T = 全曲時間"""
        t, p = T - s.s["t0"], (T - s.s["t0"]) / s.dur
        x, y, z, rot = s.camera(p, t)
        bt = s.b.get("beat")
        if s.s.get("pulse") and bt:                                                      # 跟著拍子的脈動
            q = ((T - bt["offset"]) * bt["bpm"] / 60) % s.s.get("pulse_every", 2) / s.s.get("pulse_every", 2)
            z *= 1 + .035 * s.s["pulse"] * math.exp(-q * 7)
        c.clear(skia.ColorBLACK)
        if s.cel:
            m = max(0, (W - W / max(z, 1.001)) / 2 - 6), max(0, (H - H / max(z, 1.001)) / 2 - 6)          # 鏡頭不超出畫面
            s.cel.draw(c, t, p, (min(960 + m[0], max(960 - m[0], x)), min(540 + m[1], max(540 - m[1], y)), z, rot), T)

        def cam(d):
            zz = 1 + (z - 1) * d if z >= 1 else z
            c.save(); c.translate(W / 2, H / 2); c.rotate(rot * d); c.scale(zz, zz); c.translate(-(960 + (x - 960) * d), -(540 + (y - 540) * d))
        v = lambda k, d: s.val(s.s.get("opt", {}).get(k), d, ease(s.s.get("opt", {}).get("ease", "smooth"), p))
        A = [] if s.cel else s.s.get("actors", [])

        def draw(sel):
            todo = []
            for i, a in enumerate(A):
                if a.get("layer", "front") == sel:
                    q = s.actor(a, p, t)
                    todo.append((q["y"] if a.get("orbit") else i, i, a, q))
            for _, i, a, q in sorted(todo, key=lambda e: e[:2]):
                cam(a.get("depth", 1.0))
                L = {**s.light, **a.get("light", {})}
                if a.get("alpha") is not None:
                    c.saveLayerAlpha(None, int(255 * min(1, max(0, s.val(a["alpha"], 1, p)))))
                figure(c, s.b["cast"][a["who"]], q["age"], q["pose"], q["face"], t + i * 1.3, q["x"], q["y"], q["h"], L, turn=q["turn"], view=q["view"], walk=q["walk"], props=q["props"], seed=i)
                if a.get("alpha") is not None:
                    c.restore()
                c.restore()
        seen = False
        for L in s.layers:
            if L[0] == "img":
                cam(L[1]); c.scale(1 / SC, 1 / SC); c.drawImage(L[2], X0 * SC, Y0 * SC, skia.SamplingOptions(skia.FilterMode.kLinear)); c.restore()
            elif L[0] == "dyn":
                cam(L[1]); L[2](c, t, p, v); c.restore()
            elif L[0] == "behind":
                draw("behind")
            else:
                draw("front"); seen = True
        s.effects(c, t, p, z)
        g = s.s.get("grade") if s.cel else s.sc.get("grade")
        if g:
            c.drawRect(skia.Rect(0, 0, W, H), P(Color=col(g[0], g[1]), BlendMode=skia.BlendMode.kSoftLight)); c.drawRect(skia.Rect(0, 0, W, H), P(Color=col(g[0], g[1] * .35)))
        c.drawRect(skia.Rect(0, 0, W, H), P(Shader=skia.GradientShader.MakeRadial((W / 2, H / 2), 1180, [col("#000000", 0), col("#000000", 0), col("#000000", s.s.get("vignette", .34 if s.cel else .62))], [0, .48, 1])))
        s.overlay(c, t, p, T)
        c.save(); c.translate(-(int(T * 24) * 337 % 400), -(int(T * 24) * 211 % 300)); c.scale(2.6, 2.6)
        c.drawImage(s.grain, 0, 0, skia.SamplingOptions(), P(BlendMode=skia.BlendMode.kOverlay, Alphaf=.055)); c.restore()

    def effects(s, c, t, p, z):
        for nm, k in s.fx:
            if nm == "rain":
                for i, (a, b, d, e) in enumerate(s.parts[: int(230 * k)]):
                    sp = 1500 + 1300 * d
                    yy = (b * 1400 + t * sp) % 1400 - 160
                    xx = (a * 2300 - yy * .16) - 60
                    ln = 40 + 90 * d
                    c.drawLine(xx, yy, xx - ln * .16, yy + ln, line("#c8d8ff", 1 + 1.8 * d, .13 + .30 * d))
            elif nm == "dust":
                for a, b, d, e in s.parts[: int(46 * k)]:
                    xx, yy = (a * W + 26 * math.sin(t * .5 + e * 9) + t * 9 * (d - .3)) % W, (b * H - t * (6 + 12 * d)) % H
                    c.drawCircle(xx, yy, 1.5 + 3.5 * d, fill("#fff2d0", (.12 + .30 * e) * (.6 + .4 * math.sin(t * 1.6 + e * 20))))
            elif nm == "beams":
                for i in range(4):
                    x = -200 + i * 430 + 24 * math.sin(t * .3 + i)
                    c.drawPath(path((x, -40), (x + 170, -40), (x + 820, H + 40), (x + 470, H + 40)), P(AntiAlias=True, BlendMode=skia.BlendMode.kScreen, MaskFilter=blur(34), Color=col("#ffd890", (.10 + .03 * math.sin(t * .7 + i * 2)) * k)))
            elif nm in ("candy", "petals", "ash"):
                for i, (a, b, d, e) in enumerate(s.parts[: int((34 if nm == "candy" else 60) * k)]):
                    sp = 60 + 150 * d
                    yy = (b * 1300 + (t * sp if nm != "ash" else -t * sp * .5)) % 1300 - 100
                    xx = a * W + 50 * math.sin(t * .8 + e * 9)
                    if nm == "candy":
                        c.saveLayerAlpha(skia.Rect.MakeXYWH(xx - 90, yy - 90, 180, 180), int(255 * (.35 + .6 * d))); candy(c, xx, yy, 14 + 30 * d, rot=e * 360 + t * 60 * (d - .5)); c.restore()
                    elif nm == "petals":
                        c.save(); c.translate(xx, yy); c.rotate(e * 360 + t * 70); c.drawPath(path((0, -14), (13, 0, 0, 14), (-13, 0, 0, -14)), fill("#d3203a", .35 + .5 * d)); c.restore()
                    else:
                        c.drawCircle(xx, yy, 1.5 + 4 * d, fill("#ff8a70" if e > .8 else "#b8b8e0", .15 + .5 * d))
            elif nm == "flicker":
                q = random.Random(int(t * 14)).random()
                if q < .28 * k:
                    c.drawRect(skia.Rect(0, 0, W, H), fill("#000000", .35 + .4 * q))
            elif nm == "lightning":
                for at in (.22, .27, .74):
                    q = t - at * s.dur
                    if 0 <= q < .3:
                        c.drawRect(skia.Rect(0, 0, W, H), P(Color=col("#dfe6ff", .7 * k * math.exp(-q * 13)), BlendMode=skia.BlendMode.kScreen))
            elif nm == "bloom":                                                          # 柔光，日本動畫常見的空氣感
                sf = c.getSurface().makeImageSnapshot()
                f = skia.ImageFilters.Blur(26, 26, skia.TileMode.kClamp)
                c.saveLayer(None, P(ImageFilter=f, BlendMode=skia.BlendMode.kScreen, Alphaf=.30 * k)); c.drawImage(sf, 0, 0, skia.SamplingOptions(), P(ColorFilter=skia.ColorFilters.Matrix([1.7, 0, 0, 0, -.62, 0, 1.7, 0, 0, -.62, 0, 0, 1.7, 0, -.62, 0, 0, 0, 1, 0]))); c.restore()
            elif nm == "speed":                                                          # 集中線
                r = random.Random(int(t * 12))
                for _ in range(int(70 * k)):
                    a, w = r.random() * math.tau, .004 + r.random() * .012
                    r0 = 620 + r.random() * 260
                    c.drawPath(path((960 + r0 * 1.25 * math.cos(a), 540 + r0 * .8 * math.sin(a)), (960 + 1500 * math.cos(a - w), 540 + 1500 * math.sin(a - w)), (960 + 1500 * math.cos(a + w), 540 + 1500 * math.sin(a + w))), fill(s.s.get("speed_color", "#ffffff"), .75))
            elif nm == "hearts":
                for a, b, d, e in s.parts[: int(22 * k)]:
                    yy = (b * 1300 - t * (70 + 120 * d)) % 1300 - 100
                    xx, q = a * W + 40 * math.sin(t + e * 9), 10 + 26 * d
                    c.save(); c.translate(xx, yy); c.rotate(14 * math.sin(t * 1.5 + e * 7)); c.scale(q, q)
                    c.drawPath(path((0, .9), (-1.5, -.1, -.8, -1.2, 0, -.45), (.8, -1.2, 1.5, -.1, 0, .9)), fill("#ff4f78", .30 + .5 * d)); c.restore()
            elif nm == "red":
                c.drawRect(skia.Rect(0, 0, W, H), P(BlendMode=skia.BlendMode.kMultiply, Shader=skia.GradientShader.MakeRadial((W / 2, H / 2), 1100, [col("#ff9aa4"), col("#8a0f22")])))
            elif nm == "glitch" and random.Random(int(t * 10)).random() < .35 * k:
                sf = c.getSurface().makeImageSnapshot()
                r = random.Random(int(t * 10) + 5)
                for _ in range(9):
                    y, h, dx = r.randrange(0, H - 80), r.randrange(8, 70), r.randrange(-60, 60)
                    c.drawImageRect(sf, skia.Rect(0, y, W, y + h), skia.Rect(dx, y, W + dx, y + h))

    def overlay(s, c, t, p, T):
        F = fonts()
        for tx in s.s.get("text", []):                                                    # 畫面大字
            u0, u1 = tx.get("at", [0, 1])
            if not u0 <= p <= u1:
                continue
            q = (p - u0) * s.dur
            a = min(1, q / tx.get("fade", .5)) * min(1, max(0, (u1 - p) * s.dur / .4) if u1 < 1 else 1)
            f = skia.Font(F[tx.get("font", "serif")], tx.get("size", 150))
            sz, sp = tx.get("size", 150), tx.get("space", 1.12)
            n = len(tx["s"])
            if tx.get("vertical"):
                for i, ch in enumerate(tx["s"]):
                    qa = min(1, max(0, q - i * tx.get("step", .12)) / .4) * a
                    c.drawString(ch, tx.get("x", 960) - f.measureText(ch) / 2, tx.get("y", 300) + i * sz * sp, f, fill(tx.get("color", "#ffffff"), qa))
            else:
                ws = [f.measureText(ch) * sp for ch in tx["s"]]
                X = tx.get("x", 960) - sum(ws) / 2
                for i, ch in enumerate(tx["s"]):
                    qa = min(1, max(0, q - i * tx.get("step", .08)) / .4) * a
                    if tx.get("glow"):
                        c.drawString(ch, X, tx.get("y", 540), f, P(Color=col(tx["glow"], qa * .9), AntiAlias=True, MaskFilter=blur(sz * .12)))
                    c.drawString(ch, X, tx.get("y", 540), f, fill(tx.get("color", "#ffffff"), qa)); X += ws[i]
        if not s.s.get("no_lyric"):                                                        # 歌詞字幕
            for L in s.b["lyrics"]:
                if L["start"] - .12 <= T < L["end"] + .25 and L.get("text"):
                    a = min(1, (T - L["start"] + .12) / .22, max(0, (L["end"] + .25 - T) / .25))
                    f = skia.Font(F["serif"], 58)
                    ws = f.measureText(L["text"])
                    x, y = W / 2 - ws / 2, H - 82
                    c.drawString(L["text"], x, y, f, P(Color=col("#000000", .75 * a), AntiAlias=True, MaskFilter=blur(8))); c.drawString(L["text"], x, y, f, P(Color=col("#000000", .85 * a), AntiAlias=True, Style=P.kStroke_Style, StrokeWidth=7, StrokeJoin=P.kRound_Join))
                    c.drawString(L["text"], x, y, f, fill("#ffffff", a))
        for k, d, x in (("in", .5, t), ("out", .5, s.dur - t)):
            v = s.s.get(k)
            if v:
                v, d = (v[0], v[1]) if isinstance(v, list) else (v, .12 if v == "flash" else d)
                h = {"fade": "#000000", "black": "#000000", "white": "#ffffff", "flash": "#ffffff", "red": "#8a0f22"}[v]
                if x < d:
                    c.drawRect(skia.Rect(0, 0, W, H), fill(h, 1 - max(0, x) / d))


def _surface():
    a = np.zeros((H, W, 4), np.uint8)
    return a, skia.Surface.MakeRasterDirect(skia.ImageInfo.Make(W, H, skia.kRGBA_8888_ColorType, skia.kPremul_AlphaType), a)


def _render_shot(args):
    fn, i, fps, out, scale, crf = args
    b = load_board(fn)
    s = b["shots"][i]
    f0, f1 = round(s["t0"] * fps), round(s["t1"] * fps)
    a, sf = _surface()
    c, sh = sf.getCanvas(), Shot(b, s)
    tmp = Path(out).with_suffix(".part.mp4")
    vf = ["-vf", f"scale={int(W * scale) // 2 * 2}:-2"] if scale != 1 else []
    pr = subprocess.Popen([ffmpeg(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-", *vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf), "-pix_fmt", "yuv420p", "-threads", "2", str(tmp)], stdin=subprocess.PIPE)
    for n in range(f0, f1):
        sh.frame(c, (n + .5) / fps)
        sf.flushAndSubmit()
        pr.stdin.write(memoryview(a))
    pr.stdin.close()
    if pr.wait():
        raise MusicError(f"鏡頭 {s['id']} 輸出失敗")
    os.replace(tmp, out)
    return s["id"], f1 - f0


def render(fn, out, fps=24, only=None, workers=None, scale=1.0, crf=18):
    b = load_board(fn)
    if not only and scale >= .6:                                                            # 整支正式輸出前，歌要先經過使用者同意
        import project
        project.gate(fn, Path(b["_dir"]) / b["audio"] if b.get("audio") else None)
    tmp = Path(out).with_name(Path(out).stem + "_shots")
    tmp.mkdir(parents=True, exist_ok=True)
    files = [tmp / f"{i:03d}.mp4" for i in range(len(b["shots"]))]
    todo = [i for i, s in enumerate(b["shots"]) if (only is None or s["id"] in only) or not files[i].exists()]
    with ProcessPoolExecutor(workers or max(1, (os.cpu_count() or 2) - (os.cpu_count() or 2) // 4)) as ex:
        for k, (i, n) in enumerate(ex.map(_render_shot, [(str(fn), i, fps, str(files[i]), scale, crf) for i in todo])):
            print(f"鏡頭 {i} 完成（{k + 1}/{len(todo)}）", flush=True)
    lst = tmp / "list.txt"
    lst.write_text("".join(f"file '{f.name}'\n" for f in files), "utf-8")
    au = b.get("audio")
    au = [] if not au else ["-i", str(Path(b["_dir"]) / au)]
    part = Path(out).with_suffix(".part.mp4")
    r = subprocess.run([ffmpeg(), "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), *au, "-map", "0:v", *(["-map", "1:a", "-c:a", "aac", "-b:a", "256k"] if au else []), "-c:v", "copy", "-t", str(b["duration"]), "-movflags", "+faststart", "-metadata", f"title={b.get('title', '')}", str(part)], capture_output=True)
    if r.returncode:
        raise MusicError("合併影片失敗：" + r.stderr.decode("utf-8", "ignore")[-300:])
    os.replace(part, out)
    return out


def still(b, i, p):
    a, sf = _surface()
    s = b["shots"][i]
    Shot(b, s).frame(sf.getCanvas(), s["t0"] + (s["t1"] - s["t0"]) * p)
    return sf.makeImageSnapshot()


def sheet(fn, out, cols=4, only=None, at=.5, tw=640):
    b = load_board(fn)
    ids = [i for i, s in enumerate(b["shots"]) if only is None or s["id"] in only]
    th = tw * 9 // 16
    rows = -(-len(ids) // cols)
    sf = skia.Surface(cols * tw, rows * (th + 34))
    c = sf.getCanvas(); c.clear(col("#101018"))
    f = skia.Font(fonts()["sans"], 22)
    for k, i in enumerate(ids):
        x, y = k % cols * tw, k // cols * (th + 34)
        s = b["shots"][i]
        c.drawImageRect(still(b, i, at), skia.Rect.MakeXYWH(x + 2, y + 32, tw - 4, th), skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear))
        c.drawString(f"{s['id']}  {s['t0']:.1f}s  {s['scene']}"[:44], x + 8, y + 24, f, fill("#ffffff"))
    sf.makeImageSnapshot().save(str(out), skia.kJPEG if str(out).endswith(("jpg", "jpeg")) else skia.kPNG)


def cast_sheet(fn, out):
    b = load_board(fn)
    rows = [(k, a) for k, d in b["cast"].items() for a in ("child", "adult") if a in d]
    sf = skia.Surface(1920, 60 + 520 * len(rows))
    c = sf.getCanvas(); c.clear(col("#dcd9e6"))
    f = skia.Font(fonts()["sans"], 34)
    for r, (k, a) in enumerate(rows):
        d, y = b["cast"][k], 60 + 520 * (r + 1) - 40
        c.drawString(f"{d.get('name', k)}（{'小時候' if a == 'child' else '長大後'}）", 40, y - 452, f, fill("#2a2438"))
        h = 320 if a == "child" else 405
        g = lambda x, po, fa, **q: figure(c, d, a, {**PBASE, **POSES[po]}, {**FBASE, **FACES[fa]}, .5, x, y, h, dict(shadow=.25), **q)
        g(180, "stand", "neutral"); g(400, "stand", "neutral", turn=.9, walk=.2); g(610, "stand", "neutral", view="back")
        for i, fa in enumerate(("smile", "scared", "sad", "creepy") if a == "child" or k != "x" else ()):
            x = 860 + i * 270
            c.save(); c.clipRect(skia.Rect(x - 125, y - 400, x + 125, y - 20)); c.drawRect(skia.Rect(x - 125, y - 400, x + 125, y - 20), fill("#c4bfd4"))
            H2 = 960 if a == "child" else 1330
            figure(c, d, a, {**PBASE, **POSES["stand"]}, {**FBASE, **FACES[fa]}, .5, x, y - 400 + H2 + 34, H2, dict(shadow=0)); c.restore()
    sf.makeImageSnapshot().save(str(out), skia.kPNG)


def script_md(fn, out):
    b = load_board(fn)
    L = [f"# {b.get('title', 'MV')} 腳本與分鏡", "", b.get("synopsis", ""), "", "## 角色", ""]
    L += [f"- **{d.get('name', k)}**：{d.get('note', '')}" for k, d in b["cast"].items()] + ["", "## 分鏡", "", "| 鏡號 | 時間 | 場景 | 畫面 | 鏡頭 | 歌詞 |", "|---|---|---|---|---|---|"]
    for s in b["shots"]:
        ly = "／".join(q["text"] for q in b["lyrics"] if s["t0"] <= q["start"] + .3 < s["t1"])
        L.append(f"| {s['id']} | {int(s['t0'] // 60)}:{s['t0'] % 60:04.1f} | {s['scene']} | {s.get('note', '')} | {s.get('cam_note', '')} | {ly} |")
    Path(out).write_text("\n".join(L) + "\n", "utf-8")


def align(audio, lyr, out, model="small", lang="zh"):
    """用語音辨識抓字的時間，再和正確歌詞對齊。辨識錯字沒關係，只拿時間。"""
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise MusicError("要自動對歌詞時間，請先安裝：pip install faster-whisper")
    import difflib
    lines = [x.strip() for x in Path(lyr).read_text("utf-8").splitlines() if x.strip() and not x.strip().startswith("[")]
    try:
        import opencc
        simp = opencc.OpenCC("t2s").convert
    except ImportError:
        simp = lambda q: q
    segs, _ = WhisperModel(model, device="auto", compute_type="int8").transcribe(load(audio, 16000, mono=True)[0].astype(np.float32), language=lang, word_timestamps=True, beam_size=5, condition_on_previous_text=False, initial_prompt=simp("，".join(lines[:4])))
    ch = []
    for sg in segs:
        for w in sg.words or []:
            q = [k for k in simp(w.word) if k.isalnum()]
            for i, k in enumerate(q):
                ch.append((k, w.start + (w.end - w.start) * i / len(q), w.start + (w.end - w.start) * (i + 1) / len(q)))
    ref = [(k, i) for i, l in enumerate(lines) for k in simp(l) if k.isalnum()]
    m = difflib.SequenceMatcher(None, [k for k, _ in ref], [k for k, *_ in ch], autojunk=False)
    hit = {a.a + j: ch[a.b + j] for a in m.get_matching_blocks() for j in range(a.size)}
    res = []
    for i, l in enumerate(lines):
        ix = [j for j, (_, q) in enumerate(ref) if q == i]
        got = [(j, hit[j]) for j in ix if j in hit]
        r = dict(n=i + 1, text=l, start=None, end=None, match=round(len(got) / max(1, len(ix)), 2))
        if got:
            per = .32
            r["start"], r["end"] = got[0][1][1] - per * (got[0][0] - ix[0]), got[-1][1][2] + per * (ix[-1] - got[-1][0])
        res.append(r)
    known = [i for i, r in enumerate(res) if r["start"] is not None]
    if not known:
        raise MusicError("這首歌辨識不到歌詞，請確認有人聲，或手動填歌詞時間")
    for i, r in enumerate(res):                                                        # 沒抓到的句子用前後句推算
        if r["start"] is None:
            a = max([k for k in known if k < i], default=None); z = min([k for k in known if k > i], default=None)
            s0 = res[a]["end"] if a is not None else max(0, res[z]["start"] - 4 * (z - i))
            s1 = res[z]["start"] if z is not None else s0 + 4 * (i - a)
            n = (z if z is not None else i + 1) - (a if a is not None else -1) - 1
            k = i - (a if a is not None else -1) - 1
            r["start"], r["end"] = s0 + (s1 - s0) * k / n, s0 + (s1 - s0) * (k + .9) / n
            r["guess"] = True
    for a, z in zip(res, res[1:]):
        a["end"] = min(max(a["end"], a["start"] + .6), max(z["start"] - .05, a["start"] + .3))
    for r in res:
        r["start"], r["end"] = round(max(0, r["start"]), 2), round(r["end"], 2)
    Path(out).write_text(json.dumps(res, ensure_ascii=False, indent=1), "utf-8")
    return res


def main():
    utf8()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices="check cast sheet script render align".split()); ap.add_argument("file"); ap.add_argument("lyrics", nargs="?")
    ap.add_argument("-o", "--out"); ap.add_argument("--shots"); ap.add_argument("--fps", type=int, default=24); ap.add_argument("--at", type=float, default=.5); ap.add_argument("--cols", type=int, default=4)
    ap.add_argument("--workers", type=int); ap.add_argument("--scale", type=float, default=1.0); ap.add_argument("--model", default="small"); ap.add_argument("--lang", default="zh")
    a = ap.parse_args()
    only = a.shots.split(",") if a.shots else None
    try:
        if a.cmd == "check":
            b = load_board(a.file); print(f"沒問題：{len(b['shots'])} 個鏡頭，{b['duration']} 秒")
        elif a.cmd == "cast":
            cast_sheet(a.file, a.out or "cast.png")
        elif a.cmd == "sheet":
            sheet(a.file, a.out or "sheet.jpg", a.cols, only, a.at)
        elif a.cmd == "script":
            script_md(a.file, a.out or "script.md")
        elif a.cmd == "render":
            print(render(a.file, a.out or "mv.mp4", a.fps, only, a.workers, a.scale))
        else:
            for r in align(a.file, a.lyrics, a.out or "lyrics.json", a.model, a.lang):
                print(f"{r['start']:7.2f} {r['end']:7.2f} {r['match']:.2f} {'(推算)' if r.get('guess') else ''} {r['text']}")
    except MusicError as e:
        sys.exit(f"錯誤：{e}")


if __name__ == "__main__":
    main()
