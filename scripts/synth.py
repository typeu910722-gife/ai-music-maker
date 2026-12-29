"""音色與混音引擎：只用 numpy，把音符變成聲音。所有波形都是即時算出來的，沒有用到任何取樣素材。"""
import numpy as np

SR = 44100
TAU = 2 * np.pi


# ---------- 基本工具 ----------
def lowpass(x, fc, order=2):
    n = x.shape[-1]
    m = 1 << int(np.ceil(np.log2(n + 2048)))
    f = np.fft.rfftfreq(m, 1 / SR)
    return np.fft.irfft(np.fft.rfft(x, m) / np.sqrt(1 + (f / fc) ** (2 * order)), m)[..., :n]


def highpass(x, fc, order=2):
    n = x.shape[-1]
    m = 1 << int(np.ceil(np.log2(n + 2048)))
    f = np.maximum(np.fft.rfftfreq(m, 1 / SR), 1e-3)
    return np.fft.irfft(np.fft.rfft(x, m) / np.sqrt(1 + (fc / f) ** (2 * order)), m)[..., :n]


def bands(x, peaks):
    """幾個共振峰相加，用來做人聲、琴身的共鳴。peaks = [(中心頻率, 頻寬, 音量)]"""
    n = x.shape[-1]
    m = 1 << int(np.ceil(np.log2(n + 2048)))
    f = np.fft.rfftfreq(m, 1 / SR)
    g = sum(a * np.exp(-0.5 * ((f - c) / w) ** 2) for c, w, a in peaks)
    return np.fft.irfft(np.fft.rfft(x, m) * g, m)[..., :n]


def adsr(n, dur, a, d, s, r):
    t = np.arange(n) / SR
    env = np.where(t < a, t / max(a, 1e-4), s + (1 - s) * np.exp(-np.maximum(t - a, 0) / max(d, 1e-4)))
    end = env[min(int(dur * SR), n - 1)]
    k = int(dur * SR)
    if k < n:
        env[k:] = end * np.exp(-(t[k:] - dur) / max(r / 4, 1e-4))
    f = min(256, n)
    env[-f:] *= np.linspace(1, 0, f)
    return env


def phase_of(freq, n, vib=0.0, rate=5.2, delay=0.25, bend=0.0, ph=0.0):
    t = np.arange(n) / SR
    k = np.ones(n)
    if vib:
        k += vib * np.sin(TAU * rate * t) * np.clip((t - delay) / 0.35, 0, 1)
    if bend:
        k *= 2 ** (bend * np.exp(-t / 0.05) / 12)
    return ph + np.cumsum(freq * k) / SR


def _blep(t, dt):
    y = np.zeros_like(t)
    a = t < dt
    u = t[a] / dt
    y[a] = u + u - u * u - 1
    b = t > 1 - dt
    u = (t[b] - 1) / dt
    y[b] = u * u + u + u + 1
    return y


def saw(ph, freq):
    t = ph % 1.0
    return 2 * t - 1 - _blep(t, freq / SR)


def pulse(ph, freq, w=0.5):
    t = ph % 1.0
    dt = freq / SR
    return np.where(t < w, 1.0, -1.0) + _blep(t, dt) - _blep((t + 1 - w) % 1.0, dt)


def additive(freq, n, amps, decays, inharm=0.0, rng=None, vib=0.0):
    t = np.arange(n) / SR
    out = np.zeros(n)
    base = phase_of(freq, n, vib) if vib else freq * t
    for i, (a, d) in enumerate(zip(amps, decays), 1):
        r = i * np.sqrt(1 + inharm * i * i)
        if freq * r > SR * 0.45 or a == 0:
            continue
        p = rng.random() if rng is not None else 0
        out += a * np.exp(-t / d) * np.sin(TAU * (base * r + p))
    return out


def _n(dur, rel):
    return int((dur + rel) * SR)


def spread(freq, n, rng, voices, cents, vib=0.0, delay=0.3):
    """多把走音一點點的鋸齒波疊在一起，左右散開。"""
    out = np.zeros((2, n))
    for v in range(voices):
        x = (v / (voices - 1) * 2 - 1) if voices > 1 else 0
        f = freq * 2 ** (cents * x / 1200)
        s = saw(phase_of(f, n, vib, 4.8 + rng.random() * 0.9, delay, ph=rng.random()), f)
        p = (0.5 + 0.42 * (x if v % 2 else -x))
        out[0] += s * np.cos(p * np.pi / 2)
        out[1] += s * np.sin(p * np.pi / 2)
    return out / np.sqrt(voices)


# ---------- 樂器：f=頻率 d=秒數 v=力度0~1 r=亂數 ----------
def piano(f, d, v, r):
    n = _n(d, 0.5)
    k = np.arange(1, 17)
    bright = 0.55 + 0.75 * v
    amps = np.abs(np.sin(np.pi * k * 0.12)) / k ** (1.9 / bright) + 0.02 / k
    body = 3.2 * (220 / f) ** 0.45
    dec = body / (1 + 0.38 * (k - 1))
    x = sum(additive(f * c, n, amps, dec, 0.00035, r) for c in (0.9996, 1.0005))
    ham = lowpass(r.standard_normal(n), 2200) * np.exp(-np.arange(n) / SR / 0.012) * 0.25 * v
    return (x * 0.55 + ham) * adsr(n, d, 0.002, 9, 0.9, 0.45)


def epiano(f, d, v, r):
    n = _n(d, 0.5)
    t = np.arange(n) / SR
    tine = np.sin(TAU * f * 14 * t) * np.exp(-t / 0.09) * 0.22 * v if f * 14 < 15000 else 0
    mod = np.sin(TAU * f * t) * (0.55 + 1.2 * v) * np.exp(-t / 0.7)
    x = np.sin(TAU * f * t + mod) + 0.28 * np.sin(TAU * 2 * f * t) * np.exp(-t / 0.5) + tine
    x = x * np.exp(-t / (2.6 * (260 / f) ** 0.3)) * adsr(n, d, 0.003, 9, 0.9, 0.4)
    trem = 0.16 * np.sin(TAU * 4.6 * t)
    return np.stack([x * (1 + trem), x * (1 - trem)]) * 0.7


def _plucked(f, d, r, pos, tilt, ring, n_h=22, inharm=0.0002, rel=0.35, bend=0.0):
    n = _n(d, rel)
    k = np.arange(1, n_h + 1)
    amps = np.abs(np.sin(np.pi * k * pos)) / k ** tilt
    dec = ring * (200 / f) ** 0.4 / (1 + 0.22 * (k - 1) + 0.012 * k * k)
    x = additive(f, n, amps, dec, inharm, r)
    if bend:
        t = np.arange(n) / SR
        w = t + bend * 0.004 * (1 - np.exp(-t / 0.05))
        x = np.interp(w, t, x)
    pick = highpass(r.standard_normal(n), 1800) * np.exp(-np.arange(n) / SR / 0.004) * 0.18
    return (x + pick) * adsr(n, d, 0.0015, 9, 0.92, rel)


def guitar(f, d, v, r):
    x = _plucked(f, d, r, 0.18, 1.45 - 0.25 * v, 1.9)
    return x * 0.8 + bands(x, [(110, 35, 0.5), (220, 60, 0.35), (420, 120, 0.2)])


def pluck(f, d, v, r):
    n = _n(d, 0.3)
    s = spread(f, n, r, 3, 9)
    e = np.exp(-np.arange(n) / SR / 0.11)
    return (lowpass(s, 700 + f) * (1 - e) + lowpass(s, 5200) * e) * np.exp(-np.arange(n) / SR / 0.42) * adsr(n, d, 0.002, 9, 0.9, 0.25)


def guzheng(f, d, v, r):
    x = _plucked(f, max(d, 0.9), r, 0.09, 0.95, 2.1, 28, 0.00012, 0.9, bend=1.0)
    return x * 0.5 + bands(x, [(480, 140, 0.35), (1500, 500, 0.35)])


def pipa(f, d, v, r):
    return _plucked(f, d, r, 0.11, 0.85, 0.7, 26, 0.0003, 0.2, bend=0.6) * 0.6


def erhu(f, d, v, r):
    n = _n(d, 0.18)
    s = saw(phase_of(f, n, 0.011, 5.6, 0.12, bend=-0.7), f) + 0.05 * r.standard_normal(n)
    y = bands(s, [(520, 260, 0.9), (1250, 380, 0.75), (2700, 600, 0.35)])
    return y * adsr(n, d, 0.07, 9, 0.95, 0.16) * 0.95


def flute(f, d, v, r):
    n = _n(d, 0.15)
    p = phase_of(f, n, 0.006, 5.0, 0.3)
    x = np.sin(TAU * p) + 0.30 * np.sin(TAU * 2 * p) + 0.12 * np.sin(TAU * 3 * p) + 0.04 * np.sin(TAU * 4 * p)
    br = bands(r.standard_normal(n), [(f * 2, f * 0.6, 1.0), (4500, 2200, 0.25)])
    puff = 0.07 + 0.3 * np.exp(-np.arange(n) / SR / 0.05)
    return (x * 0.7 + br * puff) * adsr(n, d, 0.05, 9, 0.95, 0.14)


def violin(f, d, v, r):
    n = _n(d, 0.22)
    s = saw(phase_of(f, n, 0.007, 5.5, 0.2), f)
    y = bands(s, [(450, 260, 0.9), (1100, 420, 0.7), (2600, 800, 0.45)])
    return y * adsr(n, d, 0.07, 9, 0.95, 0.2) * 0.85


def strings(f, d, v, r):
    n = _n(d, 0.7)
    s = spread(f, n, r, 6, 13, 0.004)
    return lowpass(s, 1300 + 2600 * v + f, 1) * adsr(n, d, 0.16, 9, 0.95, 0.65) * 0.62


def stacc(f, d, v, r):
    d = min(d, 0.16)
    n = _n(d, 0.22)
    return lowpass(spread(f, n, r, 5, 11), 1700 + 3200 * v + f, 1) * adsr(n, d, 0.012, 0.16, 0.45, 0.2) * 0.9


def pad(f, d, v, r):
    n = _n(d, 1.4)
    t = np.arange(n) / SR
    s = spread(f, n, r, 5, 16)
    sw = 0.5 + 0.5 * np.sin(TAU * 0.13 * t + r.random() * 6)
    y = lowpass(s, 520 + f * 0.7) * (1 - 0.5 * sw) + lowpass(s, 2100 + f) * 0.5 * sw
    return y * adsr(n, d, 0.55, 9, 0.95, 1.3) * 0.75


def choir(f, d, v, r):
    n = _n(d, 0.9)
    s = spread(f, n, r, 6, 18, 0.007, 0.2)
    y = bands(s, [(720, 130, 1.3), (1150, 160, 0.8), (2850, 280, 0.28), (260, 160, 0.5)])
    return y * adsr(n, d, 0.24, 9, 0.95, 0.8) * 1.1


def brass(f, d, v, r):
    n = _n(d, 0.3)
    s = spread(f, n, r, 4, 8, 0.003, 0.4)
    e = np.clip(np.arange(n) / SR / 0.09, 0, 1) * (0.35 + 0.65 * v)
    y = lowpass(s, 900 + f) * (1 - e) + lowpass(s, 4600, 1) * e
    return y * adsr(n, d, 0.045, 0.5, 0.8, 0.25) * 0.75


def supersaw(f, d, v, r):
    n = _n(d, 0.35)
    return lowpass(spread(f, n, r, 7, 20), 3800 + 5000 * v, 1) * adsr(n, d, 0.008, 0.9, 0.75, 0.3) * 0.75


def synthlead(f, d, v, r):
    n = _n(d, 0.22)
    p = phase_of(f, n, 0.006, 5.4, 0.25, bend=-0.35)
    s = saw(p, f) * 0.6 + pulse(p * 1.0 + 0.2, f, 0.42) * 0.4
    return lowpass(s, 3400 + 2500 * v) * adsr(n, d, 0.012, 0.8, 0.8, 0.2) * 0.75


def square(f, d, v, r):
    n = _n(d, 0.03)
    return pulse(phase_of(f, n, 0.005, 6, 0.18), f, 0.5) * adsr(n, d, 0.002, 0.35, 0.55, 0.03) * 0.5


def pulse25(f, d, v, r):
    n = _n(d, 0.03)
    return pulse(phase_of(f, n, 0.005, 6, 0.18), f, 0.25) * adsr(n, d, 0.002, 0.25, 0.5, 0.03) * 0.5


def triangle(f, d, v, r):
    n = _n(d, 0.02)
    t = (f * np.arange(n) / SR) % 1
    return np.round((4 * np.abs(t - 0.5) - 1) * 8) / 8 * adsr(n, d, 0.002, 9, 0.95, 0.02)


def bell(f, d, v, r):
    n = _n(d, 1.6)
    t = np.arange(n) / SR
    x = sum(a * np.sin(TAU * f * k * t + r.random() * 6) * np.exp(-t / q)
            for k, a, q in ((1, 1, 1.3), (2.0, .55, .9), (2.76, .4, .55), (5.4, .22, .22), (8.9, .1, .1)) if f * k < 18000)
    return x * adsr(n, d, 0.001, 9, 0.95, 1.5) * 0.6


def musicbox(f, d, v, r):
    n = _n(d, 1.1)
    t = np.arange(n) / SR
    x = sum(a * np.sin(TAU * f * k * t) * np.exp(-t / q)
            for k, a, q in ((1, 1, .95), (3.0, .22, .3), (6.27, .16, .12), (9.6, .06, .05)) if f * k < 18000)
    return x * adsr(n, d, 0.001, 9, 0.95, 1.0) * 0.75


def marimba(f, d, v, r):
    n = _n(d, 0.6)
    t = np.arange(n) / SR
    q = 0.42 * (260 / f) ** 0.5
    x = np.sin(TAU * f * t) * np.exp(-t / q) + 0.3 * np.sin(TAU * f * 3.93 * t) * np.exp(-t / (q * .25)) + 0.12 * np.sin(TAU * f * 9.2 * t) * np.exp(-t / .02)
    return x * adsr(n, d, 0.001, 9, 0.95, 0.5) * 0.9


def organ(f, d, v, r):
    n = _n(d, 0.12)
    t = np.arange(n) / SR
    x = sum(a * np.sin(TAU * f * k * t + k) for k, a in ((.5, .5), (1, 1), (1.5, .35), (2, .6), (3, .3), (4, .25), (6, .1)) if f * k < 16000)
    ch = 1 + 0.12 * np.sin(TAU * 6.4 * t)
    y = x * adsr(n, d, 0.008, 9, 0.98, 0.1) * 0.36
    return np.stack([y * ch, y * (2 - ch)])


def bass(f, d, v, r):
    n = _n(d, 0.12)
    k = np.arange(1, 13)
    x = additive(f, n, np.abs(np.sin(np.pi * k * .22)) / k ** 1.25, 1.5 / (1 + .35 * (k - 1)), 0.0001, r)
    return np.tanh((x + 0.6 * np.sin(TAU * f * np.arange(n) / SR)) * 1.1) * adsr(n, d, 0.004, 9, 0.9, 0.1)


def synthbass(f, d, v, r):
    n = _n(d, 0.08)
    t = np.arange(n) / SR
    s = saw(f * t, f) * .6 + pulse(f * 1.004 * t, f, .5) * .4
    e = np.exp(-t / 0.14) * (0.4 + 0.6 * v)
    y = lowpass(s, 260 + f) * (1 - e) + lowpass(s, 2600) * e + 0.5 * np.sin(TAU * f * t)
    return np.tanh(y * 1.2) * adsr(n, d, 0.003, 0.6, 0.75, 0.07)


def sub(f, d, v, r):
    n = _n(d, 0.12)
    return np.tanh(np.sin(TAU * phase_of(f, n, bend=5)) * 1.6) * adsr(n, d, 0.006, 1.6, 0.6, 0.12)


def distguitar(f, d, v, r):
    n = _n(d, 0.12)
    x = _plucked(f, d, r, 0.15, 0.8, 3.2, 20, 0.0001, 0.12)[:n]
    x = np.pad(x, (0, n - len(x)))
    y = np.tanh(highpass(x, 90) * 9)
    return highpass(lowpass(y, 3600, 3), 80) * adsr(n, d, 0.002, 9, 0.95, 0.1) * 0.6


INSTRUMENTS = {k: globals()[k] for k in (
    "piano epiano guitar pluck guzheng pipa erhu flute violin strings stacc pad choir brass supersaw synthlead "
    "square pulse25 triangle bell musicbox marimba organ bass synthbass sub distguitar").split()}
GM = dict(piano=0, epiano=4, guitar=24, pluck=84, guzheng=107, pipa=105, erhu=110, flute=73, violin=40, strings=48,
          stacc=45, pad=89, choir=52, brass=61, supersaw=81, synthlead=81, square=80, pulse25=80, triangle=80, bell=14,
          musicbox=10, marimba=12, organ=16, bass=33, synthbass=38, sub=39, distguitar=30)
# 各音色實際響度不同，先拉到差不多，寫樂譜時 volume 才有意義
LEVEL = {}


def calibrate(name):
    if name not in LEVEL:
        r = np.random.default_rng(1)
        f = 65.4 if name in ("bass", "synthbass", "sub") else 330.0
        y = np.atleast_2d(INSTRUMENTS[name](f, 0.8, 0.8, r))[:, : int(.8 * SR)]
        LEVEL[name] = 0.16 / max(np.sqrt(np.mean(y ** 2)), 1e-6)
    return LEVEL[name]


# ---------- 鼓 ----------
def _noise(r, n, lo, hi):
    return highpass(lowpass(r.standard_normal(n), hi), lo)


def drum(name, kit, r):
    def T(s):
        return np.arange(int(s * SR)) / SR
    soft = kit == "lofi"
    if kit == "chip":
        if name == "kick":
            t = T(.14); return np.sign(np.sin(TAU * np.cumsum(50 + 260 * np.exp(-t / .02)) / SR)) * np.exp(-t / .05) * .7
        L = {"snare": (.14, .05, 1), "clap": (.12, .04, 1), "hat": (.04, .012, 1), "openhat": (.16, .06, 1), "crash": (.7, .25, 2)}.get(name, (.08, .03, 3))
        t = T(L[0]); return np.repeat(np.sign(r.standard_normal(len(t) // L[2] + 1)), L[2])[:len(t)] * np.exp(-t / L[1]) * (.25 if "hat" in name else .5)
    if name == "kick":
        if kit == "808":
            t = T(.9); return np.tanh(np.sin(TAU * np.cumsum(46 + 130 * np.exp(-t / .03)) / SR) * 1.5) * np.exp(-t / .32)
        if kit == "orch":
            t = T(1.6); return (np.sin(TAU * np.cumsum(48 + 40 * np.exp(-t / .05)) / SR) * np.exp(-t / .45) + _noise(r, len(t), 40, 500) * np.exp(-t / .06) * 1.2)
        top, dec = (180, .14) if kit == "edm" else (110, .13)
        t = T(.45); x = np.sin(TAU * np.cumsum(47 + top * np.exp(-t / .025)) / SR) * np.exp(-t / dec)
        x += _noise(r, len(t), 1500, 6000) * np.exp(-t / .003) * (.1 if soft else .5)
        return np.tanh(x * 1.6) if not soft else lowpass(np.tanh(x * 1.5), 1800)
    if name == "snare":
        if kit == "orch":
            t = T(.5); return _noise(r, len(t), 200, 6000) * np.exp(-t / .11) * .6 + np.sin(TAU * 190 * t) * np.exp(-t / .07) * .4
        t = T(.35); d = .09 if soft else .11
        x = _noise(r, len(t), 700, 5500 if soft else 11000) * np.exp(-t / d) * .75
        x += (np.sin(TAU * 188 * t) + .6 * np.sin(TAU * 331 * t)) * np.exp(-t / .05) * .6
        return x * .85
    if name == "clap":
        t = T(.3); e = sum(np.where(t >= o, np.exp(-(t - o) / .007), 0) for o in (0, .011, .022)) + np.where(t >= .03, np.exp(-(t - .03) / .075), 0)
        return _noise(r, len(t), 800, 6500) * e * .6
    if name in ("hat", "openhat", "ride", "crash", "shaker"):
        ln, dec, lo, g = {"hat": (.09, .022, 7000, .5), "openhat": (.4, .13, 6500, .45), "ride": (.9, .3, 5000, .22), "crash": (2.2, .7, 3200, .5), "shaker": (.12, .035, 5500, .4)}[name]
        t = T(ln); x = _noise(r, len(t), lo, 9500 if soft else 16000)
        if name != "shaker":
            m = sum(np.sign(np.sin(TAU * q * t + r.random() * 6)) for q in (3170, 4130, 5270, 6410, 7230, 8110))
            x = x * .7 + highpass(m, lo) * .22
        e = np.exp(-t / dec)
        if name == "shaker":
            e = np.minimum(t / .02, 1) * np.exp(-np.maximum(t - .02, 0) / .03)
        return x * e * g * (1.0 if name != "ride" else 1.3)
    if name == "rim":
        t = T(.08); return (np.sin(TAU * 1700 * t) + np.sin(TAU * 820 * t)) * np.exp(-t / .012) * .5
    if name in ("tom", "tomlow"):
        t = T(.6); f = 130 if name == "tom" else 84
        return np.sin(TAU * np.cumsum(f * (1 + .5 * np.exp(-t / .04))) / SR) * np.exp(-t / .17) + _noise(r, len(t), 200, 3000) * np.exp(-t / .02) * .2
    if name == "taiko":
        t = T(1.5); return np.tanh((np.sin(TAU * np.cumsum(62 + 50 * np.exp(-t / .04)) / SR) * np.exp(-t / .38) + _noise(r, len(t), 90, 900) * np.exp(-t / .05) * 1.3) * 1.3)
    if name == "woodblock":
        t = T(.15); return (np.sin(TAU * 930 * t) + .5 * np.sin(TAU * 1480 * t)) * np.exp(-t / .025) * .6
    raise ValueError(f"沒有這個鼓：{name}")


DRUMS = "kick snare clap hat openhat ride crash shaker rim tom tomlow taiko woodblock".split()
DRUM_GM = dict(kick=36, snare=38, clap=39, hat=42, openhat=46, ride=51, crash=49, shaker=70, rim=37, tom=47, tomlow=41, taiko=41, woodblock=76)
DRUM_PAN = dict(hat=.25, openhat=.25, ride=-.3, crash=-.2, shaker=-.35, tom=.2, tomlow=-.2, rim=-.15, woodblock=.3)
DRUM_GAIN = dict(kick=.95, snare=.62, clap=.55, hat=.38, openhat=.36, ride=.5, crash=.4, shaker=.4, rim=.45, tom=.6, tomlow=.65, taiko=.85, woodblock=.45)


# ---------- 空間與母帶 ----------
def reverb(x, seconds=1.8, damp=4500, seed=7):
    r = np.random.default_rng(seed)
    n = int(seconds * SR)
    t = np.arange(n) / SR
    ir = r.standard_normal((2, n)) * np.exp(-t * 6.9 / seconds)
    ir = highpass(lowpass(ir, damp, 1), 180, 1)
    ir[:, : int(.012 * SR)] = 0
    ir /= np.sqrt((ir ** 2).sum(axis=1, keepdims=True))
    m = 1 << int(np.ceil(np.log2(x.shape[1] + n)))
    return np.fft.irfft(np.fft.rfft(x, m) * np.fft.rfft(ir, m), m)[:, : x.shape[1]]


def delay(x, sec, fb=0.38, taps=5):
    out = np.zeros_like(x)
    k = int(sec * SR)
    for i in range(1, taps + 1):
        if k * i >= x.shape[1]:
            break
        y = x[:, : x.shape[1] - k * i] * fb ** (i - 1)
        out[:, k * i:] += y[::-1] if i % 2 else y
    return lowpass(out, 3800, 1)


def lufs(x):
    n = x.shape[1]
    m = 1 << int(np.ceil(np.log2(n)))
    f = np.maximum(np.fft.rfftfreq(m, 1 / SR), 1e-3)
    s = (f / 1700) ** 4
    g = np.sqrt((1 + 2.51 * s) / (1 + s)) * f * f / (f * f + 38 * 38)
    y = np.fft.irfft(np.fft.rfft(x, m) * g, m)[:, :n]
    w, h = int(.4 * SR), int(.1 * SR)
    c = np.cumsum(np.pad((y ** 2).sum(axis=0), (1, 0)))
    if n <= w:
        p = np.array([c[-1] / n])
    else:
        i = np.arange(0, n - w, h)
        p = (c[i + w] - c[i]) / w
    l = -0.691 + 10 * np.log10(np.maximum(p, 1e-12))
    p = p[l > -70]
    if not len(p):
        return -99.0
    rel = -0.691 + 10 * np.log10(p.mean()) - 10
    p2 = p[(-0.691 + 10 * np.log10(p)) > rel]
    return float(-0.691 + 10 * np.log10((p2 if len(p2) else p).mean()))


def limit(x, ceil=0.84):
    b = 64
    n = x.shape[1]
    m = int(np.ceil(n / b))
    pk = np.abs(np.pad(x, ((0, 0), (0, m * b - n)))).max(axis=0).reshape(m, b).max(axis=1)
    g = np.minimum(1, ceil / np.maximum(pk, 1e-9))
    k = 24
    w = np.lib.stride_tricks.sliding_window_view(np.pad(g, (k, k), mode="edge"), 2 * k + 1).min(axis=1)
    w = np.convolve(np.pad(w, (k // 2, k // 2), mode="edge"), np.ones(k + 1) / (k + 1), "valid")[:m]
    return np.clip(x * np.interp(np.arange(n), np.arange(m) * b + b / 2, w), -ceil, ceil)


def shelf(x, fc, db):
    """高頻架式等化：fc 以上加減 db。"""
    n = x.shape[-1]
    m = 1 << int(np.ceil(np.log2(n + 2048)))
    r = (np.fft.rfftfreq(m, 1 / SR) / fc) ** 2
    return np.fft.irfft(np.fft.rfft(x, m) * np.sqrt((1 + 10 ** (db / 10) * r) / (1 + r)), m)[..., :n]


def master(x, target=-14.0, air=0.0):
    x = highpass(x, 28)
    if air:
        x = shelf(x, 3200, air)
    for _ in range(3):
        x = x * 10 ** (np.clip(target - lufs(x), -40, 40) / 20)
        x = limit(np.tanh(x * 0.9) / 0.9 if np.abs(x).max() > 1 else x)
    return x
