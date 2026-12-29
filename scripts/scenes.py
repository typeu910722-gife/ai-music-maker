"""場景庫。每個場景回傳：圖層（深度越小離鏡頭越遠，移動越慢）、現場光線、預設特效。
要加新場景：照樣寫一個函式，加上 @scene，就能在分鏡裡用它的名字。世界座標是 1920x1080，地面約在 y=980。"""
import math
import os
import random
import skia
from people import col, fill, grad, line, mixc, path, candy, umbrella, P

SCENES = {}
X0, X1, Y0, Y1 = -480, 2400, -270, 1350                  # 圖層多畫一圈，鏡頭移動才不會露邊


def scene(f):
    SCENES[f.__name__] = f
    return f


def blur(s):
    return skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, s)


def glow(c, x, y, r, h, a=1.0):
    c.drawCircle(x, y, r, P(AntiAlias=True, BlendMode=skia.BlendMode.kScreen, Shader=skia.GradientShader.MakeRadial((x, y), r, [col(h, a), col(h, a * .35), col(h, 0)], [0, .35, 1])))


def box(c, x, y, w, h, p, r=0):
    c.drawRoundRect(skia.Rect.MakeXYWH(x, y, w, h), r, r, p)


def full(c, p):
    c.drawRect(skia.Rect(X0, Y0, X1, Y1), p)


def text(c, s, x, y, size, h, font, a=1.0, center=False):
    f = skia.Font(font, size)
    f.setEdging(skia.Font.Edging.kAntiAlias)
    if center:
        x -= f.measureText(s) / 2
    c.drawString(s, x, y, f, fill(h, a))


def cloud(c, x, y, s, h, a):
    for dx, dy, r in ((0, 0, 60), (70, -22, 80), (150, -6, 66), (215, 8, 44), (-55, 10, 42)):
        c.drawOval(skia.Rect.MakeXYWH(x + dx * s - r * s, y + dy * s - r * s * .55, r * 2 * s, r * 1.1 * s), fill(h, a))


def desk(c, x, y, s=1.0, wood="#b98352"):
    d = mixc(wood, "#1a0d18", .45)
    for k in (-125, 112):
        box(c, x + k * s, y, 13 * s, 165 * s, fill("#4d5566"))
    box(c, x - 135 * s, y - 2 * s, 270 * s, 60 * s, grad(y, y + 60 * s, d, mixc(d, "#000000", .3)), 4)
    c.drawPath(path((x - 150 * s, y + 6 * s), (x - 128 * s, y - 26 * s), (x + 128 * s, y - 26 * s), (x + 150 * s, y + 6 * s)), grad(y - 26 * s, y + 6 * s, mixc(wood, "#ffffff", .3), wood))
    box(c, x - 150 * s, y + 5 * s, 300 * s, 10 * s, fill(d))


# ------------------------------------------------------------------ 場景
@scene
def classroom(o, F):
    """黃昏教室。opt: night=True 夜晚、desks=False 不畫前排桌子、candy=True 桌上放糖果"""
    n = o.get("night")
    sky = ("#101a3a", "#2b2f63", "#4a3f77") if n else ("#ff8a5c", "#ffb871", "#ffe2a8")
    wall = "#3a3a5c" if n else "#e8b98c"

    def back(c):
        full(c, grad(0, 800, *sky))
        if not n:
            glow(c, 520, 420, 420, "#fff2c0", .95)
        r = random.Random(3)
        for i in range(4):
            cloud(c, -200 + i * 420, 190 + r.random() * 150, 1 + r.random() * .5, "#ffffff" if not n else "#8088c0", .28)
        for i in range(26):
            x = -480 + i * 95
            c.drawCircle(x, 760 - r.random() * 60, 70 + r.random() * 50, fill("#1c2040" if n else "#a8574f", .9))

    def room(c):
        p = path((X0, Y0), (X1, Y0), (X1, Y1), (X0, Y1))
        for k in range(3):
            x = -330 + k * 480
            p.addPath(path((x, 150), (x, 690), (x + 400, 690), (x + 400, 150)))
        p.setFillType(skia.PathFillType.kEvenOdd)
        c.drawPath(p, grad(0, 1100, mixc(wall, "#ffffff", .12), wall, mixc(wall, "#40203a", .55)))
        for k in range(3):
            x = -330 + k * 480
            for q in (skia.Rect(x, 150, x + 400, 690),):
                c.drawRect(q, line("#fff4e0" if not n else "#6a6e9c", 16))
            c.drawLine(x + 200, 150, x + 200, 690, line("#fff4e0" if not n else "#6a6e9c", 10)); c.drawLine(x, 330, x + 400, 330, line("#fff4e0" if not n else "#6a6e9c", 8))
            box(c, x - 24, 690, 448, 26, fill("#c98f62" if not n else "#4a4a70"))
        for k, w in ((-1, 90), (2, 90)):                                              # 窗簾
            x = -330 + (k + 1) * 480 - 90
            c.drawPath(path((x, 120), (x + 110, 120), (x + 60, 400, x + 95, 740), (x + 5, 740), (x + 30, 400, x, 120)), grad(120, 740, "#fff1d6" if not n else "#5a5f92", "#f2c79c" if not n else "#40446f"))
        box(c, 1190, 190, 900, 430, fill("#6b4630")); box(c, 1210, 210, 860, 390, grad(210, 600, "#2f5a4c", "#1f3f38"))
        text(c, o.get("board", "值日生"), 1880, 300, 44, "#e9f3e6", F["hand"], .75); box(c, 1210, 604, 860, 14, fill("#c98f62"))
        full_floor = path((X0, 800), (X1, 800), (X1, Y1), (X0, Y1))
        c.drawPath(full_floor, grad(800, 1300, "#b0714a" if not n else "#2b2a48", "#5a3036" if not n else "#17152c"))
        for i in range(-6, 18):
            c.drawLine(960 + (i - 6) * 130, 800, 960 + (i - 6) * 330, Y1, line("#000000", 3, .12))
        if not n:
            for k in range(3):
                x = 60 + k * 480
                c.drawPath(path((x, 850), (x + 330, 850), (x + 640, 1250), (x + 200, 1250)), P(Color=col("#ffdf9a", .35), AntiAlias=True, MaskFilter=blur(12)))

    def mid(c):
        for x in (330, 760, 1190, 1620, 2050):
            desk(c, x, 800, .82)

    def fore(c):
        if o.get("desks", True):
            for x in o.get("desk_at", (420,)):
                desk(c, x, 905, 1.25)
                if o.get("candy"):
                    candy(c, x + 20, 862, 30, rot=-14)
    beams = [] if n else [("beams", 1.0)]
    L = dict(tint="#6a74c8", amt=.55, rim="#a9b8ff", dir=-1, shadow=.35) if n else dict(tint="#ffd2ac", amt=.38, rim="#fff0b8", dir=-1, shadow=.3)
    return dict(layers=[(.25, back, 3), (.7, room, 0), (.85, mid, 0), ("actors",), (1.0, fore, 0)], light=L, fx=beams + [("dust", 1.0)], grade=("#ffb27a", .10) if not n else ("#4050b0", .16))


@scene
def corridor(o, F):
    """學校走廊，一點透視。opt: horror=True 變成惡夢版"""
    hz = o.get("horror")
    w1, w2, fl = ("#5a2030", "#2a0d1c", "#1a0810") if hz else ("#f3c79a", "#c8825e", "#a5664a")
    V = (960, 470)

    def back(c):
        full(c, fill(w1))
        for (a, b, cl) in (((X0, Y0), (X1, Y0), mixc(w1, "#ffffff", .15)), ((X0, Y1), (X1, Y1), fl)):
            c.drawPath(path(a, b, V), grad(a[1], V[1], cl, mixc(cl, w2, .6)))
        c.drawPath(path((X0, Y0), (X0, Y1), V), grad(0, 0, mixc(w1, w2, .35), w2, x0=X0, x1=960)); c.drawPath(path((X1, Y0), (X1, Y1), V), grad(0, 0, w1, w2, x0=X1, x1=960))
        def pt(x, y, k):
            return (V[0] + (x - V[0]) * k, V[1] + (y - V[1]) * k)
        ks = [1.15, .80, .55, .38, .26, .18]
        for a, b in zip(ks, ks[1:]):                                                   # 左邊窗戶、右邊教室門
            m, n_ = a * .96, b * 1.05
            q = path(pt(X0, 130, m), pt(X0, 130, n_), pt(X0, 700, n_), pt(X0, 700, m))
            c.drawPath(q, fill("#ff3a4a" if hz else "#ffe3a0")); c.drawPath(q, line("#2a0d1c" if hz else "#fff6e2", 12 * a))
            q = path(pt(X1, 60, m), pt(X1, 60, n_), pt(X1, 1050, n_), pt(X1, 1050, m))
            c.drawPath(q, fill(mixc(w2, "#000000", .25))); c.drawPath(q, line(mixc(w2, "#000000", .5), 8 * a))
            c.drawPath(path(pt(X0, 1130, m), pt(X0, 1130, n_), pt(900, 1130, n_), pt(700, 1130, m)), P(Color=col("#ff5560" if hz else "#fff0b8", .32), AntiAlias=True, MaskFilter=blur(8 * a)))
            c.drawPath(path(pt(760, -200, m), pt(1160, -200, m), pt(1160, -200, n_), pt(760, -200, n_)), fill("#ffffff", .25 if not hz else .06))
        e = [pt(X0, Y0, .18), pt(X1, Y0, .18), pt(X1, Y1, .18), pt(X0, Y1, .18)]
        c.drawPath(path(*e), fill("#0a0308" if hz else "#ffe9b8"))
        glow(c, *V, 420, "#ff2a40" if hz else "#fff2c4", .55 if hz else .9)
    L = dict(tint="#c04058", amt=.7, rim="#ff5a6a", dir=1, dark=.5, shadow=.5) if hz else dict(tint="#ffd8b0", amt=.35, rim="#fff0c0", dir=-1, shadow=.3)
    return dict(layers=[(.8, back, 0), ("actors",)], light=L, fx=[("dust", .7)], grade=("#ff2030", .14) if hz else ("#ffb27a", .08))


@scene
def road(o, F):
    """放學的路。"""
    def sky(c):
        full(c, grad(-100, 800, "#5b3f86", "#e0657a", "#ffae6b", "#ffe0a0"))
        glow(c, 1320, 640, 520, "#fff0b0", 1); c.drawCircle(1320, 640, 92, fill("#fff6d8"))
        for i, (x, y, s) in enumerate(((100, 220, 1.5), (760, 130, 1.1), (1500, 260, 1.7), (2000, 120, 1.2))):
            cloud(c, x, y, s, "#ff9e8a" if i % 2 else "#ffd0a0", .45)

    def far(c):
        r = random.Random(5)
        x = X0
        while x < X1:
            w, h = 110 + r.random() * 150, 130 + r.random() * 190
            box(c, x, 830 - h, w, h + 60, fill("#7a3f63")); c.drawPath(path((x - 14, 830 - h), (x + w / 2, 830 - h - 50), (x + w + 14, 830 - h)), fill("#5f2f55"))
            for k in range(int(w // 50)):
                box(c, x + 16 + k * 48, 860 - h, 24, 28, fill("#ffd890", .9 if r.random() < .5 else .15))
            x += w + 14

    def mid(c):
        for x in (-250, 470, 1190, 1910):
            box(c, x, 180, 16, 720, fill("#3a2140")); box(c, x - 80, 230, 176, 10, fill("#3a2140")); box(c, x - 60, 270, 136, 8, fill("#3a2140"))
            for dy in (232, 272):
                c.drawPath(path((x - 70, dy), (x + 290, dy + 90, x + 650, dy), close=False), line("#3a2140", 3))
        box(c, X0, 770, X1 - X0, 130, grad(770, 900, "#c98a78", "#8a4f5e")); box(c, X0, 758, X1 - X0, 16, fill("#e8b49a"))
        for i in range(48):
            c.drawLine(X0 + i * 62, 774, X0 + i * 62, 898, line("#5f2f48", 3, .35))
        box(c, X0, 896, X1 - X0, 460, grad(896, 1300, "#7a4a5c", "#3a2140")); box(c, X0, 896, X1 - X0, 10, fill("#ffc890", .7))
        for i in range(10):
            c.drawPath(path((X0 + i * 330, 1080), (X0 + i * 330 + 170, 1080), (X0 + i * 330 + 150, 1100), (X0 + i * 330 - 20, 1100)), fill("#ffe6c0", .5))
    return dict(layers=[(.1, sky, 0), (.4, far, 2), (.9, mid, 0), ("actors",)], light=dict(tint="#ffc0a0", amt=.45, rim="#fff0b0", dir=1, shadow=.4, w=.05), fx=[("dust", .6)], grade=("#ff9a70", .08))


def _neon(c, x, y, s, words, h, font, vert=True):
    n = len(words)
    w, H = (90 * s, (n * 84 + 40) * s) if vert else ((n * 84 + 40) * s, 100 * s)
    glow(c, x + w / 2, y + H / 2, max(w, H) * 1.1, h, .55)
    box(c, x, y, w, H, fill("#140c1e"), 8); c.drawRoundRect(skia.Rect.MakeXYWH(x, y, w, H), 8, 8, line(h, 5 * s))
    for i, ch in enumerate(words):
        px, py = (x + w / 2, y + (92 + i * 84) * s) if vert else (x + (62 + i * 84) * s, y + 74 * s)
        f = skia.Font(font, 66 * s); q = px - f.measureText(ch) / 2
        c.drawString(ch, q, py, f, P(Color=col(h), AntiAlias=True, MaskFilter=blur(9 * s))); c.drawString(ch, q, py, f, fill(mixc(h, "#ffffff", .65)))


@scene
def city(o, F):
    """雨夜街頭。opt: signs=[直式招牌文字...]"""
    signs = o.get("signs", ["旅社", "深夜食堂", "寂寞", "二樓"])

    def sky(c):
        full(c, grad(-100, 900, "#0a0d24", "#1a1f4a", "#4a2a5c"))
        r = random.Random(9)
        for i in range(34):
            x, w, h = X0 + i * 88, 70 + r.random() * 60, 260 + r.random() * 420
            box(c, x, 900 - h, w, h, fill(mixc("#141838", "#2a2450", r.random())))
            for a in range(int(w // 22)):
                for b in range(int(h // 30)):
                    if r.random() < .34:
                        box(c, x + 8 + a * 21, 900 - h + 14 + b * 29, 10, 14, fill(r.choice(["#ffd890", "#9ec8ff", "#ff9ab0"]), .35 + r.random() * .5))

    def shops(c):
        r = random.Random(4)
        x, i = X0, 0
        while x < X1:
            w = 330 + r.random() * 120
            box(c, x, -200, w, 1130, grad(-200, 930, "#1a1836", "#241a3a"))
            for a in range(4):
                for b in range(3):
                    lit = r.random() < .35
                    box(c, x + 34 + a * (w - 60) / 4, -20 + b * 190, (w - 60) / 4 - 24, 120, fill("#ffcf8a" if lit else "#0e1026", .85 if lit else .9), 3)
            lite = r.choice(["#ffb860", "#7ad8ff", "#ff7a9a"])
            box(c, x + 20, 620, w - 40, 300, grad(620, 920, mixc(lite, "#ffffff", .3), lite, mixc(lite, "#20102a", .6), a=[.9, .75, .8])); box(c, x + 10, 590, w - 20, 44, fill(mixc(lite, "#20102a", .55)))
            for k in range(5):
                c.drawLine(x + 20 + k * (w - 40) / 4, 634, x + 20 + k * (w - 40) / 4, 920, line("#14102a", 7))
            _neon(c, x + w - 60, 120 + (i % 2) * 90, .95, signs[i % len(signs)], ["#ff3f6e", "#3fd0ff", "#ffb03f", "#b06cff"][i % 4], F["sans"])
            x += w; i += 1

    def ground(c):
        box(c, X0, 915, X1 - X0, 460, grad(915, 1330, "#2c2850", "#0d0b1e"))
        r = random.Random(8)
        for i in range(60):
            h = r.choice(["#ff3f6e", "#3fd0ff", "#ffb03f", "#b06cff", "#ffd890"])
            x, y, w = X0 + r.random() * (X1 - X0), 930 + r.random() * 330, 14 + r.random() * 40
            c.drawOval(skia.Rect.MakeXYWH(x, y, w, 60 + r.random() * 150), P(Color=col(h, .20), AntiAlias=True, MaskFilter=blur(11), BlendMode=skia.BlendMode.kScreen))
    def drop(c):                                                                       # 掉在地上的傘
        if o.get("umbrella"):
            c.drawOval(skia.Rect(720, 985, 1290, 1050), P(Color=col("#000000", .55), AntiAlias=True, MaskFilter=blur(12)))
            c.save(); c.translate(1230, 1010); c.rotate(-68); c.scale(185, 185); umbrella(c, 0, 0, 1.0, o["umbrella"])
            c.drawLine(0, .55, 0, -2.2, line("#1a1620", .04)); c.drawPath(path((0, .55), (.02, .78, .2, .66), close=False), line("#1a1620", .05)); c.restore()
    return dict(layers=[(.2, sky, 2), (.72, shops, 1.5), (.92, ground, 0), (1.0, drop, 0), ("actors",)], light=dict(tint="#8a8ce0", amt=.62, rim="#ff6f9a", dir=1, dark=.35, shadow=.6), fx=[("rain", 1.0)], grade=("#4050d0", .10))


def _bed(c, x, y, w):
    """床的正面：y 是床墊頂端。床底下留一道黑縫。"""
    box(c, x - 26, y - 250, 40, 470, grad(y - 250, y + 220, "#6b4a52", "#2e1f2c"), 10)
    box(c, x + w - 14, y - 90, 34, 310, grad(y - 90, y + 220, "#6b4a52", "#2e1f2c"), 10)
    box(c, x, y + 130, w, 92, fill("#020105"))                                          # 床底
    box(c, x, y + 78, w, 56, fill("#4a323e"))
    box(c, x, y, w, 84, grad(y, y + 84, "#cfd3ea", "#8b90b8"), 18)
    c.drawPath(path((x + 210, y - 26), (x + w * .6, y - 58, x + w + 4, y - 20), (x + w + 10, y + 104), (x + w * .8, y + 84, x + w * .6, y + 112), (x + w * .42, y + 92, x + 200, y + 116)), grad(y - 40, y + 116, "#a8354c", "#6d1a30", "#3f0e20"))
    c.drawPath(path((x + 210, y - 26), (x + w * .4, y + 20, x + 340, y + 100), close=False), line("#2c0a18", 5, .5))
    c.drawPath(path((x + 14, y + 6), (x + 6, y - 66, x + 40, y - 62), (x + 130, y - 80, x + 196, y - 54), (x + 214, y - 10, x + 190, y + 10)), grad(y - 70, y + 10, "#f0f2ff", "#aab0d4"))


@scene
def bedroom(o, F):
    """她的房間。opt: lamp=True 檯燈亮、photos=數量 牆上照片"""
    lamp = o.get("lamp", False)

    def wall(c):
        full(c, grad(-200, 1000, "#1b1c40", "#272450", "#1c1838"))
        for i in range(30):
            box(c, X0 + i * 100, Y0, 3, 1150, fill("#3a3670", .35))
        c.save(); c.clipRect(skia.Rect(250, 130, 690, 620))
        box(c, 250, 130, 440, 490, grad(130, 620, "#101a44", "#3a3a80", "#7a4a86"))
        r = random.Random(2)
        for i in range(9):
            h = 100 + r.random() * 220
            box(c, 250 + i * 50, 620 - h, 46, h, fill("#0e1233"))
            for k in range(5):
                if r.random() < .6:
                    box(c, 260 + i * 50 + 18 * (k % 2), 634 - h + k * 24, 8, 10, fill("#ffd890", .8))
        c.restore()
        c.drawRect(skia.Rect(250, 130, 690, 620), line("#5a5488", 16)); c.drawLine(470, 130, 470, 620, line("#5a5488", 9)); c.drawLine(250, 370, 690, 370, line("#5a5488", 9))
        r = random.Random(12)
        n = o.get("photos", 14)
        for i in range(n):                                                             # 牆上全是他的照片
            x, y = 880 + (i % 7) * 128 + r.random() * 22, 110 + (i // 7) * 150 + r.random() * 24
            c.save(); c.translate(x, y); c.rotate(r.random() * 16 - 8)
            box(c, 0, 0, 98, 116, fill("#d8d6e8")); box(c, 8, 8, 82, 78, grad(8, 86, "#7a94b8", "#4a5a86"))
            c.drawCircle(49, 46, 17, fill("#d9b49a")); c.drawPath(path((30, 44), (30, 20, 49, 20), (68, 20, 68, 44), (58, 34), (40, 34)), fill("#5a3825")); c.drawPath(path((22, 86), (24, 64, 49, 64), (74, 64, 76, 86)), fill("#2b7f86"))
            c.drawCircle(49, 2, 5, fill("#d3203a")); c.restore()
        if n:
            c.drawPath(path((880, 150), (1250, 210, 1780, 130), close=False), line("#d3203a", 3, .8)); c.drawPath(path((930, 300), (1350, 250, 1790, 320), close=False), line("#d3203a", 3, .7))
        c.drawPath(path((X0, 900), (X1, 900), (X1, Y1), (X0, Y1)), grad(900, 1300, "#2c2448", "#100c20"))
        box(c, X0, 884, X1 - X0, 18, fill("#3f3968"))
        c.drawPath(path((330, 930), (640, 930), (900, 1260), (420, 1260)), P(Color=col("#8a90ff", .22), AntiAlias=True, MaskFilter=blur(16)))

    def furn(c):
        _bed(c, 900, 730, 900)
        box(c, 730, 770, 140, 170, grad(770, 940, "#5a3f50", "#2a1c2c"), 6); box(c, 745, 800, 110, 50, line("#1c1220", 4)); c.drawCircle(800, 826, 6, fill("#c9a15a"))
        box(c, 794, 700, 12, 70, fill("#8a7a9a")); c.drawPath(path((754, 712), (776, 640), (824, 640), (846, 712)), fill("#ffdf9a" if lamp else "#4a4468"))
        if lamp:
            glow(c, 800, 690, 430, "#ffb45a", .75)
    L = dict(tint="#c08a90" if lamp else "#7078d0", amt=.55, rim="#ffb870" if lamp else "#8fb0ff", dir=-1, dark=.45, shadow=.5)
    return dict(layers=[(.75, wall, 0), (.95, furn, 0), ("actors",)], light=L, fx=[("dust", .4)], grade=("#4048c0", .10))


@scene
def underbed(o, F):
    """床底下的特寫。只看得到黑暗、他的眼鏡、一顆糖，還有一支一直亮起來的手機。"""
    def d(c):
        full(c, fill("#030208"))
        c.drawPath(path((X0, 760), (X1, 760), (X1, Y1), (X0, Y1)), grad(760, 1300, "#0a0818", "#2c2448"))
        c.drawPath(path((X0, Y0), (X1, Y0), (X1, 250), (X0, 250)), grad(-200, 250, "#6d1a30", "#3f0e20", "#16060e"))
        for i in range(36):
            x = X0 + i * 82
            c.drawPath(path((x, 236), (x + 41, 330, x + 82, 236)), grad(236, 300, "#2a0915", "#0c0308"))

    def things(c):
        c.save(); c.translate(800, 850); c.rotate(-7)
        for k in (-1, 1):
            c.drawRoundRect(skia.Rect.MakeXYWH(k * 78 - 62, -52, 124, 100), 40, 40, fill("#a8c0ff", .10)); c.drawRoundRect(skia.Rect.MakeXYWH(k * 78 - 62, -52, 124, 100), 40, 40, line("#5a6a94", 8))
        c.drawPath(path((-16, -14), (0, -28, 16, -14), close=False), line("#5a6a94", 8)); c.drawLine(140, -22, 260, -50, line("#3f4a6c", 7)); c.drawLine(-140, -22, -230, -64, line("#3f4a6c", 7))
        c.drawPath(path((44, -30), (74, -36), (52, 20), (36, 20)), fill("#ffffff", .35)); c.drawLine(-110, 30, -64, -36, line("#ffffff", 4, .6)); c.restore()
        candy(c, 1090, 905, 34, rot=22)
    return dict(layers=[(.8, d, 0), (1.0, things, 0), ("actors",)], light=dict(tint="#4048a0", amt=.8, dark=.7), fx=[("dust", .5)], grade=("#2030a0", .10))


@scene
def door(o, F):
    """他家門口。opt: open=[0,1] 門打開的程度（會動）"""
    def d(c):
        full(c, grad(-100, 1000, "#2a2c40", "#3a3a52", "#26263a"))
        box(c, X0, 560, X1 - X0, 400, grad(560, 960, "#2f4a4c", "#1f3036")); box(c, X0, 552, X1 - X0, 12, fill("#567072"))
        c.drawPath(path((X0, 950), (X1, 950), (X1, Y1), (X0, Y1)), grad(950, 1300, "#3a3a4c", "#14141f"))
        box(c, 700, 150, 520, 806, fill("#1c1a28"), 4)
        box(c, 1290, 470, 60, 90, fill("#d8d6d0"), 8); c.drawCircle(1320, 505, 14, fill("#8a8a92"))
        text(c, "4F-2", 1255, 330, 54, "#c8c4d8", F["sans"], .7)
        c.drawOval(skia.Rect.MakeXYWH(820, 60, 280, 34), fill("#dfe8ff", .9)); glow(c, 960, 80, 640, "#a8b8f0", .55)
        for i, x in enumerate((210, 400, 1600, 1760)):
            box(c, x, 700 + 30 * (i % 2), 130, 250, grad(700, 950, "#4a4258", "#2a2436"), 6)

    def dyn(c, t, p, v):
        k = v("open", 0)
        if k > .01:
            box(c, 720, 170, 480, 780, grad(170, 950, "#ffe2a0", "#ffb860")); box(c, 720, 170, 480 * 1.0, 780, fill("#5a3a20", .25))
        return k

    def leaf(c, t, p, v):
        k = v("open", 0)
        w = 480 * (1 - .82 * k)
        c.drawPath(path((720, 170), (720 + w, 170 - 46 * k), (720 + w, 950 + 70 * k), (720, 950)), grad(0, 0, "#6a3a34", "#8a4e42", x0=720, x1=720 + w))
        for y0, y1 in ((230, 500), (560, 880)):
            c.drawPath(path((720 + w * .16, y0), (720 + w * .84, y0 - 30 * k), (720 + w * .84, y1 + 30 * k), (720 + w * .16, y1)), line("#4a2424", 8))
        c.drawCircle(720 + w * .92, 560 + 6 * k, 15, fill("#e0c070"))
        if k > .02:
            c.drawPath(path((720 + w, 950), (1200, 950), (1200 + 420 * k, 1330), (720 + w - 60, 1330)), P(AntiAlias=True, MaskFilter=blur(14), Shader=skia.GradientShader.MakeLinear([(0, 950), (0, 1330)], [col("#ffd890", .7), col("#ffd890", 0)])))
    return dict(layers=[(.95, d, 0), ("dyn", .95, dyn), ("behind",), ("dyn", .95, leaf), ("actors",)], light=dict(tint="#8088b8", amt=.6, rim="#ffd890", dir=1, dark=.5, shadow=.6), fx=[], grade=("#4050a0", .10))


@scene
def windows(o, F):
    """公寓外牆，燈一盞一盞熄滅。opt: off=[0,1] 熄燈進度"""
    r = random.Random(21)
    cells = [(a, b, r.random(), r.choice(["#ffd890", "#ffc070", "#ffe8b8", "#bcd8ff"]), r.random()) for a in range(9) for b in range(6)]
    him = (4, 2)

    def sky(c):
        full(c, grad(-100, 1000, "#070a1e", "#141a40", "#30204c")); c.drawCircle(1700, 150, 70, fill("#e8ecff")); glow(c, 1700, 150, 330, "#a8b8ff", .6)

    def wall(c):
        box(c, 130, -260, 1660, 1700, grad(-200, 1300, "#262448", "#14122a"))
        for b in range(8):
            box(c, 100, -40 + b * 190, 1720, 16, fill("#3a3668"))

    def dyn(c, t, p, v):
        k = v("off", 0)
        for a, b, q, h, z in cells:
            x, y = 190 + a * 178, -10 + b * 190
            mine = (a, b) == him
            on = (k < .97) if mine else q * .93 >= k and z > .12
            if on:
                glow(c, x + 60, y + 65, 130, h, .35)
            box(c, x, y, 122, 130, fill(h if on else "#0b0c20"), 3)
            if on and z > .55:
                c.drawPath(path((x, y), (x + 30, y), (x + 18, y + 65, x + 34, y + 130), (x, y + 130)), fill("#c07a50", .55))
            if mine and on:
                c.drawCircle(x + 62, y + 66, 19, fill("#2a1a20")); c.drawPath(path((x + 26, y + 130), (x + 30, y + 88, x + 62, y + 88), (x + 94, y + 88, x + 98, y + 130)), fill("#2a1a20"))
            c.drawRect(skia.Rect.MakeXYWH(x, y, 122, 130), line("#4a4678", 7)); c.drawLine(x + 61, y, x + 61, y + 130, line("#4a4678", 5))
    return dict(layers=[(.2, sky, 0), (.9, wall, 0), ("dyn", .9, dyn), ("actors",)], light=dict(tint="#5058a0", amt=.75, rim="#ff4a66", dir=-1, dark=.6, shadow=.5), fx=[("rain", .8)], grade=("#3040b0", .12))


@scene
def phone(o, F):
    """手機聊天畫面。opt: dark 深色介面, bg 背後的模糊圖片檔, h 手機高度, y 手機位置, title 對話名稱, msgs=[[時間比例, 'me'或'you', 文字]...], typing=[[起,訖,文字,是否刪掉]...]"""
    def bg(c):
        full(c, grad(-100, 1100, "#0a0c22", "#191a3e", "#0a0a1c"))
        im = skia.Image.open(o["bg"]) if o.get("bg") and os.path.exists(o["bg"]) else None
        if im:                                                                              # 用她那一格畫面當背景，手機才像拿在她手上
            c.saveLayer(None, P(ImageFilter=skia.ImageFilters.Blur(16, 16, skia.TileMode.kClamp))); c.drawImageRect(im, skia.Rect.MakeXYWH(-160, -90, 2240, 1260), skia.SamplingOptions(skia.FilterMode.kLinear)); c.restore()
            c.drawRect(skia.Rect(-600, -400, 2600, 1500), fill("#05030c", .45)); glow(c, 960, 520, 800, "#8090ff", .22)
        else:
            glow(c, 960, 520, 900, "#4a60d0", .5)
    dk = o.get("dark")
    C = dict(a="#17131f", b="#0d0b14", head="#1f1a2a", ln="#332c42", tx="#f2eef8", you="#2c2638", inp="#241f30") if dk else dict(a="#eef1fa", b="#dfe4f4", head="#ffffff", ln="#c8cfe4", tx="#20243c", you="#ffffff", inp="#ffffff")

    def dyn(c, t, p, v):
        x, y, w, h = 610, o.get("y", -60), 700, o.get("h", 1230)
        box(c, x - 18, y - 18, w + 36, h + 36, fill("#05050c"), 76); box(c, x, y, w, h, grad(y, y + h, C["a"], C["b"]), 60)
        c.save(); c.clipRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(x, y, w, h), 60, 60), True)
        box(c, x, y, w, 210, fill(C["head"])); c.drawLine(x, y + 210, x + w, y + 210, line(C["ln"], 2))
        av = o.get("avatar", "#2b7f86")
        c.drawCircle(x + 96, y + 142, 40, fill(av)); c.drawCircle(x + 96, y + 132, 15, fill("#ffffff", .9)); c.drawPath(path((x + 70, y + 172), (x + 72, y + 150, x + 96, y + 150), (x + 120, y + 150, x + 122, y + 172)), fill("#ffffff", .9))
        text(c, o.get("title", "對方"), x + 156, y + 156, 42, C["tx"], F["sans"])
        yy, f = y + 262, skia.Font(F["sans"], 38)
        for at, who, s in o.get("msgs", []):
            if p < at:
                continue
            k = min(1, (p - at) * 14)
            rows = s.split("\n")
            bw, bh = max(f.measureText(q) for q in rows) + 64, 58 * len(rows) + 34
            bx = x + w - bw - 34 if who == "me" else x + 34
            c.save(); c.translate(0, 26 * (1 - k))
            box(c, bx, yy, bw, bh, fill("#c22440" if who == "me" else C["you"], k), 34)
            for i, q in enumerate(rows):
                c.drawString(q, bx + 32, yy + 62 + i * 58, f, fill("#ffffff" if who == "me" else C["tx"], k))
            if who == "me" and o.get("read") and p > at + .12:
                text(c, "已讀", bx - 82, yy + bh - 12, 28, "#7a84a4", F["sans"])
            c.restore(); yy += bh + 26
        box(c, x + 34, y + h - 210, w - 68, 92, fill(C["inp"]), 46)
        for a, b, s, dele in o.get("typing", []):
            if a <= p < b:
                q = (p - a) / (b - a)
                n = len(s) if dele is False else None
                m = int(n * min(1, q * 1.3)) if n is not None else int(len(s) * (min(1, q * 2.6) if q < .6 else max(0, 1 - (q - .6) * 2.6)))
                c.drawString(s[:m], x + 74, y + h - 150, f, fill(C["tx"]))
                if int(t * 2.6) % 2 == 0:
                    X = x + 78 + f.measureText(s[:m]); c.drawLine(X, y + h - 186, X, y + h - 142, line("#c22440", 4))
        c.drawCircle(x + w - 84, y + h - 164, 34, fill("#c22440")); c.drawPath(path((x + w - 96, y + h - 180), (x + w - 68, y + h - 164), (x + w - 96, y + h - 148)), fill("#ffffff"))
        c.restore()
        c.drawPath(path((x + 20, y), (x + 300, y), (x + 60, y + h), (x + 20, y + h)), fill("#ffffff", .05))
    return dict(layers=[(.3, bg, 0), ("dyn", 1.0, dyn), ("actors",)], light={}, fx=[], grade=("#4050d0", .05))


@scene
def drawer(o, F):
    """抽屜裡的糖果越來越多。opt: n=[1,14]"""
    r = random.Random(6)
    spots = [(700 + (i % 5) * 128 + r.random() * 50, 640 + (i // 5) * 105 + r.random() * 34, r.random() * 360) for i in range(20)]

    def d(c):
        full(c, grad(-200, 1300, "#d99a62", "#a8683f"))
        for i in range(24):
            c.drawPath(path((X0, -200 + i * 66), (900, -230 + i * 66 + 40 * math.sin(i), X1, -200 + i * 66), close=False), line("#7a4526", 3, .3))
        box(c, 540, 500, 840, 560, fill("#4a2618"), 10); box(c, 572, 530, 776, 500, grad(530, 1030, "#2c140e", "#6a3a22"), 6); box(c, 510, 1010, 900, 120, grad(1010, 1130, "#c98a55", "#8a5232"), 10); c.drawCircle(960, 1068, 22, fill("#e8d0a0"))
        c.save(); c.translate(840, 760); c.rotate(-6); box(c, -230, -170, 300, 380, fill("#e8ecf8"), 4); text(c, "聯絡簿", -170, -90, 54, "#2b3a6b", F["hand"]); c.restore()

    def dyn(c, t, p, v):
        n = v("n", 1)
        for i, (x, y, a) in enumerate(spots):
            if i < n:
                k = min(1, n - i)
                candy(c, x, y - (1 - k) * 260, 40, rot=a + (1 - k) * 200)
    return dict(layers=[(.95, d, 0), ("dyn", 1.0, dyn), ("actors",)], light=dict(tint="#ffd0a8", amt=.3, rim="#ffe8b0"), fx=[("beams", .8), ("dust", .6)], grade=("#ff9a60", .08))


@scene
def void(o, F):
    """抽象空間，適合副歌。opt: color=red/white/black/blue"""
    a, b, k = {"red": ("#c3142f", "#2a0210", "#ff5a6c"), "white": ("#ffffff", "#c8c4d8", "#ffffff"), "black": ("#1a1430", "#030208", "#4a4a90"), "blue": ("#3a4ab0", "#070a24", "#8aa8ff")}[o.get("color", "red")]

    def bg(c):
        full(c, P(Shader=skia.GradientShader.MakeRadial((960, 500), 1300, [col(a), col(mixc(a, b, .55)), col(b)], [0, .45, 1])))

    def dyn(c, t, p, v):
        for i in range(9):                                                             # 一圈一圈往外擴的漣漪
            q = ((t * .16 + i / 9) % 1)
            c.drawCircle(960, 520, 60 + q * 1250, line(k, 3 + 10 * q, .28 * (1 - q)))
    fx = {"red": [("candy", 1.0)], "white": [("petals", 1.0)], "black": [("ash", 1.0)], "blue": [("ash", .8)]}[o.get("color", "red")]
    L = {"red": dict(tint="#e08088", amt=.55, rim="#ff8a96", dir=1, dark=.55), "white": dict(tint="#e8e4f4", amt=.3, rim="#ffffff"), "black": dict(tint="#6a6ab8", amt=.7, rim="#ff4a66", dir=1, dark=.6), "blue": dict(tint="#8a98e0", amt=.6, rim="#a8c0ff", dir=-1, dark=.5)}[o.get("color", "red")]
    return dict(layers=[(.4, bg, 0), ("dyn", .7, dyn), ("actors",)], light={**L, "shadow": .25}, fx=fx, grade=None)


@scene
def musicbox(o, F):
    """音樂盒：轉盤上兩個小人，一個追、一個跑，永遠追不到。"""
    def bg(c):
        full(c, P(Shader=skia.GradientShader.MakeRadial((960, 560), 1150, [col("#4a1a34"), col("#1c0a1c"), col("#050208")], [0, .5, 1])))

    def lid(c):
        c.drawPath(path((560, 700), (600, 250), (1320, 250), (1360, 700)), grad(250, 700, "#8a1c34", "#4a0e20")); c.drawPath(path((610, 670), (642, 296), (1278, 296), (1310, 670)), grad(296, 670, "#c8a8c8", "#5a4a7a"))
        glow(c, 960, 480, 380, "#ffe0d0", .4)

    def front(c):
        box(c, 520, 850, 880, 190, grad(850, 1040, "#a3233e", "#5a1226", "#2e0814"), 16); box(c, 520, 850, 880, 18, fill("#e0b060")); box(c, 520, 1022, 880, 18, fill("#b0803a"))
        for i in range(7):
            candy(c, 640 + i * 107, 945, 22, "#e0b060", rot=45)

    def dyn(c, t, p, v):
        c.drawOval(skia.Rect(560, 700, 1360, 880), grad(700, 880, "#3a1020", "#6d1a30")); c.drawOval(skia.Rect(640, 722, 1280, 856), grad(722, 856, "#f0d8b0", "#b88850"))
        for i in range(24):
            a = i / 24 * math.tau + t * .9
            c.drawLine(960 + 285 * math.cos(a), 789 + 59 * math.sin(a), 960 + 318 * math.cos(a), 789 + 66 * math.sin(a), line("#7a4a28", 4, .7))
    return dict(layers=[(.4, bg, 0), (.95, lid, 0), ("dyn", 1.0, dyn), ("actors",), (1.0, front, 0)], light=dict(tint="#f0b0a8", amt=.45, rim="#ffe0b0", dir=1, shadow=.5), fx=[("dust", 1.0)], grade=("#ff4060", .06))


@scene
def black(o, F):
    def bg(c):
        full(c, fill(o.get("color", "#030206")))
    return dict(layers=[(.5, bg, 0), ("actors",)], light=dict(tint="#8088c0", amt=.6, rim="#ff4a66", dir=1, dark=.6, shadow=0), fx=[], grade=None)
