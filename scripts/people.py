"""角色繪製：同一份角色設定（髮型、髮色、衣服、配件、痣…）畫出每一個鏡頭，所以主角從頭到尾都是同一個人。
長度單位 u = 一個頭高；角色原點在兩腳中間的地面。"""
import math
import skia

P, C = skia.Paint, skia.Color


def col(h, a=1.0):
    if isinstance(h, (tuple, list)):
        return C(*[int(v) for v in h[:3]], int(255 * a))
    h = h.lstrip("#")
    return C(int(h[:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(255 * a))


def mixc(a, b, t):
    f = lambda h: [int(h.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
    return "#%02x%02x%02x" % tuple(int(x + (y - x) * t) for x, y in zip(f(a), f(b)))


def fill(h, a=1.0, **k):
    return P(Color=col(h, a), AntiAlias=True, **k)


def line(h, w, a=1.0, **k):
    return P(Color=col(h, a), AntiAlias=True, Style=P.kStroke_Style, StrokeWidth=w, StrokeCap=P.kRound_Cap, StrokeJoin=P.kRound_Join, **k)


def grad(y0, y1, *cs, x0=0, x1=0, a=None):
    a = a or [1] * len(cs)
    return P(AntiAlias=True, Shader=skia.GradientShader.MakeLinear([(x0, y0), (x1, y1)], [col(c, k) for c, k in zip(cs, a)]))


def path(*cmds, close=True):
    p = skia.Path()
    for i, c in enumerate(cmds):
        n = len(c)
        (p.moveTo if i == 0 else p.lineTo if n == 2 else p.quadTo if n == 4 else p.cubicTo)(*c)
    if close:
        p.close()
    return p


INK = "#1a1420"

# 角色表情：eye 張開程度、iris 瞳孔大小、brow 眉毛高低、ang 眉毛角度、mouth 嘴角、mo 嘴張開、mw 嘴寬、blush 臉紅、shade 上半臉陰影、tear 眼淚
FACES = dict(
    neutral=dict(), shy=dict(eye=.78, gy=.35, gx=.25, brow=.03, ang=.16, mouth=.25, blush=.9, mw=.8),
    smile=dict(eye=.85, brow=.03, mouth=.9, mo=.12, blush=.45), scared=dict(eye=1.18, iris=.62, brow=.09, ang=.34, mouth=-.45, mo=.38, mw=.75, sweat=1),
    blank=dict(eye=.8, iris=.85, dull=1, mouth=-.05, mw=.7), sad=dict(eye=.66, gy=.35, brow=.04, ang=.34, mouth=-.6, mw=.8),
    cry=dict(eye=.6, gy=.25, brow=.05, ang=.4, mouth=-.7, mo=.1, tear=1, blush=.4), angry=dict(eye=.86, iris=.8, brow=-.06, ang=-.42, mouth=-.6, shade=.45),
    creepy=dict(eye=1.12, iris=.55, dull=1, brow=.02, ang=.05, mouth=1.15, mw=1.25, shade=.8), closed=dict(eye=0, mouth=.18, mw=.7),
    cold=dict(eye=.62, iris=.8, dull=1, brow=-.02, ang=-.14, mouth=-.2, mw=.8, shade=.35), shock=dict(eye=1.25, iris=.45, brow=.12, ang=.25, mouth=-.2, mo=.65, mw=.7, sweat=1),
    sing=dict(eye=.8, brow=.05, ang=.2, mouth=.1, mo=.5, mw=.9), empty=dict(eye=.72, iris=.8, dull=1, gy=.2, ang=.12, mouth=-.12, mw=.6, tear=1))

# 姿勢：hL/hR 手的位置（以兩肩中點為原點）、fL/fR 腳、hip 臀部下降、lean 身體傾斜、head 頭歪
POSES = dict(
    stand=dict(hL=(-.60, 1.66), hR=(.60, 1.66)), shy=dict(hL=(-.10, 1.45), hR=(.12, 1.50), head=8, fL=(-.10, 0), fR=(.14, 0)),
    offer=dict(hL=(-.45, 1.6), hR=(.95, .72), lean=5, head=-3), phone=dict(hL=(-.12, .98), hR=(.16, .92), head=9), cling=dict(hL=(-.22, .62), hR=(.22, .60), head=6),
    reach=dict(hL=(-.5, 1.6), hR=(1.5, .28), lean=8), back=dict(hL=(-.95, .75), hR=(.95, .85), lean=-9, fL=(-.42, 0), fR=(.5, 0)), run=dict(hL=(-.75, .85), hR=(.7, .62), lean=11),
    knees=dict(hL=(-.16, .92), hR=(.16, .98), hip=.90, fL=(-.22, 0), fR=(.22, 0), sit=1, head=10), sit=dict(hL=(-.30, 1.02), hR=(.30, 1.02), hip=.90, sit=1),
    umbrella=dict(hL=(-.55, 1.6), hR=(.36, .72)), desk=dict(hL=(-.30, 1.22), hR=(.30, 1.22)), shush=dict(hL=(-.5, 1.62), hR=(.07, .10), head=4, finger=1), chin=dict(hL=(-.45, 1.05), hR=(.30, .16), head=7), door=dict(hL=(-.6, 1.6), hR=(.85, .85)))


def lerp(a, b, t):
    if isinstance(a, tuple):
        return tuple(lerp(x, y, t) for x, y in zip(a, b))
    return a + (b - a) * t


def blend(A, B, t, base):
    return {k: lerp(A.get(k, base[k]), B.get(k, base[k]), t) for k in base}


FBASE = dict(eye=1.0, iris=1.0, gx=0.0, gy=0.0, brow=0.0, ang=0.0, mouth=.1, mo=0.0, mw=1.0, blush=.15, shade=0.0, tear=0.0, dull=0.0, sweat=0.0)
PBASE = dict(hL=(-.6, 1.7), hR=(.6, 1.7), fL=(-.2, 0.0), fR=(.2, 0.0), hip=0.0, lean=0.0, head=0.0, sit=0.0, finger=0.0)


def limb(c, a, b, l1, l2, side, w0, w1, w2, paint):
    """兩節手腳：給起點和終點，自動算出手肘或膝蓋。"""
    dx, dy = b[0] - a[0], b[1] - a[1]
    d = max(1e-3, min(math.hypot(dx, dy), (l1 + l2) * .999))
    ang = math.atan2(dy, dx)
    k = math.acos(max(-1, min(1, (l1 * l1 + d * d - l2 * l2) / (2 * l1 * d))))
    j = (a[0] + l1 * math.cos(ang + side * k), a[1] + l1 * math.sin(ang + side * k))
    e = (a[0] + d * math.cos(ang), a[1] + d * math.sin(ang))
    c.drawCircle(a[0], a[1], w0, paint)
    for (s, t, r0, r1) in ((a, j, w0, w1), (j, e, w1, w2)):
        n = math.atan2(t[1] - s[1], t[0] - s[0]) + math.pi / 2
        nx, ny = math.cos(n), math.sin(n)
        q = path((s[0] + nx * r0, s[1] + ny * r0), (t[0] + nx * r1, t[1] + ny * r1), (t[0] - nx * r1, t[1] - ny * r1), (s[0] - nx * r0, s[1] - ny * r0))
        c.drawPath(q, paint)
        c.drawCircle(t[0], t[1], r1, paint)
    return j, e


def eye(c, x, y, s, side, f, d, t):
    """一隻眼睛。s = 大小"""
    op = f["eye"]
    w, h = .115 * s, .098 * s * max(op, .0)
    lash = d.get("lash", INK)
    if op < .12:
        c.drawPath(path((x - w, y + .01 * s), (x, y + .055 * s, x + w, y + .005 * s), close=False), line(lash, .022 * s))
        return
    white = path((x - w, y + h * .15), (x - w * .75, y - h * 1.0, x + w * .55, y - h * 1.12, x + w, y - h * .05), (x + w * .75, y + h * .95, x - w * .55, y + h * 1.0, x - w, y + h * .15))
    c.drawPath(white, fill("#fbf7f5"))
    c.save()
    c.clipPath(white, doAntiAlias=True)
    ir = .083 * s * f["iris"]
    ix, iy = x + f["gx"] * w * .55, y + f["gy"] * h * .45
    e = d.get("eyes", "#4a2c2a")
    c.drawOval(skia.Rect(ix - ir * .92, iy - ir * 1.12, ix + ir * .92, iy + ir * 1.12), grad(iy - ir, iy + ir, mixc(e, "#000000", .55), mixc(e, "#ffffff", .28 * (1 - .7 * f["dull"]))))
    c.drawOval(skia.Rect(ix - ir * .42, iy - ir * .55, ix + ir * .42, iy + ir * .55), fill("#0b070c"))
    c.drawPath(path((x - w * 1.2, y - h * 1.3), (x + w * 1.2, y - h * 1.3), (x + w * 1.2, y - h * .45), (x, y - h * .80, x - w * 1.2, y - h * .35)), fill("#2a1b33", .28))
    if f["dull"] < .5:
        c.drawCircle(ix - ir * .35, iy - ir * .48, ir * .30, fill("#ffffff"))
        c.drawCircle(ix + ir * .36, iy + ir * .48, ir * .14, fill("#ffffff", .85))
    else:
        c.drawCircle(ix - ir * .3, iy - ir * .45, ir * .12, fill("#ffffff", .7))
    c.restore()
    up = path((x - w * 1.03, y + h * .10), (x - w * .75, y - h * 1.02, x + w * .55, y - h * 1.16, x + w * 1.02, y - h * .05), close=False)
    c.drawPath(up, line(lash, .026 * s))
    o = 1 if side > 0 else -1
    ox = x + o * w * 1.0
    c.drawPath(path((ox, y - h * .1), (ox + o * w * .32, y - h * .45), close=False), line(lash, .02 * s))
    if d.get("lashes"):
        c.drawPath(path((ox - o * w * .18, y - h * .55), (ox + o * w * .16, y - h * 1.0), close=False), line(lash, .015 * s))
    c.drawPath(path((x - w * .55, y + h * 1.02), (x, y + h * 1.14, x + w * .6, y + h * .9), close=False), line(mixc(lash, "#c98d86", .45), .009 * s))
    c.drawPath(path((x - w * .8, y - h * 1.32), (x, y - h * 1.85, x + w * .8, y - h * 1.32), close=False), line("#b77f78", .008 * s, .7))


def head(c, d, f, turn, t, sway, view="front"):
    """頭部，原點在下巴，頭頂在 y=-1。"""
    skin, sh = d["skin"], mixc(d["skin"], d.get("skin_shade", "#b0647a"), .32)
    hair, hs, hh = d["hair"], mixc(d["hair"], "#000000", .45), mixc(d["hair"], d.get("hair_light", "#8a7ab8"), .42)
    st = d.get("hairstyle", "short")
    tx = turn * .10
    if view == "back":
        if st == "long":
            long_hair(c, d, 0, sway, full=True)
        else:
            c.drawPath(path((-.43, -.35), (-.52, -.95, -.25, -1.08, 0, -1.07), (.25, -1.08, .52, -.95, .43, -.35), (.36, -.08), (.2, -.16), (.1, -.03), (0, -.14), (-.12, -.03), (-.2, -.16), (-.35, -.08)), grad(-1.05, -.1, hh, hair, hs))
        hat(c, d, 0)
        return
    # 臉
    for s in (-1, 1):
        if st != "long":
            c.drawOval(skia.Rect.MakeXYWH(s * .40 - .07 - tx * .6, -.47, .14, .2), fill(sh))
    fp = path((-.40 + tx * .3, -.62), (-.42 + tx * .3, -.30, -.30 + tx * .6, -.10, tx * 1.1 - .075, -.012), (tx * 1.1, .03, tx * 1.1 + .075, -.012), (.30 + tx * .6, -.10, .42 + tx * .3, -.30, .40 + tx * .3, -.62), (.40, -1.0, -.40, -1.0, -.40 + tx * .3, -.62))
    c.drawPath(fp, fill(skin))
    c.save()
    c.clipPath(fp, doAntiAlias=True)
    c.drawPath(path((-.6, -1.1), (.6, -1.1), (.6, -.60), (0, -.50, -.6, -.60)), fill(sh, .75))               # 瀏海影子
    side = -1 if turn >= 0 else 1
    c.drawPath(path((side * .5, -.9), (side * .30, -.6, side * .34 + tx, -.2, side * .02 + tx, .05), (side * .6, .1)), fill(sh, .55))
    if f["blush"] > .02:
        for s in (-1, 1):
            c.drawOval(skia.Rect.MakeXYWH(tx * 1.5 + s * .225 - .085, -.275, .17, .085), P(Color=col("#f0647a", .5 * f["blush"]), AntiAlias=True, MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, .025)))
    c.restore()
    fx = tx * 1.55
    ey = -.375
    for s in (-1, 1):
        near = 1 - .16 * max(0, s * turn)
        c.save()
        c.translate(fx + s * .195 * near, ey)
        c.scale(near, 1)
        eye(c, 0, 0, 1.0, s, f, d, t)
        c.restore()
        bx, by = fx + s * .195 * near, ey - .185 - f["brow"]
        a = f["ang"] * s
        c.drawPath(path((bx - .10, by + a * .10 + .012), (bx, by - .035, bx + .10, by - a * .10 + .012), close=False), line(mixc(hair, INK, .4), .024 if st != "long" else .017))
    nx = tx * 2.1
    c.drawPath(path((nx + .012, -.235), (nx + .03 * (1 if turn >= 0 else -1), -.205), (nx - .008, -.198), close=False), line(mixc(sh, "#7a3448", .35), .011))
    mx, my, mw, k, o = tx * 1.75, -.115, .085 * f["mw"], f["mouth"], f["mo"]
    if o > .03:
        m = path((mx - mw, my - k * .022), (mx, my + k * .012 - .006, mx + mw, my - k * .022), (mx + mw * .8, my + .13 * o + .02, mx - mw * .8, my + .13 * o + .02, mx - mw, my - k * .022))
        c.drawPath(m, fill("#6d1f33"))
        c.save(); c.clipPath(m, doAntiAlias=True)
        c.drawOval(skia.Rect.MakeXYWH(mx - mw * .6, my + .075 * o, mw * 1.2, .09 * o + .02), fill("#d9606f"))
        c.drawRect(skia.Rect.MakeXYWH(mx - mw, my - .04, mw * 2, .04 + .012), fill("#ffffff", .9)); c.restore()
        c.drawPath(m, line("#54182a", .009))
    else:
        c.drawPath(path((mx - mw, my - k * .028), (mx, my + k * .035, mx + mw, my - k * .028), close=False), line(d.get("lips", "#8c3b4a"), .016))
    if d.get("mole"):
        c.drawCircle(fx + .195 + .07, ey + .135, .012, fill("#4a2428"))
    if f["tear"] > .02:
        for s in (-1, 1):
            k2 = (t * .33 + (.4 if s > 0 else 0)) % 1
            X = fx + s * .2
            c.drawPath(path((X, ey + .09), (X + s * .025, -.18, X + s * .02, ey + .09 + .3 * min(1, k2 * 1.6)), close=False), line("#d8f0ff", .018, .75 * f["tear"]))
            c.drawCircle(X + s * .02, ey + .09 + .3 * min(1, k2 * 1.6), .017, fill("#eaf8ff", .9 * f["tear"] * (1 - max(0, k2 - .8) * 5)))
    if f["sweat"] > .1:
        c.drawPath(path((.31, -.62), (.355, -.53, .31, -.52), (.265, -.53, .31, -.62)), fill("#cfeaff", .9 * f["sweat"]))
    if d.get("glasses"):
        g = line(d["glasses"], .017)
        for s in (-1, 1):
            r = skia.Rect.MakeXYWH(fx + s * .195 - .138, ey - .115, .276, .245)
            c.drawRoundRect(r, .1, .1, fill("#cfe6ff", .10)); c.drawRoundRect(r, .1, .1, g)
        c.drawPath(path((fx - .058, ey - .015), (fx, ey - .04, fx + .058, ey - .015), close=False), g)
    if f["shade"] > .02:
        c.save(); c.clipPath(fp, doAntiAlias=True)
        c.drawRect(skia.Rect(-.6, -1.1, .6, -.12), grad(-.75, -.16, "#160a24", "#160a24", a=[.92 * f["shade"], 0])); c.restore()
    # 前髮
    if st == "long":
        q = path((-.445, -.18), (-.50, -.60, -.52, -1.03, 0, -1.055), (.52, -1.03, .50, -.60, .445, -.18), (.40, -.10), (.345, -.20), (.36, -.50), (.345, -.575), (.24 + tx, -.545, .13 + tx, -.555), (.115 + tx, -.60), (.10 + tx, -.55), (-.05 + tx, -.54, -.16 + tx, -.555), (-.175 + tx, -.60), (-.19 + tx, -.552), (-.27 + tx, -.55, -.345, -.575), (-.36, -.50), (-.345, -.20), (-.40, -.10))
        c.drawPath(q, grad(-1.05, -.1, hair, hair, hs))
        c.save(); c.clipPath(q, doAntiAlias=True)
        c.drawPath(path((-.46, -.80), (-.2, -.90, .2, -.90, .46, -.80), (.2, -.80, -.2, -.80, -.46, -.80)), fill(hh, .85))
        for x in (-.3, -.08, .12, .3):
            c.drawPath(path((x * .5, -1.05), (x * .95, -.85, x + tx, -.55), close=False), line(hs, .008, .7))
        c.restore()
        rb = d.get("ribbon")
        if rb:
            c.save(); c.translate(-.385, -.80); c.rotate(-24)
            dk = mixc(rb, "#000000", .35)
            c.drawPath(path((-.02, .02), (-.13, .14 + sway * .02), (-.08, .19), (.01, .05)), fill(dk)); c.drawPath(path((.02, .02), (.07, .17 + sway * .02), (.12, .13), (.03, .03)), fill(dk))
            c.drawPath(path((0, 0), (-.10, -.13, -.20, -.10, -.19, 0), (-.20, .10, -.10, .10, 0, 0)), fill(rb)); c.drawPath(path((0, 0), (.10, -.13, .20, -.10, .19, 0), (.20, .10, .10, .10, 0, 0)), fill(rb))
            c.drawCircle(0, 0, .042, fill(dk)); c.restore()
    else:
        q = path((-.435, -.40), (-.50, -.72, -.46, -1.02, -.10, -1.07), (-.02, -1.17, .06, -1.17), (.05, -1.12, .10, -1.08), (.44, -1.05, .52, -.72, .435, -.40), (.385, -.55), (.35, -.66), (.27 + tx, -.545), (.20 + tx, -.68), (.08 + tx, -.53), (-.01 + tx, -.67), (-.13 + tx, -.54), (-.20 + tx, -.66), (-.31 + tx, -.56), (-.36, -.66), (-.385, -.55))
        c.drawPath(q, grad(-1.1, -.45, hh, hair, hs))
        c.save(); c.clipPath(q, doAntiAlias=True)
        c.drawPath(path((-.4, -.86), (-.1, -.98, .25, -.95), (0, -.90, -.4, -.80)), fill(mixc(hh, "#ffffff", .2), .6)); c.restore()
    hat(c, d, tx)


def hat(c, d, tx):
    h = d.get("hat")
    if not h:
        return
    dk = mixc(h, "#000000", .3)
    if d.get("hat_type") == "school":
        c.drawPath(path((-.46, -.80), (-.46, -1.22, .46, -1.22, .46, -.80)), grad(-1.2, -.8, mixc(h, "#ffffff", .25), h))
        c.drawPath(path((-.62, -.77), (0, -.93, .62, -.77), (.3, -.70, -.3, -.70, -.62, -.77)), fill(dk)); c.drawPath(path((-.46, -.87), (0, -.96, .46, -.87), (.46, -.80), (0, -.89, -.46, -.80)), fill("#24304f"))
    else:
        c.drawPath(path((-.47, -.70), (-.52, -1.25, .52, -1.25, .47, -.70)), grad(-1.2, -.7, mixc(h, "#ffffff", .18), h)); c.drawRoundRect(skia.Rect(-.49, -.80, .49, -.62), .05, .05, fill(dk))


def long_hair(c, d, tx, sway, full=False):
    hair, hs, hh = d["hair"], mixc(d["hair"], "#000000", .45), mixc(d["hair"], d.get("hair_light", "#8a7ab8"), .42)
    L = d.get("hair_len", 1.25)
    s = sway * .06
    p = path((-.42, -.7), (-.56, -.2, -.50, L * .5, -.50 + s, L), (-.36 + s, L - .06), (-.25 + s, L + .05), (-.1 + s, L - .04), (.08 + s, L + .05), (.22 + s, L - .05), (.37 + s, L + .04), (.50 + s, L - .04), (.50, L * .5, .56, -.2, .42, -.7), (.42, -1.09, -.42, -1.09, -.42, -.7))
    c.drawPath(p, grad(-1.0, L, hair if full else hs, hs, mixc(hs, "#000000", .3)))
    if full:
        c.save(); c.clipPath(p, doAntiAlias=True)
        c.drawPath(path((-.5, -.75), (0, -.93, .5, -.75), (0, -.80, -.5, -.75)), fill(hh, .8))
        for x in (-.32, -.16, 0, .17, .33):
            c.drawPath(path((x * .4, -1), (x, -.2, x * 1.2 + s, L), close=False), line(mixc(hair, "#000000", .7), .01, .6))
        c.restore()


def hand(c, p, d, skin, r=.105, frm=None):
    """手掌加手指，朝著前臂的方向。"""
    a = math.degrees(math.atan2(p[1] - frm[1], p[0] - frm[0])) if frm else 90
    c.save(); c.translate(*p); c.rotate(a - 90)
    c.drawPath(path((-r * .85, -r * .7), (-r * 1.05, r * .9, -r * .75, r * 1.9), (0, r * 2.25, r * .72, r * 1.85), (r * 1.05, r * .9, r * .85, -r * .7)), fill(skin))
    c.drawPath(path((r * .55, -r * .2), (r * 1.55, r * .3, r * 1.25, r * 1.15), (r * .95, r * 1.2, r * .6, r * .7)), fill(skin))
    dk = mixc(skin, "#8c3b4a", .4)
    for x in (-.35, 0, .35):
        c.drawLine(x * r, r * 1.1, x * r * .95, r * 1.85, line(dk, r * .09, .7))
    c.restore()


def candy(c, x, y, s, colr="#e0263c", rot=0):
    c.save(); c.translate(x, y); c.rotate(rot); c.scale(s, s)
    for k in (-1, 1):
        c.drawPath(path((k * .55, 0), (k * 1.25, -.5), (k * 1.12, 0), (k * 1.25, .5)), fill(mixc(colr, "#ffffff", .22)))
    c.drawCircle(0, 0, .62, grad(-.6, .6, mixc(colr, "#ffffff", .35), colr, mixc(colr, "#000000", .35)))
    c.drawPath(path((-.35, -.45), (.05, -.1, -.2, .55), close=False), line("#ffffff", .13, .55)); c.drawPath(path((.1, -.58), (.42, -.1, .2, .5), close=False), line("#ffffff", .10, .4))
    c.restore()


def umbrella(c, x, y, s, colr):
    c.save(); c.translate(x, y); c.scale(s, s)
    c.translate(0, -.42)
    c.drawPath(path((-1.35, -1.55), (-1.1, -2.55, 1.1, -2.55, 1.35, -1.55), (1.0, -1.72, .75, -1.60), (.4, -1.76, 0, -1.60), (-.4, -1.76, -.75, -1.60), (-1.0, -1.72, -1.35, -1.55)), grad(-2.4, -1.5, mixc(colr, "#ffffff", .12), colr, mixc(colr, "#000000", .45)))
    for k in (-.75, 0, .75):
        c.drawPath(path((0, -2.3), (k * .8, -2.1, k, -1.6), close=False), line("#000000", .015, .35))
    c.restore()


def person(c, d, age, pose, f, t, turn=0.0, view="front", walk=None, props=(), seed=0):
    """d = 角色設定；age = child / adult；walk = 走路週期（0~1 循環）"""
    A = {**d, **d.get(age, {})}
    kid = age == "child"
    legs, tors, neck, shw, hipw = (1.62, 1.22, .06, .36, .27) if kid else ((2.75, 1.62, .16, .44, .33) if A.get("body", "f") == "f" else (2.85, 1.72, .15, .56, .33))
    arm = (.50, .48) if kid else (.80, .76)
    aw = .115 if kid else .125
    skin, br = A["skin"], math.sin(t * 1.9 + seed)
    ph = {**pose, "lean": pose["lean"] * (-1 if turn < -.1 else 1)}
    hip = -(legs) * (1 - ph["hip"] * .92)
    bob = 0
    fL, fR = list(ph["fL"]), list(ph["fR"])
    hL, hR = list(ph["hL"]), list(ph["hR"])
    if kid:
        hL, hR = [hL[0] * .80, hL[1] * .66], [hR[0] * .80, hR[1] * .66]
    if walk is not None:
        s = math.sin(walk * math.tau)
        stp = (.42 if kid else .62)
        bob = abs(math.cos(walk * math.tau)) * .05
        if abs(turn) > .3:
            fL[0], fR[0] = s * stp, -s * stp
            fL[1], fR[1] = -max(0, math.cos(walk * math.tau)) * .22, -max(0, -math.cos(walk * math.tau)) * .22
        else:
            fL[1], fR[1] = -max(0, s) * .24, -max(0, -s) * .24
        if not props:
            hL[0] += -s * .28; hR[0] += -s * .28; hL[1] -= abs(s) * .06; hR[1] -= abs(s) * .06
    sway = math.sin(t * 1.4 + seed) * .5 + (math.sin((walk or 0) * math.tau) * .5 if walk is not None else 0)
    nar = 1 - .22 * abs(turn)
    top, top_s = A["top"], mixc(A["top"], "#120a24", .38)
    bot, bot_s = A["bottom"], mixc(A["bottom"], "#120a24", .4)
    long = A.get("hairstyle") == "long"
    c.save()
    c.translate(0, hip - bob)
    c.rotate(ph["lean"])
    chest = (0, -tors - br * .012)
    c.restore()
    r = math.radians(ph["lean"])
    rot = lambda x, y: (x * math.cos(r) - y * math.sin(r), x * math.sin(r) + y * math.cos(r) + hip - bob)
    ch = rot(*chest)
    hp = rot(0, -neck - tors - br * .012)

    def draw_head():
        c.save(); c.translate(hp[0] + turn * .05, hp[1]); c.rotate(ph["lean"] * .5 + ph["head"] + br * .5)
        head(c, A, f, turn, t, sway, view); c.restore()
    ux = ch[0] + hR[0], ch[1] + hR[1]
    if "umbrella" in props:
        umbrella(c, ux[0], ux[1], 1.05, A.get("umbrella", "#8f1226"))
    if long and view != "back":
        c.save(); c.translate(hp[0], hp[1]); c.rotate(ph["lean"] * .3 + ph["head"] * .5); long_hair(c, A, 0, sway); c.restore()

    def leg(s, ft):
        a = (s * hipw * .55 * nar, hip - bob + .05)
        lk = A.get("legs", skin)
        k = -s if abs(turn) < .3 else (-1 if turn > 0 else 1)
        j, e = limb(c, a, (ft[0] * nar, ft[1] - .10), legs * (.462 if kid else .475), legs * (.462 if kid else .475), k, .155 if not kid else .125, .11, .075, fill(lk if s * (turn or 1) > 0 else mixc(lk, "#120a24", .22)))
        if A.get("socks"):
            limb(c, (j[0] + (e[0] - j[0]) * .55, j[1] + (e[1] - j[1]) * .55), e, .2, .2, 0.001, .095, .088, .08, fill(A["socks"]))
        sx = turn * .13 + (s * .05 if abs(turn) < .3 else 0)
        c.drawPath(path((e[0] - .12, e[1] + .10), (e[0] - .13, e[1] - .07, e[0] + .10, e[1] - .06), (e[0] + .13 + sx, e[1] - .02, e[0] + .14 + sx, e[1] + .10)), fill(A.get("shoes", "#2a2026")))
    if not ph["sit"] > .5:
        leg(-1, fL); leg(1, fR)
    sL, sR = rot(-shw * .92 * nar, -tors + .13), rot(shw * .92 * nar, -tors + .13)
    H = lambda h: (ch[0] + h[0], ch[1] + h[1])

    def arm_(s, sh_, h):
        sl = A.get("sleeve", top)
        k = (1 if s < 0 else -1)
        if h[1] < .5 and abs(h[0]) < .6:
            k = -k * -1
        hh_ = H(h)
        f_ = min(1, max(.45, math.hypot(hh_[0] - sh_[0], hh_[1] - sh_[1]) * 1.16 / (arm[0] + arm[1])))      # 手靠近身體時手臂看起來會變短
        j, e = limb(c, sh_, hh_, arm[0] * f_, arm[1] * f_, k, aw * 1.05, aw * .92, aw * .74, fill(sl if s > 0 else mixc(sl, "#120a24", .16)))
        if A.get("short_sleeve"):
            limb(c, (sh_[0] + (j[0] - sh_[0]) * .75, sh_[1] + (j[1] - sh_[1]) * .75), e, math.hypot(j[0] - sh_[0], j[1] - sh_[1]) * .25 + .01, arm[1] * f_, k, aw * .7, aw * .72, aw * .62, fill(skin))
        hand(c, e, A, skin, .10 if not kid else .088, j)
        if s > 0 and ph['finger'] > .3:
            c.drawLine(e[0], e[1] - .05, e[0] - .02, e[1] - .05 - .33 * ph['finger'], line(skin, .075))
            c.drawLine(e[0] - .045, e[1] - .12, e[0] - .055, e[1] - .33 * ph['finger'], line(mixc(skin, '#8c3b4a', .4), .008))
        return e
    front = ph["hR"][1] < 1.55 or ph["hL"][1] < 1.55 or view == "back"
    if view == "back" or not front:
        eL = arm_(-1, sL, hL); eR = arm_(1, sR, hR)
    # 身體
    c.save(); c.translate(0, hip - bob); c.rotate(ph["lean"]); c.scale(nar, 1)
    c.drawPath(path((-.095, -tors + .16), (-.085, -tors - neck - .12), (.085, -tors - neck - .12), (.095, -tors + .16)), fill(mixc(skin, "#b0647a", .4)))
    if A.get("skirt") and ph["sit"] < .5:
        k = A["skirt"]
        w = hipw + .16 + k * .10
        c.drawPath(path((-hipw * .82, -.32), (hipw * .82, -.32), (w + sway * .04, k), (0, k + .10, -w + sway * .04, k)), grad(-.3, k, bot, bot, bot_s))
        for x in (-.6, -.2, .2, .6):
            c.drawLine(x * hipw * .8, -.25, x * w + sway * .04, k + .04 * (1 - abs(x)), line(bot_s, .016, .8))
    else:
        c.drawPath(path((-hipw, -.35), (hipw, -.35), (hipw * 1.08, .22 if kid else .30), (.03, .28 if kid else .34), (0, .12), (-.03, .28 if kid else .34), (-hipw * 1.08, .22 if kid else .30)), fill(bot))
    ln = A.get("top_len", 0)
    bd = path((-shw, -tors + .16), (-shw * .9, -tors, -.12, -tors - .03), (.12, -tors - .03), (shw * .9, -tors, shw, -tors + .16), (hipw * .95, -.55, hipw * 1.02 + ln * .12, -.12 + ln), (0, -.06 + ln, -hipw * 1.02 - ln * .12, -.12 + ln), (-hipw * .95, -.55, -shw, -tors + .16))
    c.drawPath(bd, grad(-tors, ln, top, top, top_s))
    c.save(); c.clipPath(bd, doAntiAlias=True)
    c.drawPath(path((shw, -tors), (.12, -tors * .5, .22, ln + .1), (1, ln + .1), (1, -tors)), fill(top_s, .45)); c.restore()
    if view != "back":
        col_ = A.get("collar")
        if A.get("bow"):
            c.drawPath(path((-.17, -tors - .02), (0, -tors + .25), (.17, -tors - .02), (.27, -tors + .1), (0, -tors + .42), (-.27, -tors + .1)), fill(col_ or "#ffffff"))
            for s in (-1, 1):
                c.drawPath(path((0, -tors + .32), (s * .17, -tors + .22), (s * .17, -tors + .44)), fill(A["bow"]))
        elif col_:
            c.drawPath(path((-.16, -tors - .04), (0, -tors + .30), (.16, -tors - .04), (.25, -tors + .14), (.03, -tors + .42), (-.03, -tors + .42), (-.25, -tors + .14)), fill(col_))
        if A.get("open"):
            c.drawPath(path((-.13, -tors), (.13, -tors), (.10, -.08 + ln), (-.10, -.08 + ln)), fill(A["open"])); c.drawLine(-.13, -tors + .02, -.10, -.1 + ln, line(top_s, .02)); c.drawLine(.13, -tors + .02, .10, -.1 + ln, line(top_s, .02))
        if A.get("belt"):
            c.drawRect(skia.Rect(-hipw * 1.0, -.46, hipw * 1.0, -.36), fill(A["belt"]))
    c.restore()
    if view == "back" and A.get("bag"):
        q = rot(0, -tors * .55); b = A["bag"]
        c.drawRoundRect(skia.Rect(q[0] - .36, q[1] - .48, q[0] + .36, q[1] + .44), .12, .12, grad(q[1] - .5, q[1] + .5, mixc(b, "#ffffff", .15), b, mixc(b, "#000000", .3))); c.drawRoundRect(skia.Rect(q[0] - .27, q[1] - .02, q[0] + .27, q[1] + .34), .06, .06, line(mixc(b, "#000000", .4), .025))
    if ph["sit"] > .5:                                                           # 坐著抱膝：膝蓋在身體前面
        kh = tors * .52
        if A.get("skirt"):
            for s in (-1, 1):
                c.drawOval(skia.Rect.MakeXYWH(s * .20 - .15, -.13, .30, .15), fill(A.get("shoes", "#2a2026")))
            c.drawPath(path((-.62, -.03), (-.60, hip - kh * .6, -.30, hip - kh - .10), (0, hip - kh + .02, .30, hip - kh - .10), (.60, hip - kh * .6, .62, -.03), (0, -.12, -.62, -.03)), grad(hip - kh, 0, mixc(bot, "#ffffff", .10), bot, bot_s))
            for x in (-.28, 0, .28):
                c.drawPath(path((x * .7, hip - kh + .05), (x * 1.3, -.3, x * 1.6, -.08), close=False), line(bot_s, .018, .8))
        for s in (() if A.get("skirt") else (-1, 1)):
            kx, ky = s * .23, hip - kh
            lk = A.get("legs", skin)
            limb(c, (s * .30, hip + .02), (kx, ky), .4, .42, 0.001 * s, .17, .16, .14, fill(bot if A.get("skirt") else lk)); limb(c, (kx, ky), (s * .20, -.10), .5, .55, 0.001 * s, .14, .11, .08, fill(lk))
            c.drawOval(skia.Rect.MakeXYWH(s * .20 - .15, -.13, .30, .15), fill(A.get("shoes", "#2a2026")) if not A.get("barefoot") else fill(skin))
    if not long and view != "back":
        pass
    if view == "back":
        draw_head()
    elif not front:
        draw_head()
    else:
        draw_head()
        eL = arm_(-1, sL, hL); eR = arm_(1, sR, hR)
    for p in props:
        if p == "candy":
            candy(c, eR[0] + .02, eR[1] + .16, .15, rot=-20)
        elif p == "phone":
            x, y = (eL[0] + eR[0]) / 2, min(eL[1], eR[1]) - .12
            c.drawRoundRect(skia.Rect(x - .13, y - .22, x + .13, y + .20), .04, .04, fill("#14141c"))
        elif p == "umbrella":
            c.drawLine(eR[0], eR[1] + .3, eR[0], eR[1] - 2.3, line("#2a2430", .035))
            hand(c, eR, A, skin, .11, (eR[0] + .3, eR[1] + .1))
    return dict(head=hp, hands=(eL, eR), top=hp[1] - 1.1)


def figure(c, d, age, pose, face, t, x, y, h, light=None, **k):
    """畫一個角色並套用現場光線。h = 全身像素高度；light = {tint 環境色, amt 濃度, rim 輪廓光, dir 光的方向, dark 壓暗}"""
    kid = age == "child"
    units = (1.62 + 1.22 + .06 + 1.06) if kid else 5.5
    u = h / units
    rec = skia.PictureRecorder()
    pc = rec.beginRecording(skia.Rect(-4, -8, 4, 2))
    info = person(pc, d, age, pose, face, t, **k)
    pic = rec.finishRecordingAsPicture()
    L = light or {}
    c.save(); c.translate(x, y); c.scale(u, u)
    if L.get("shadow", .4):
        c.drawOval(skia.Rect(-.62, -.07, .62, .10), P(Color=col("#000000", L.get("shadow", .4)), AntiAlias=True, MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, .05)))
    b = skia.Rect(-3, -7.2, 3, .5)
    if L.get("silhouette") is not None:
        c.drawPicture(pic, None, P(ColorFilter=skia.ColorFilters.Blend(col(L["silhouette"]), skia.BlendMode.kSrcIn)))
    else:
        c.saveLayer(b)
        c.drawPicture(pic)
        if L.get("amt"):
            c.drawRect(b, P(Color=col(L["tint"], 1), BlendMode=skia.BlendMode.kSrcATop, Alphaf=1.0) if False else P(Color=col(mixc("#ffffff", L["tint"], L["amt"])), BlendMode=skia.BlendMode.kModulate))
        if L.get("dark"):
            c.drawRect(b, P(Shader=skia.GradientShader.MakeLinear([(0, -units * .85), (0, 0)], [col("#05030a", 0), col("#05030a", L["dark"])]), BlendMode=skia.BlendMode.kSrcATop))
        c.restore()
    if L.get("rim"):
        s = L.get("dir", 1)
        w = L.get("w", .045)
        c.saveLayer(b)
        c.drawPicture(pic, None, P(ColorFilter=skia.ColorFilters.Blend(col(L["rim"], L.get("ra", .9)), skia.BlendMode.kSrcIn)))
        c.translate(-s * w, w * .55)
        c.drawPicture(pic, None, P(BlendMode=skia.BlendMode.kDstOut))
        c.restore()
    c.restore()
    return {kk: (x + v[0] * u, y + v[1] * u) if kk == "head" else v for kk, v in info.items() if kk == "head"} | {"u": u}
