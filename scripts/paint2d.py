"""背景美術：用程式畫出動畫背景用的貼圖（壁畫、店內、唱片封面、窗戶、海報、店面）。全部是原創圖案，只需要 Pillow 和 numpy。"""
import math, random
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter


def hx(c):
    c = c.lstrip("#"); return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def grad(w, h, stops, horizontal=False):
    n = w if horizontal else h; x = np.linspace(0, 1, n); p = [s[0] for s in stops]; c = np.array([hx(s[1]) for s in stops], np.float32)
    a = np.stack([np.interp(x, p, c[:, i]) for i in range(3)], 1); a = np.broadcast_to(a[None] if horizontal else a[:, None], (h, w, 3))
    return Image.fromarray(a.astype(np.uint8).copy())


def noise(w, h, cell, seed=0, oct=3):
    r = np.random.default_rng(seed); o = np.zeros((h, w), np.float32); k = 1
    for i in range(oct):
        c = max(2, cell / 2 ** i); g = r.random((int(h / c) + 3, int(w / c) + 3)).astype(np.float32)
        o += k * np.asarray(Image.fromarray(g).resize((w, h), Image.BICUBIC)); k *= .5
    return (o - o.min()) / (o.max() - o.min() + 1e-9)


def glow(im, xy, r, c, k=1.0):
    """加亮一圈光"""
    x, y = xy; x0, y0, x1, y1 = (int(max(0, v)) for v in (x - r, y - r, x + r, y + r)); x1, y1 = min(im.width, x1), min(im.height, y1)
    if x1 <= x0 or y1 <= y0:
        return
    yy, xx = np.mgrid[y0:y1, x0:x1]; g = np.clip(1 - np.hypot(xx - x, yy - y) / r, 0, 1)[..., None] ** 2 * k
    a = np.asarray(im.crop((x0, y0, x1, y1)), np.float32); a = 255 - (255 - a) * (1 - g * np.array(hx(c), np.float32) / 255); im.paste(Image.fromarray(a.clip(0, 255).astype(np.uint8)), (x0, y0))


def weather(im, seed=0, k=.35, rust=None):
    """髒污、褪色、底部水漬"""
    w, h = im.size; a = np.asarray(im.convert("RGB"), np.float32); n = noise(w, h, w / 7, seed, 5); s = noise(w, h * 1, 14, seed + 1, 2); s = np.asarray(Image.fromarray((s * 255).astype(np.uint8)).resize((w, max(2, h // 40))).resize((w, h), Image.BICUBIC), np.float32) / 255
    y = np.linspace(0, 1, h)[:, None]; m = 1 - k * (.55 * n + .35 * s + .5 * np.clip(y - .8, 0, 1) * 5 * n); a *= m[..., None]
    if rust:
        q = np.clip((n - .66) * 5, 0, 1) * np.clip(y * 1.6 - .5, 0, 1); a = a * (1 - q[..., None] * .7) + np.array(hx(rust), np.float32) * q[..., None] * .7
    return Image.fromarray(a.clip(0, 255).astype(np.uint8))


def palm(d, x, y, s, c, lean=.12, seed=0):
    r = random.Random(seed); P = [(x + lean * s * (i / 20) ** 2, y - s * i / 20) for i in range(21)]
    for (a, b), (e, f), i in zip(P, P[1:], range(20)):
        d.line((a, b, e, f), fill=c, width=max(2, int(s * (.045 - .001 * i))))
    tx, ty = P[-1]
    for k in range(11):
        an = math.pi * (k / 10) * 1.25 - .4; L = s * r.uniform(.42, .56); Q = [(tx + math.cos(an) * L * t, ty - math.sin(an) * L * t * .75 + L * .62 * t * t) for t in [i / 14 for i in range(15)]]
        for i in range(1, 15):
            (a, b), (e, f) = Q[i - 1], Q[i]; dx, dy = e - a, f - b; n = math.hypot(dx, dy) + 1e-6; w = s * .11 * math.sin(math.pi * (i / 15) ** .7)
            for q in (-1, 1):
                d.polygon([(a, b), (e, f), (a + dx * .5 - dy / n * w * q, b + dy * .5 + dx / n * w * q + w * .5)], fill=c)


def skyline(d, w, y, hmax, c, win, r, n=14):
    x = -20
    while x < w + 20:
        bw = r.randint(int(w / n * .6), int(w / n * 1.5)); bh = r.uniform(.3, 1) * hmax; d.rectangle((x, y - bh, x + bw, y), fill=c)
        if r.random() < .3:
            d.line((x + bw / 2, y - bh, x + bw / 2, y - bh * 1.18), fill=c, width=max(2, int(w / 300)))
        g = max(5, w // 110)
        if win:
            for yy in np.arange(y - bh + g, y - g, g * 1.9):
                for xx in np.arange(x + g * .8, x + bw - g, g * 1.6):
                    if r.random() < .38:
                        d.rectangle((xx, yy, xx + g * .7, yy + g * .9), fill=win)
        x += bw + r.randint(-4, 8)


def mural(w=1500, h=1590):
    """鐵捲門壁畫：海邊夕陽和城市，City Pop 色"""
    r = random.Random(3); im = grad(w, h, [(0, "#2a1f6e"), (.22, "#7a2f9c"), (.42, "#f0508c"), (.58, "#ff9a5c"), (.66, "#ffd98a"), (.661, "#2b7fae"), (.8, "#1e4f92"), (1, "#141f56")]); d = ImageDraw.Draw(im); hz = int(h * .66); cx, cy, R = int(w * .56), int(h * .47), int(w * .27)
    S = grad(R * 2, R * 2, [(0, "#fff3a8"), (.5, "#ffc24e"), (1, "#ff4f8a")]); m = Image.new("L", S.size, 0); q = ImageDraw.Draw(m); q.ellipse((0, 0, R * 2 - 1, R * 2 - 1), fill=255)
    for i in range(6):
        y = int(R * 1.05 + i * R * .165); q.rectangle((0, y, R * 2, y + int(R * (.022 + .016 * i))), fill=0)
    glow(im, (cx, cy), R * 1.9, "#ff8a6a", .55); im.paste(S, (cx - R, cy - R), m); d = ImageDraw.Draw(im)
    for i in range(7):                                                                      # 雲
        x, y, s = r.uniform(-.1, .9) * w, r.uniform(.08, .5) * h, r.uniform(.16, .34) * w; c = ["#ff9ab0", "#c868b8", "#ffc0a0"][i % 3]
        for k in range(5):
            d.rounded_rectangle((x + k * s * .16, y + abs(k - 2) * s * .035, x + s * .55 + k * s * .1, y + s * .05 + abs(k - 2) * s * .035), s * .03, fill=c)
    skyline(d, w, hz, h * .17, "#3a1c62", "#ffd27a", r, 16); im.paste(grad(w, h - hz, [(0, "#ff9a78"), (.12, "#c85a9a"), (.4, "#3a58a8"), (1, "#151d58")]), (0, hz)); d = ImageDraw.Draw(im)
    for i in range(46):                                                                     # 水面反光
        y = hz + 6 + (i / 46) ** 1.5 * (h - hz); L = (R * .9) * (1 - i / 60) * r.uniform(.3, 1); x = cx + r.uniform(-.35, .35) * R; d.rounded_rectangle((x - L, y, x + L, y + 3 + i * .22), 3, fill=r.choice(["#ffd98a", "#ff8aa0", "#ffb070"]))
    palm(d, w * .10, h * 1.02, h * .74, "#1c1040", .22, 1); palm(d, w * .95, h * 1.02, h * .56, "#1c1040", -.25, 2)
    for i in range(3):
        d.line((0, h * (.93 + i * .022), w, h * (.93 + i * .022)), fill=["#ff5a9a", "#ffd24e", "#54e0ff"][i], width=int(h * .012))
    return weather(im, 5, .30, "#5a3428")


def album(seed, n=256):
    r = random.Random(seed * 7 + 1); P = [("#1d2b64", "#f8cdda", "#ff6a88", "#ffd86a"), ("#0f3443", "#34e89e", "#f4f1de", "#ff8c61"), ("#42275a", "#ff9a8b", "#ffe29a", "#4ad9e4"), ("#f6d365", "#fda085", "#2b4570", "#ffffff"), ("#141e30", "#4b79c1", "#ff5f8f", "#ffe8b0"), ("#e8e4dc", "#c8402a", "#20304a", "#e8b040")][r.randrange(6)]
    k = seed % 9; im = grad(n, n, [(0, P[0]), (1, P[1])]); d = ImageDraw.Draw(im); a, b = P[2], P[3]
    if k == 0:
        d.ellipse((n * .2, n * .18, n * .8, n * .78), fill=b); [d.rectangle((0, n * (.5 + i * .07), n, n * (.515 + i * .078)), fill=P[1]) for i in range(5)]
    elif k == 1:
        [d.polygon([(n * x, n * .85), (n * (x + .28), n * y), (n * (x + .56), n * .85)], fill=c) for x, y, c in ((-.1, .4, P[0]), (.3, .28, a), (.62, .5, b))]; d.rectangle((0, n * .85, n, n), fill=P[0])
    elif k == 2:
        d.ellipse((n * .55, n * .1, n * .85, n * .4), fill=b); skyline(d, n, n * .9, n * .5, P[0], b, r, 7); d.rectangle((0, n * .9, n, n), fill=a)
    elif k == 3:
        [d.line([(x, n * (.35 + i * .09) + math.sin(x / n * 7 + i * .7) * n * .06) for x in range(0, n + 8, 8)], fill=(a, b)[i % 2], width=int(n * .035)) for i in range(7)]
    elif k == 4:
        d.ellipse((n * .15, n * .15, n * .85, n * .85), fill=a); d.ellipse((n * .3, n * .3, n * .7, n * .7), fill=P[0]); d.ellipse((n * .44, n * .44, n * .56, n * .56), fill=b)
    elif k == 5:
        d.rectangle((0, n * .7, n, n), fill=P[0]); palm(d, n * .3, n * .95, n * .75, P[2], .2, seed); d.ellipse((n * .6, n * .2, n * .82, n * .42), fill=b)
    elif k == 6:
        d.rounded_rectangle((n * .12, n * .28, n * .88, n * .76), n * .05, fill=a); d.rectangle((n * .2, n * .35, n * .8, n * .52), fill=b); [d.ellipse((n * x - n * .07, n * .55, n * x + n * .07, n * .69), fill=P[0]) for x in (.34, .66)]
    elif k == 7:
        for i in range(8):
            t = i * math.pi / 4; x, y = n * (.5 + .22 * math.cos(t)), n * (.46 + .22 * math.sin(t)); d.ellipse((x - n * .13, y - n * .13, x + n * .13, y + n * .13), fill=(a, b)[i % 2])
        d.ellipse((n * .39, n * .35, n * .61, n * .57), fill=P[0])
    else:
        d.polygon([(n * .5, n * .45), (n * .05, n), (n * .95, n)], fill=P[0]); [d.line((n * .5, n * (.5 + i * .1), n * .5, n * (.55 + i * .1)), fill=b, width=int(n * .02)) for i in range(5)]; d.ellipse((n * .34, n * .14, n * .66, n * .46), fill=a)
    d.rectangle((0, 0, n - 1, n - 1), outline="#ffffff", width=max(2, n // 60)); return im


def shelf_goods(d, x0, x1, y, h, r, warm=True):
    x = x0
    while x < x1 - 8:
        w = r.randint(int(h * .16), int(h * .42)); k = r.random(); c = r.choice(["#6a2a1a", "#c87a2a", "#2a5a4a", "#e8d8b0", "#8a3a4a", "#f0b050", "#3a4a7a", "#b0402a"]); hh = h * r.uniform(.5, .95)
        if k < .45:                                                                         # 酒瓶
            d.rounded_rectangle((x, y - hh * .65, x + w * .8, y), w * .15, fill=c); d.rectangle((x + w * .28, y - hh, x + w * .52, y - hh * .6), fill=c); d.rectangle((x + w * .1, y - hh * .42, x + w * .7, y - hh * .18), fill="#f4e6c4")
        elif k < .7:
            d.rounded_rectangle((x, y - hh * .4, x + w, y), w * .2, fill=r.choice(["#f4ead8", "#e8c8a8", "#a8c8c0"]))
        else:
            d.rectangle((x, y - hh * .7, x + w * .5, y), fill=c); d.rectangle((x + w * .52, y - hh * .62, x + w, y), fill=r.choice(["#d8a040", "#486a8a", "#a84a4a"]))
        x += w + r.randint(2, 7)


def interior(w, h, seed=0, base="#6a3a1e"):
    """暖色店內：木牆、酒櫃、吊燈、吧檯"""
    r = random.Random(seed); t = hx(base); f = lambda k: "#%02x%02x%02x" % tuple(int(min(255, max(0, c * k))) for c in t); im = grad(w, h, [(0, f(.55)), (.5, f(1.15)), (1, f(.6))]); d = ImageDraw.Draw(im)
    for x in range(0, w, max(8, w // 26)):
        d.line((x, 0, x, h), fill=f(.62), width=2)
    for k in range(3):
        y = h * (.26 + k * .17); d.rectangle((w * .06, y, w * .94, y + h * .018), fill=f(.38)); d.rectangle((w * .06, y - h * .145, w * .94, y), fill=f(.72)); shelf_goods(d, int(w * .08), int(w * .92), y, h * .13, r)
    d.rectangle((0, h * .70, w, h), fill=f(.34)); d.rectangle((0, h * .68, w, h * .715), fill=f(1.5))
    for x in np.arange(w * .05, w, w * .13):
        d.rectangle((x, h * .74, x + w * .10, h * .97), outline=f(.6), width=3)
    for x in np.arange(w * .12, w, w * .19):                                               # 高腳椅
        d.rounded_rectangle((x, h * .80, x + w * .075, h * .825), 4, fill="#a8342a"); d.line((x + w * .037, h * .82, x + w * .037, h), fill="#1a1210", width=max(3, w // 200))
    for i, x in enumerate(np.arange(w * .14, w, w * .24)):                                 # 吊燈
        y = h * (.15 + .03 * (i % 2)); d.line((x, 0, x, y), fill="#1a1008", width=3); d.pieslice((x - w * .035, y - h * .035, x + w * .035, y + h * .055), 180, 360, fill="#c8502a"); d.ellipse((x - w * .014, y, x + w * .014, y + h * .035), fill="#fff4c8"); glow(im, (x, y + h * .02), w * .17, "#ffb050", .75); d = ImageDraw.Draw(im)
    return im.filter(ImageFilter.GaussianBlur(max(.5, w / 1400)))


WARM = [("#ffd9a0", "#e8984a"), ("#ffe6bc", "#f0b468"), ("#d4e6ff", "#7aa4e0"), ("#ffcfa8", "#d87a58"), ("#ffe2f0", "#d088b8"), ("#d8fff0", "#78c0b0")]


def window(seed, lit=True, w=300, h=400):
    """一扇有生活感的窗：窗簾、檯燈、盆栽、書架、晾衣服"""
    r = random.Random(seed * 13 + 5)
    if lit:
        a, b = WARM[seed % 6]; im = grad(w, h, [(0, b), (.45, a), (1, b)]); d = ImageDraw.Draw(im); k = seed % 5; dk = tuple(int(c * .42) for c in hx(b)); md = tuple(int(c * .72) for c in hx(b))
        if k == 0:
            for y in (h * .42, h * .68):
                d.rectangle((w * .16, y, w * .84, y + 6), fill=dk); x = w * .18
                while x < w * .8:
                    q = r.randint(8, 20); d.rectangle((x, y - r.uniform(.12, .2) * h, x + q, y), fill=r.choice([dk, md, "#a85a4a", "#5a7a9a"])); x += q + 2
        elif k == 1:
            d.line((w * .6, 0, w * .6, h * .22), fill=dk, width=4); d.polygon([(w * .46, h * .34), (w * .74, h * .34), (w * .66, h * .2), (w * .54, h * .2)], fill=md); glow(im, (w * .6, h * .4), w * .6, "#fff0c0", .8); d = ImageDraw.Draw(im)
        elif k == 2:
            for i in range(13):
                y = h * (.03 + i * .055); d.rectangle((0, y, w, y + h * .03), fill=md if i % 2 else dk)
        elif k == 3:
            d.rounded_rectangle((w * .34, h * .76, w * .62, h), 8, fill=dk)
            for i in range(16):
                t = r.uniform(.2, 2.95); L = r.uniform(.14, .34) * h; x, y = w * .48 + math.cos(t) * L * .8, h * .76 - math.sin(t) * L; d.line((w * .48, h * .78, x, y), fill="#2a4a34", width=4); d.ellipse((x - 14, y - 9, x + 14, y + 9), fill="#356a48")
        else:
            d.rectangle((w * .1, h * .62, w * .9, h), fill=md); d.rectangle((w * .3, h * .34, w * .7, h * .62), fill="#8ab8e8"); glow(im, (w * .5, h * .48), w * .5, "#a8d0ff", .6); d = ImageDraw.Draw(im)
        c = r.choice(["#f4e8d8", "#e8b8a8", "#a8b8d8", "#d8d0a8", "#c89ab0"]); s = r.uniform(.16, .30)
        for q in (0, 1):                                                                    # 兩邊的窗簾，有摺子
            for i in range(9):
                x = w * s * i / 9; e = tuple(int(v * (.62 + .38 * (.5 + .5 * math.cos(i * 1.7)))) for v in hx(c)); X = (x, x + w * s / 9 + 1) if q == 0 else (w - x - w * s / 9 - 1, w - x); d.rectangle((X[0], 0, X[1], h), fill=e)
    else:
        im = grad(w, h, [(0, "#3a3f78"), (.4, "#1c2248"), (1, "#10142e")]); d = ImageDraw.Draw(im)
        if seed % 2:
            [d.rectangle((w * .5 * q + w * (.02 + i * .05), 0, w * .5 * q + w * (.05 + i * .05), h), fill="#2c3058") for q in (0, 1) for i in range(4)]
        d.polygon([(w * .1, 0), (w * .42, 0), (w * .12, h), (-w * .2, h)], fill="#4a5290"); im = Image.blend(im, im.filter(ImageFilter.GaussianBlur(6)), .5); d = ImageDraw.Draw(im)
    f = "#20222e"; d.rectangle((0, 0, w - 1, h - 1), outline=f, width=10); d.rectangle((w / 2 - 5, 0, w / 2 + 5, h), fill=f)
    return im


def poster(kind, title, sub, font, w=640, h=905):
    """三張有圖的海報：空椅與聚光燈、尋人、深夜電台"""
    if kind == 0:
        im = grad(w, h, [(0, "#3a0f3c"), (.6, "#d8385a"), (1, "#ff8a5a")]); d = ImageDraw.Draw(im); b = Image.new("L", (w, h), 0); ImageDraw.Draw(b).polygon([(w * .72, -10), (w * .86, -10), (w * .82, h * .80), (w * .16, h * .80)], fill=150); im.paste(Image.new("RGB", (w, h), "#ffe8a8"), (0, 0), b.filter(ImageFilter.GaussianBlur(8))); d = ImageDraw.Draw(im)
        d.ellipse((w * .13, h * .745, w * .85, h * .85), fill="#ffd98a"); c = "#2a0c2c"
        for a in ((.38, .60, .38, .82), (.60, .60, .60, .82), (.34, .70, .34, .80), (.56, .72, .56, .80), (.38, .44, .38, .62), (.60, .44, .60, .62)):
            d.line([v * (w if i % 2 == 0 else h) for i, v in enumerate(a)], fill=c, width=12)
        d.polygon([(w * .33, h * .70), (w * .38, h * .62), (w * .61, h * .62), (w * .57, h * .70)], fill=c); d.rectangle((w * .37, h * .44, w * .61, h * .52), fill=c); fg = "#fff4e0"
    elif kind == 1:
        im = grad(w, h, [(0, "#ffd95a"), (1, "#f0a030")]); d = ImageDraw.Draw(im); [d.polygon([(w / 2, h * .54), (w / 2 + math.cos(i * math.pi / 9) * w, h * .54 + math.sin(i * math.pi / 9) * w), (w / 2 + math.cos(i * math.pi / 9 + .17) * w, h * .54 + math.sin(i * math.pi / 9 + .17) * w)], fill="#ffe88a") for i in range(18)]
        d.ellipse((w * .32, h * .33, w * .68, h * .585), fill="#20304a"); d.pieslice((w * .14, h * .58, w * .86, h * 1.0), 180, 360, fill="#20304a"); d.text((w / 2, h * .46), "?", font=font(int(w * .30)), fill="#ffd95a", anchor="mm"); d.rectangle((0, h * .80, w, h), fill="#20304a"); fg = "#20304a"
    else:
        im = grad(w, h, [(0, "#0e1a4a"), (.6, "#2a5aa8"), (1, "#58c0d8")]); d = ImageDraw.Draw(im); r = random.Random(5); [d.ellipse((x, y, x + 5, y + 5), fill="#ffffff") for x, y in ((r.uniform(0, w), r.uniform(0, h * .5)) for _ in range(50))]
        [d.arc((w * .5 - q, h * .40 - q, w * .5 + q, h * .40 + q), 200, 340, fill="#ffe08a", width=9) for q in (70, 125, 180, 235)]; [d.line((w * .5, h * .38, w * (.5 + s), h * .80), fill="#f4f8ff", width=10) for s in (-.16, .16)]; [d.line((w * (.5 - .16 * k), h * (.38 + .42 * k), w * (.5 + .16 * (k + .16)), h * (.38 + .42 * (k + .16))), fill="#f4f8ff", width=7) for k in (.2, .4, .6, .8)]; d.ellipse((w * .47, h * .355, w * .53, h * .40), fill="#ff5a6a"); fg = "#ffffff"
    f = font(int(w * .19)); d.text((w / 2, h * .155), title, font=f, fill=fg, anchor="mm"); s = int(w * .105); g = font(s)
    while g.getlength(sub) > w * .84:
        s -= 2; g = font(s)
    d.text((w / 2, h * .905), sub, font=g, fill="#ffffff" if kind else "#fff4e0", anchor="mm"); d.rectangle((14, 14, w - 15, h - 15), outline=fg, width=5); return weather(im, kind, .16)


def shopfront(seed, font, name, w=1500, h=540):
    """對街和側街的一樓店面"""
    r = random.Random(seed); k = seed % 4; fr = ["#3a1e12", "#1e2c3a", "#40202e", "#24382e"][k]; im = Image.new("RGB", (w, h), fr); d = ImageDraw.Draw(im); d.rectangle((0, 0, w, h * .17), fill=["#a83228", "#24507a", "#8a3a68", "#2a6a4a"][k]); d.text((w / 2, h * .085), name, font=font(int(h * .12)), fill="#ffe8b8", anchor="mm")
    n = 4
    for i in range(n):
        x0, x1 = int(w * (.02 + i * .245)), int(w * (.02 + i * .245 + .225)); q = interior(x1 - x0, int(h * .72), seed * 5 + i, ["#8a4a20", "#5a6a7a", "#8a4a5a", "#6a6a3a"][k]); im.paste(q, (x0, int(h * .21))); d = ImageDraw.Draw(im); d.rectangle((x0, h * .21, x1, h * .93), outline="#140c08", width=9); d.line(((x0 + x1) / 2, h * .21, (x0 + x1) / 2, h * .93), fill="#140c08", width=6)
    if k in (0, 2):                                                                         # 暖簾
        for i in range(5):
            x = w * (.275 + i * .045); d.polygon([(x, h * .21), (x + w * .042, h * .21), (x + w * .040, h * .47), (x + w * .003, h * .465)], fill=["#28407a", "#a83248"][k // 2])
        d.ellipse((w * .355, h * .27, w * .41, h * .42), outline="#f4ead8", width=6)
    for i in range(7 if k == 0 else 0):                                                     # 燈籠
        x = w * (.06 + i * .15); d.ellipse((x - 26, h * .19, x + 26, h * .33), fill="#ff5a3a"); d.rectangle((x - 14, h * .18, x + 14, h * .2), fill="#1a0a08"); glow(im, (x, h * .26), 110, "#ff7040", .7); d = ImageDraw.Draw(im)
    return im


def chalk(font, lines, w=420, h=640):
    im = weather(Image.new("RGB", (w, h), "#24332e"), 9, .3); d = ImageDraw.Draw(im); d.rectangle((0, 0, w - 1, h - 1), outline="#8a5a30", width=22); y = 80
    for i, t in enumerate(lines):
        d.text((w / 2, y), t, font=font(58 if i == 0 else 38), fill=["#ffe08a", "#f4f0e4", "#ffb0b8", "#b8e8f0", "#f4f0e4"][i % 5], anchor="mm"); y += 92 if i == 0 else 66
    d.arc((w * .32, h * .70, w * .60, h * .90), 0, 180, fill="#f4f0e4", width=6); d.line((w * .32, h * .80, w * .60, h * .80), fill="#f4f0e4", width=6); d.arc((w * .55, h * .78, w * .70, h * .87), 270, 90, fill="#f4f0e4", width=6); [d.arc((w * (.38 + i * .07), h * .70, w * (.42 + i * .07), h * .78), 90, 270, fill="#f4f0e4", width=4) for i in range(3)]
    return im
