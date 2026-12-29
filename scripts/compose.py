"""作曲與算圖：樂譜 JSON -> 聲音；也能只給風格就自動寫出整首純音樂。不需要顯示卡、不用連網。"""
import json, re, struct
from pathlib import Path
import numpy as np
import synth
from common import MusicError, SR, encode, ffmpeg, fresh, outdir, safe, save_wav

PC = dict(C=0, D=2, E=4, F=5, G=7, A=9, B=11)
NAMES = "C C# D Eb E F F# G Ab A Bb B".split()
MODES = dict(major=[0, 2, 4, 5, 7, 9, 11], minor=[0, 2, 3, 5, 7, 8, 10], dorian=[0, 2, 3, 5, 7, 9, 10], mixolydian=[0, 2, 4, 5, 7, 9, 10],
             lydian=[0, 2, 4, 6, 7, 9, 11], phrygian=[0, 1, 3, 5, 7, 8, 10])
QUAL = {"": [0, 4, 7], "maj": [0, 4, 7], "m": [0, 3, 7], "min": [0, 3, 7], "5": [0, 7], "7": [0, 4, 7, 10], "maj7": [0, 4, 7, 11], "M7": [0, 4, 7, 11],
        "m7": [0, 3, 7, 10], "6": [0, 4, 7, 9], "m6": [0, 3, 7, 9], "9": [0, 4, 7, 10, 14], "maj9": [0, 4, 7, 11, 14], "m9": [0, 3, 7, 10, 14],
        "add9": [0, 4, 7, 14], "madd9": [0, 3, 7, 14], "sus2": [0, 2, 7], "sus4": [0, 5, 7], "7sus4": [0, 5, 7, 10], "dim": [0, 3, 6],
        "dim7": [0, 3, 6, 9], "m7b5": [0, 3, 6, 10], "aug": [0, 4, 8], "13": [0, 4, 7, 10, 21]}
REG = dict(bass=2, synthbass=2, sub=1)


def pitch(s):
    m = re.fullmatch(r"([A-Ga-g])([#b]*)(-?\d)", s)
    if not m:
        raise MusicError(f"看不懂的音符：{s}（正確寫法例如 C4、F#5、Bb3）")
    return PC[m[1].upper()] + m[2].count("#") - m[2].count("b") + 12 * (int(m[3]) + 1)


def chord(s):
    m = re.fullmatch(r"([A-G][#b]?)([^/]*)(?:/([A-G][#b]?))?", s.strip())
    if not m or m[2] not in QUAL:
        raise MusicError(f"看不懂的和弦：{s}（可用：{' '.join('C' + q for q in QUAL if q)}，也可以寫 C/E）")
    rc = lambda n: (PC[n[0]] + n.count("#") - n[1:].count("b")) % 12
    root = rc(m[1])
    return root, [(root + i) for i in QUAL[m[2]]], rc(m[3]) if m[3] else root


def parse_key(k):
    p = str(k).split()
    m = re.fullmatch(r"([A-Ga-g])([#b]?)", p[0]) if p else None
    if not m or (len(p) > 1 and p[1].lower() not in MODES):
        raise MusicError(f"看不懂的調性：{k}（例如 C major、A minor、D dorian）")
    return (PC[m[1].upper()] + (m[2] == "#") - (m[2] == "b")) % 12, (p[1].lower() if len(p) > 1 else "major")


# ---------- 伴奏型態（單位：拍） ----------
def _p(s):
    return [tuple(map(float, x.split(","))) for x in s.split()]


CHORD_PAT = dict(hold=None, quarter=_p("0,.9 1,.9 2,.9 3,.9"), pulse8=[(i / 2, .42) for i in range(8)], offbeat=[(i + .5, .38) for i in range(4)],
                 stab=_p("0,.4 .75,.3 1.5,.4 2.75,.3 3.5,.35"), charleston=_p("0,1.2 1.5,.5"), lofi=_p("0,1.4 1.5,1.2 3,.9"),
                 strum=_p("0,.95 1,.45 1.5,.95 2.5,.45 3,.45 3.5,.45"), city=_p("0,.7 .75,.4 1.5,.3 2,.45 2.75,.7 3.5,.3"), halves=_p("0,1.95 2,1.95"),
                 power=[(i / 2, .46) for i in range(8)])
ARP = dict(arp8=(.5, [0, 1, 2, 3, 2, 1, 2, 3]), arp16=(.25, [0, 1, 2, 3]), broken=(.5, [0, 2, 1, 2]), fall8=(.5, [3, 2, 1, 0]), ost16=(.25, [0, 0, 2, 0, 1, 0, 2, 1]), wide=(1, [0, 2, 3, 2]))
BASS_PAT = dict(root=_p("0,3.9,0"), half=_p("0,1.9,0 2,1.9,0"), quarter=[(i, .85, 0) for i in range(4)], eighth=[(i / 2, .45, 0) for i in range(8)],
                octave=[(i / 2, .4, 12 * (i % 2)) for i in range(8)], offbeat=[(i + .5, .42, 0) for i in range(4)], lofi=_p("0,1.3,0 1.5,.4,0 2,1.2,7 3.5,.4,12"),
                city=_p("0,.7,0 .75,.2,12 1.5,.4,0 2,.45,7 2.75,.2,12 3,.4,10 3.5,.4,12"), sync=_p("0,.7,0 .75,.7,0 1.5,.45,0 2.5,.45,0 3,.45,7 3.5,.4,12"),
                pulse16=[(i / 4, .2, 0) for i in range(16)], walk=[(0, .9, 0), (1, .9, 1), (2, .9, 2), (3, .9, 3)], long808=_p("0,1.6,0 2.5,.9,0 3.5,.4,12"))
DRUM_PAT = {
    "lofi": ("lofi", dict(kick="x..o......x.....", snare="....x..o....x...", hat="x.o.x.oox.o.x.o.")),
    "pop": ("acoustic", dict(kick="x.......x.x.....", snare="....x.......x...", hat="x.o.x.o.x.o.x.o.")),
    "house": ("edm", dict(kick="x...x...x...x...", clap="....x.......x...", openhat="..x...x...x...x.", shaker="o.oxo.oxo.oxo.ox")),
    "synthwave": ("edm", dict(kick="x...x...x...x...", snare="....X.......X...", hat="x.o.x.o.x.o.x.o.")),
    "trap": ("808", dict(kick="x.....x...x.....", clap="........X.......", hat="x.x.x.x.x.xxx.x.", rim="...o......o.....")),
    "rock": ("acoustic", dict(kick="x.x.....x.x.....", snare="....X.......X...", hat="X.x.X.x.X.x.X.x.")),
    "jazz": ("acoustic", dict(kick="o.......o.......", ride="x...x.x.x...x.x.", rim="....o.......o...")),
    "city": ("acoustic", dict(kick="x..x..x...x..x..", snare="....X..o....X..o", hat="xoxoxoxoxoxoxoxo")),
    "chip": ("chip", dict(kick="x.....x.x.......", snare="....x.......x.x.", hat="x.x.x.x.x.x.x.x.")),
    "epic": ("orch", dict(taiko="x..o..o.x..o..xx", kick="x.......o.......", snare="..o...o...o.o.oo")),
    "cute": ("acoustic", dict(kick="x.......x.......", woodblock="..x...x...x..xx.", shaker="o.o.x.o.o.o.x.o.", clap="....o.......o...")),
    "soft": ("lofi", dict(kick="x.......o.......", rim="....x.......x...", shaker="o.x.o.x.o.x.o.x.")),
    "tension": ("orch", dict(kick="X.....x.........", tomlow="..........o.o.oo")),
}
BUILD = "x...x...x.x.xxxx"


# ---------- 樂譜 -> 音符 ----------
def expand(score):
    """回傳 (每軌音符, 鼓點, 總拍數)。音符 = (開始拍, 長度拍, 音高, 力度)"""
    if not score.get("sections") or not score.get("tracks"):
        raise MusicError("樂譜裡要有 tracks（用哪些樂器）和 sections（段落）")
    bpb = int(score.get("beats_per_bar", 4))
    rng = np.random.default_rng(int(score.get("seed", 1)))
    notes = {t["name"]: [] for t in score["tracks"]}
    drums, pos, center = [], 0.0, {}
    for si, sec in enumerate(score["sections"]):
        chs = sec.get("chords") or ["C"] * int(sec.get("bars", 4))
        for _rep in range(int(sec.get("repeat", 1))):
            start, en = pos, float(sec.get("energy", .75))
            segs = []
            for bi, bar in enumerate(chs):
                parts = bar.split()
                for pi, c in enumerate(parts):
                    segs.append((start + bi * bpb + pi * bpb / len(parts), bpb / len(parts), chord(c)))
            pos += bpb * len(chs)
            for t in score["tracks"]:
                nm, role = t["name"], t.get("role", "melody")
                if t.get("instrument") not in synth.INSTRUMENTS:
                    raise MusicError(f"沒有這個樂器：{t.get('instrument')}（可用：{' '.join(synth.INSTRUMENTS)}）")
                if "play" in sec and nm not in sec["play"] or nm in sec.get("mute", []):
                    continue
                given = (sec.get("notes") or {}).get(nm)
                v0 = .55 + .35 * en
                octv = int(t.get("octave", REG.get(t["instrument"], 4)))
                if given:
                    p = start
                    for tok in given.replace("|", " ").split():
                        try:
                            a, d = tok.split(":")
                            d = float(d)
                        except ValueError:
                            raise MusicError(f"音符要寫成 音高:拍數，例如 E5:1 或 R:0.5，看不懂：{tok}")
                        if a.upper() != "R" and p < pos:
                            for q in a.split("+"):
                                notes[nm].append((p, min(d, pos - p) * .96, pitch(q), v0 + (.08 if (p - start) % bpb == 0 else 0)))
                        p += d
                    continue
                if role == "melody":
                    continue
                pat = sec.get("patterns", {}).get(nm) or t.get("pattern") or ("root" if role == "bass" else "hold")
                for s0, ln, (root, tones, low) in segs:
                    if role == "bass":
                        base = 12 * (octv + 1) + low
                        if base - 12 * (octv + 1) > 7:
                            base -= 12
                        if pat not in BASS_PAT:
                            raise MusicError(f"沒有這個貝斯型態：{pat}（可用：{' '.join(BASS_PAT)}）")
                        for o, d, st in BASS_PAT[pat]:
                            if o < ln:
                                if pat == "walk":
                                    st = [0, tones[1] - root, tones[min(2, len(tones) - 1)] - root, 12 - 1 if rng.random() < .5 else 2][int(st)]
                                notes[nm].append((s0 + o, min(d, ln - o), base + st, v0 + (.08 if o == 0 else 0)))
                        continue
                    c = center.setdefault(nm, 12 * (octv + 1) + 2)
                    if pat == "power":
                        b = 12 * (octv + 1) + root - (12 if root > 7 else 0)
                        vo = [b, b + 7, b + 12]
                    else:                           # 選離上一個和弦最近的排列，聽起來才順
                        vo = sorted({int(x + 12 * round((12 * (octv + 1) + 2 - x) / 12)) for x in tones})
                        best = min((sorted([v + 12 for v in vo[:k]] + vo[k:]) for k in range(len(vo))), key=lambda w: abs(np.mean(w) - c))
                        vo, center[nm] = best, .6 * c + .4 * float(np.mean(best))
                    if pat in ARP:
                        st, order = ARP[pat]
                        ladder = vo + [v + 12 for v in vo]
                        for i in range(int(round(ln / st))):
                            notes[nm].append((s0 + i * st, st * 1.7 if t["instrument"] in ("piano", "guitar", "guzheng", "musicbox", "bell") else st * .9, ladder[order[i % len(order)]], v0 - .08 + (.1 if i % 4 == 0 else 0)))
                        continue
                    if pat not in CHORD_PAT:
                        raise MusicError(f"沒有這個和弦型態：{pat}（可用：{' '.join([*CHORD_PAT, *ARP])}）")
                    for k, (o, d) in enumerate(CHORD_PAT[pat] or [(0, ln * .99)]):
                        if o < ln:
                            roll = .025 if t["instrument"] in ("guitar", "guzheng", "epiano", "piano") else 0
                            for j, q in enumerate(vo):
                                notes[nm].append((s0 + o + j * roll, min(d, ln - o), q, v0 - .06 * (k % 2)))
            dr = sec.get("drums", score.get("drums"))
            if dr:
                if isinstance(dr, str):
                    if dr not in DRUM_PAT:
                        raise MusicError(f"沒有這個鼓型：{dr}（可用：{' '.join(DRUM_PAT)}）")
                    kit, pats = DRUM_PAT[dr]
                else:
                    kit, pats = dr.get("kit", "acoustic"), {k: v for k, v in dr.items() if k != "kit"}
                n16 = bpb * 4
                for b in range(len(chs)):
                    fill = sec.get("fill") and b == len(chs) - 1
                    for nm, pt in pats.items():
                        if nm not in synth.DRUMS:
                            raise MusicError(f"沒有這個鼓：{nm}（可用：{' '.join(synth.DRUMS)}）")
                        seq = pt.replace(" ", "")
                        L = len(seq)
                        for i in range(n16):
                            ch = seq[(b * n16 + i) % L]
                            if ch in ".-" or fill and i >= n16 - 4 and nm not in ("kick", "taiko"):
                                continue
                            drums.append((start + b * bpb + i / 4, nm, kit, {"X": 1, "x": .8, "o": .42}.get(ch, .8) * (.72 + .28 * en)))
                    if fill:
                        for i, (nm, v) in enumerate((("snare", .6), ("snare", .7), ("tom", .8), ("tomlow", .9))):
                            drums.append((start + (b + 1) * bpb - 1 + i / 4, nm if kit != "orch" else "taiko", kit, v))
                if sec.get("crash", si > 0 and en >= .8) and kit not in ("lofi",):
                    drums.append((start, "crash", kit, .8))
    return notes, drums, pos


def warp(score):
    s, u = float(score.get("swing", 0)), float(score.get("swing_unit", .5))
    spb = 60 / float(score["bpm"])

    def f(b):
        if s:
            q, x = divmod(b, 2 * u)
            b = q * 2 * u + (x * (1 + s) if x < u else u * (1 + s) + (x - u) * (1 - s))
        return b * spb
    return f


def render(score, seconds=None):
    """回傳 (立體聲陣列, 分軌 dict)"""
    if not 30 <= float(score.get("bpm", 100)) <= 260:
        raise MusicError("速度 bpm 要在 30 到 260 之間")
    score.setdefault("bpm", 100)
    notes, drums, beats = expand(score)
    T = warp(score)
    loop = bool(score.get("loop"))
    body = beats * 60 / float(score["bpm"])
    if body > 600:
        raise MusicError("一次最長 10 分鐘，請縮短樂譜")
    N, tail = int(round(body * SR)), int(3.5 * SR)
    total = N + tail
    rng = np.random.default_rng(int(score.get("seed", 1)) + 99)
    kicks = sorted({T(b) for b, nm, *_ in drums if nm in ("kick", "taiko")})
    stems, sends, echo = {}, np.zeros((2, total)), np.zeros((2, total))

    def put(buf, x, at):
        i = int(at * SR)
        if i < 0:
            x, i = x[..., -i:], 0
        n = min(x.shape[-1], total - i)
        if n > 0:
            buf[:, i:i + n] += x[..., :n]

    for t in score["tracks"]:
        ev = notes[t["name"]]
        if not ev:
            continue
        inst, buf, cache = t["instrument"], np.zeros((2, total)), {}
        fn, lvl = synth.INSTRUMENTS[inst], synth.calibrate(inst)
        chip = inst in ("square", "pulse25", "triangle")
        for b, d, q, v in ev:
            v = float(np.clip(v + (0 if chip else rng.normal(0, .035)), .15, 1))
            at = T(b) + (0 if chip else abs(rng.normal(0, .004)))
            dur = max(.05, T(b + d) - T(b))
            k = (q, round(dur, 2), round(v * 6))
            if k not in cache:
                cache[k] = fn(440 * 2 ** ((q - 69) / 12), k[1], max(k[2], 1) / 6, rng)
            put(buf, np.atleast_2d(cache[k]) * lvl * v ** 1.3, at)
        if t.get("drive"):
            g = 1 + 6 * float(t["drive"])
            buf = np.tanh(buf * g) / g ** .7
        if t.get("lowpass"):
            buf = synth.lowpass(buf, float(t["lowpass"]))
        role = t.get("role")
        hp = t.get("highpass", 0 if role == "bass" else 140)
        if hp:
            buf = synth.highpass(buf, float(hp))
        duck = float(t.get("duck", .22 if role == "bass" else 0))
        if duck and kicks:
            env = np.ones(total)
            m = int(.26 * SR)
            shape = 1 - duck * (1 - np.linspace(0, 1, m) ** .7)
            for k in kicks:
                i = int(k * SR)
                e = env[i:i + m]
                np.minimum(e, shape[:len(e)], out=e)
            buf *= env
        p = (float(t.get("pan", 0)) + 1) * np.pi / 4
        buf *= float(t.get("volume", .8)) * np.array([[np.cos(p)], [np.sin(p)]]) * 1.414
        sends += buf * float(t.get("reverb", 0 if role == "bass" else .22))
        echo += buf * float(t.get("delay", 0))
        stems[t["name"]] = buf
    if drums:
        buf, cache, wet = np.zeros((2, total)), {}, float(score.get("drum_reverb", .07))
        for b, nm, kit, v in drums:
            for_k = (nm, kit)
            cache.setdefault(for_k, [synth.drum(nm, kit, rng) for _ in range(3)])
            p = (synth.DRUM_PAN.get(nm, 0) + 1) * np.pi / 4
            hit = cache[for_k][rng.integers(3)] * v * synth.DRUM_GAIN[nm] * float(score.get("drum_volume", 1)) * np.array([[np.cos(p)], [np.sin(p)]]) * 1.2
            put(buf, hit, T(b) + (0 if kit in ("chip", "edm", "808") else abs(rng.normal(0, .003))))
        sends += buf * wet
        stems["drums"] = buf
    if not stems:
        raise MusicError("這份樂譜沒有任何聲音")
    if echo.any():
        stems["echo"] = synth.delay(echo, .75 * 60 / float(score["bpm"]))
        sends += stems["echo"] * .2
    stems["reverb"] = synth.reverb(sends, float(score.get("reverb_seconds", 1.8)))
    if score.get("vinyl"):
        r = np.random.default_rng(5)
        c = np.zeros((2, total))
        for i in r.integers(0, N, int(N / SR * 9)):
            c[:, i:i + 40] += r.normal(0, .035) * np.exp(-np.arange(min(40, total - i)) / 6)
        c += synth.bands(r.standard_normal((2, total)), [(900, 700, .012)])
        stems["vinyl"] = c
    if loop:                                                        # 尾音疊回開頭，循環時才沒有斷點
        for k, x in stems.items():
            y = x[:, :N].copy()
            m = min(tail, N)
            y[:, :m] += x[:, N:N + m]
            stems[k] = y
    mix = sum(stems.values())
    if score.get("tape"):
        mix = synth.lowpass(np.tanh(mix * 1.3) / 1.3, 7500, 1)
    mix = synth.master(mix, float(score.get("loudness", -14)), 0 if score.get("tape") else float(score.get("air", 4)))
    if not loop:
        end = min(int(seconds * SR), mix.shape[1]) if seconds else N + int(2.5 * SR)
        mix = mix[:, :end].copy()
        f = min(int(1.6 * SR), end // 4)
        mix[:, -f:] *= np.cos(np.linspace(0, np.pi / 2, f)) ** 2
    return mix, stems


def midi(score, path):
    """輸出 MIDI，可以丟進任何編曲軟體改。"""
    notes, drums, _ = expand(score)
    vl = lambda n: bytes([*(0x80 | (n >> s) & 0x7F for s in (21, 14, 7) if n >> s), n & 0x7F])
    trk = lambda ev: b"MTrk" + struct.pack(">I", len(ev)) + ev
    out = [trk(b"\0\xff\x51\x03" + int(6e7 / float(score["bpm"])).to_bytes(3, "big") + b"\0\xff\x2f\0")]
    rows = [(i if i < 9 else i + 1, synth.GM[t["instrument"]], t["name"], notes[t["name"]]) for i, t in enumerate(score["tracks"][:15])]
    rows.append((9, 0, "drums", [(b, .2, synth.DRUM_GM[n], v) for b, n, _, v in drums]))
    for ch, prog, nm, ev in rows:
        if not ev:
            continue
        m = []
        for b, d, q, v in ev:
            q, v = int(np.clip(q, 0, 127)), int(np.clip(v * 115, 1, 127))
            m += [(int(b * 480), 1, bytes([0x90 | ch, q, v])), (int((b + d) * 480), 0, bytes([0x80 | ch, q, 0]))]
        nb = nm.encode("utf-8")[:100]
        e, last = b"\0\xff\x03" + vl(len(nb)) + nb + bytes([0, 0xC0 | ch, prog]), 0
        for tm, _, msg in sorted(m):
            e += vl(tm - last) + msg
            last = tm
        out.append(trk(e + b"\0\xff\x2f\0"))
    Path(path).write_bytes(b"MThd" + struct.pack(">IHHH", 6, 1, len(out), 480) + b"".join(out))


# ---------- 自動作曲 ----------
def _t(name, inst, role, layer, vol=.8, **k):
    return dict(name=name, instrument=inst, role=role, layer=layer, volume=vol, **k)


STYLES = {
    "lofi": dict(zh="放鬆、讀書、咖啡廳", bpm=(72, 86), mode="major", ext="9", drums="lofi", swing=.22, swing_unit=.25, vinyl=True, tape=True, density="mid", a=[[4, 3, 6, 2], [2, 5, 1, 6], [1, 6, 2, 5]], b=[[4, 5, 3, 6], [6, 5, 4, 1]],
                 tracks=[_t("keys", "epiano", "chords", 1, .8, pattern="lofi", reverb=.25), _t("bass", "bass", "bass", 2, .75, pattern="lofi"), _t("lead", "guitar", "melody", 3, .62, octave=5, reverb=.35, delay=.18), _t("pad", "pad", "chords", 4, .28, octave=4, reverb=.4)]),
    "pop": dict(zh="流行、明亮、廣告", bpm=(100, 122), mode="major", ext="", drums="pop", density="mid", a=[[1, 5, 6, 4], [6, 4, 1, 5]], b=[[4, 5, 3, 6], [4, 1, 5, 6]],
                tracks=[_t("piano", "piano", "chords", 1, .72, pattern="strum"), _t("bass", "bass", "bass", 2, .8, pattern="sync"), _t("lead", "synthlead", "melody", 3, .55, octave=5, delay=.2, reverb=.3), _t("gtr", "guitar", "chords", 2, .42, pattern="arp8", pan=.45), _t("pad", "strings", "chords", 4, .34, octave=4, reverb=.4)]),
    "cinematic": dict(zh="史詩、預告片、大場面", bpm=(84, 104), mode="minor", ext="", drums="epic", density="sparse", rv=3.2, a=[[1, 6, 3, 7], [1, 4, 6, 5]], b=[[6, 7, 1, 1], [4, 6, 1, 7]],
                      tracks=[_t("ost", "stacc", "chords", 1, .6, pattern="ost16", octave=3, reverb=.3), _t("low", "strings", "bass", 1, .7, pattern="root", octave=2, reverb=.25), _t("brass", "brass", "melody", 3, .72, octave=4, reverb=.45), _t("choir", "choir", "chords", 4, .46, reverb=.5), _t("str", "strings", "chords", 2, .42, octave=4, reverb=.45)]),
    "chiptune": dict(zh="8-bit、復古電玩", bpm=(132, 156), mode="major", ext="", drums="chip", density="busy", rv=.5, a=[[1, 5, 6, 4], [1, 4, 5, 5], [6, 4, 5, 1]], b=[[4, 5, 6, 6], [6, 5, 4, 5]],
                     tracks=[_t("lead", "square", "melody", 2, .62, octave=5, reverb=.04, delay=.12), _t("arp", "pulse25", "chords", 1, .34, pattern="arp16", octave=5, reverb=.04, pan=.3), _t("bass", "triangle", "bass", 1, .8, pattern="octave", octave=2, highpass=0)]),
    "edm": dict(zh="電子舞曲、派對、運動", bpm=(124, 130), mode="minor", ext="", drums="house", density="mid", a=[[6, 4, 1, 5], [1, 6, 3, 7]], b=[[4, 6, 1, 7], [6, 7, 1, 1]],
                tracks=[_t("pluck", "pluck", "chords", 1, .55, pattern="arp16", octave=4, delay=.25), _t("bass", "synthbass", "bass", 2, .8, pattern="offbeat", duck=.6), _t("super", "supersaw", "chords", 3, .5, pattern="stab", duck=.6, reverb=.3), _t("lead", "synthlead", "melody", 4, .5, octave=5, delay=.25, reverb=.3, duck=.3), _t("sub", "sub", "bass", 3, .5, pattern="half", duck=.8)]),
    "ambient": dict(zh="冥想、睡眠、太空", bpm=(58, 72), mode="lydian", ext="9", drums=None, density="sparse", rv=4.5, a=[[1, 2, 1, 5], [1, 3, 4, 1]], b=[[6, 2, 4, 1]],
                    tracks=[_t("pad", "pad", "chords", 1, .7, reverb=.6), _t("low", "sub", "bass", 2, .3, pattern="root", octave=2), _t("bell", "bell", "melody", 2, .34, octave=5, reverb=.7, delay=.4), _t("choir", "choir", "chords", 4, .24, octave=4, reverb=.7)]),
    "rock": dict(zh="搖滾、熱血、戰鬥", bpm=(128, 160), mode="minor", ext="", drums="rock", density="mid", a=[[1, 6, 7, 1], [1, 7, 6, 7]], b=[[6, 7, 1, 1], [6, 3, 7, 1]],
                 tracks=[_t("gtr", "distguitar", "chords", 1, .5, pattern="power", octave=2, pan=-.55, drive=.35), _t("gtr2", "distguitar", "chords", 2, .5, pattern="power", octave=2, pan=.55, drive=.4), _t("bass", "bass", "bass", 2, .8, pattern="eighth", drive=.2), _t("lead", "distguitar", "melody", 3, .55, octave=4, delay=.25, reverb=.3), _t("organ", "organ", "chords", 4, .3, octave=4)]),
    "jazz": dict(zh="爵士、酒吧、優雅", bpm=(108, 132), mode="major", ext="9", drums="jazz", swing=.33, swing_unit=.5, density="mid", a=[[2, 5, 1, 6], [1, 6, 2, 5]], b=[[4, 3, 2, 5], [3, 6, 2, 5]],
                 tracks=[_t("piano", "piano", "chords", 1, .6, pattern="charleston", pan=-.2), _t("bass", "bass", "bass", 1, .85, pattern="walk"), _t("lead", "epiano", "melody", 2, .72, octave=5, reverb=.25)]),
    "citypop": dict(zh="City Pop、夜晚兜風", bpm=(104, 116), mode="major", ext="7", drums="city", density="mid", a=[[4, 5, 3, 6], [4, 3, 2, 5]], b=[[2, 5, 1, 6], [4, 5, 6, 1]],
                    tracks=[_t("keys", "epiano", "chords", 1, .7, pattern="city"), _t("bass", "bass", "bass", 1, .88, pattern="city"), _t("gtr", "guitar", "chords", 2, .42, pattern="stab", octave=5, pan=.5), _t("brass", "brass", "chords", 4, .4, pattern="stab", reverb=.25), _t("lead", "synthlead", "melody", 3, .52, octave=5, delay=.22, reverb=.3)]),
    "chinese": dict(zh="國風、古風、武俠", bpm=(68, 84), mode="major", ext="add", drums="soft", density="mid", penta=True, rv=2.6, a=[[1, 6, 4, 5], [6, 4, 5, 6]], b=[[4, 5, 3, 6], [2, 3, 6, 6]],
                    tracks=[_t("zheng", "guzheng", "chords", 1, .62, pattern="arp8", reverb=.35, pan=-.25), _t("low", "strings", "bass", 2, .42, pattern="root", octave=2), _t("lead", "erhu", "melody", 3, .66, octave=5, reverb=.42), _t("dizi", "flute", "melody", 4, .3, octave=5, reverb=.5, pan=.3), _t("pad", "strings", "chords", 2, .3, octave=4, reverb=.45)]),
    "synthwave": dict(zh="80 年代、賽車、霓虹", bpm=(96, 114), mode="minor", ext="", drums="synthwave", density="mid", a=[[1, 6, 3, 7], [6, 7, 1, 1]], b=[[4, 6, 7, 1], [6, 3, 7, 1]],
                      tracks=[_t("bass", "synthbass", "bass", 1, .85, pattern="pulse16", duck=.45), _t("pad", "pad", "chords", 1, .5, duck=.4, reverb=.35), _t("arp", "pluck", "chords", 2, .4, pattern="arp16", octave=5, delay=.3, pan=.3), _t("lead", "synthlead", "melody", 3, .56, octave=5, delay=.3, reverb=.4), _t("super", "supersaw", "chords", 4, .32, reverb=.3)]),
    "trap": dict(zh="陷阱、饒舌伴奏、暗黑", bpm=(68, 78), mode="minor", ext="", drums="trap", density="sparse", a=[[1, 1, 6, 5], [1, 6, 1, 7]], b=[[6, 7, 1, 1], [4, 1, 6, 5]],
                 tracks=[_t("bell", "bell", "chords", 1, .46, pattern="arp8", octave=5, reverb=.4), _t("808", "sub", "bass", 2, .95, pattern="long808", drive=.25), _t("lead", "flute", "melody", 3, .5, octave=5, reverb=.4, delay=.25), _t("pad", "choir", "chords", 4, .3, reverb=.4)]),
    "cute": dict(zh="可愛、輕鬆、搞笑短片", bpm=(108, 128), mode="major", ext="", drums="cute", density="busy", a=[[1, 4, 1, 5], [1, 6, 2, 5]], b=[[4, 1, 2, 5], [6, 3, 4, 5]],
                 tracks=[_t("mar", "marimba", "melody", 1, .72, octave=5), _t("uke", "guitar", "chords", 1, .52, pattern="offbeat", octave=4, pan=.3), _t("bass", "bass", "bass", 2, .7, pattern="half"), _t("bell", "musicbox", "chords", 3, .32, pattern="arp8", octave=5, reverb=.3), _t("fl", "flute", "melody", 4, .28, octave=5, pan=-.3)]),
    "suspense": dict(zh="懸疑、解謎、緊張", bpm=(80, 96), mode="phrygian", ext="", drums="tension", density="sparse", rv=3.4, a=[[1, 2, 1, 7], [1, 1, 6, 5]], b=[[1, 6, 4, 2], [4, 2, 1, 1]],
                     tracks=[_t("pulse", "stacc", "chords", 1, .5, pattern="ost16", octave=3, reverb=.3), _t("low", "sub", "bass", 1, .5, pattern="root", octave=2), _t("pno", "piano", "melody", 2, .55, octave=5, reverb=.55, delay=.2), _t("pad", "pad", "chords", 3, .4, octave=3, reverb=.5), _t("ch", "choir", "chords", 4, .32, reverb=.55)]),
    "piano": dict(zh="鋼琴抒情、感人、回憶", bpm=(66, 82), mode="major", ext="add", drums=None, density="mid", rv=2.6, a=[[1, 5, 6, 4], [6, 4, 1, 5]], b=[[4, 5, 3, 6], [4, 1, 2, 5]],
                  tracks=[_t("left", "piano", "chords", 1, .6, pattern="arp8", octave=3, reverb=.3), _t("lead", "piano", "melody", 1, .85, octave=5, reverb=.35), _t("str", "strings", "chords", 3, .36, octave=4, reverb=.45), _t("cello", "violin", "bass", 4, .4, pattern="root", octave=2, reverb=.4)]),
}
MOODS = {"happy": ("major", 1.05), "sad": ("minor", .9), "calm": (None, .92), "tense": ("minor", 1.05), "epic": ("minor", 1.0), "romantic": ("major", .94), "mysterious": ("dorian", .95), "energetic": (None, 1.1), "dark": ("phrygian", .97)}
CELLS = dict(sparse=[[2, 2], [3, 1], [1.5, 2.5], [-1, 1, 2], [1, 3]], mid=[[1, 1, 2], [1.5, .5, 2], [.5, .5, 1, 2], [1, .5, .5, 1, 1], [-.5, .5, 1, 1, 1], [1.5, 1.5, 1]],
             busy=[[.5, .5, 1, .5, .5, 1], [.75, .75, .5, 1, 1], [.5] * 6 + [1], [1, .5, .5, .5, .5, 1], [-.5, .5, .5, .5, 1, 1]])


def _diatonic(root, scale, deg, ext):
    s = lambda i: scale[i % 7] + 12 * (i // 7)
    d = deg - 1
    iv = [s(d + k) - s(d) for k in (2, 4, 6, 8)]
    q = {(4, 7): "", (3, 7): "m", (3, 6): "dim", (4, 8): "aug", (4, 6): ""}.get((iv[0], iv[1]), "")
    if ext in ("7", "9") and q in ("", "m"):
        seven = {("", 11): "maj7", ("", 10): "7", ("m", 10): "m7"}.get((q, iv[2]), q)
        q = seven.replace("7", "9") if ext == "9" and iv[3] == 14 and seven != "7" else seven
    elif ext == "7" and q == "dim":
        q = "m7b5"
    elif ext == "add" and q == "" and deg in (1, 4):
        q = "add9"
    return NAMES[(root + scale[d]) % 12] + q


def _melody(chs, root, scale, rng, dens, penta, octv, lift=0, final=False):
    """先寫一小節的動機，後面小節重複並變化，聽起來才像一段旋律而不是亂跳。"""
    sc = [x for x in scale if not penta or x in ((0, 2, 4, 7, 9) if 4 in scale else (0, 3, 5, 7, 10))]
    ladder = [12 * (o + 1) + root + x for o in range(octv - 1, octv + 2) for x in sc]
    lo, hi = 12 * (octv + 1) - 3 + lift, 12 * (octv + 1) + 13 + lift
    ladder = [n for n in ladder if lo - 2 <= n <= hi + 2]
    cells = CELLS[dens]
    r1, r2 = (cells[i] for i in rng.choice(len(cells), 2, replace=False))
    steps = [int(x) for x in rng.choice([-2, -1, -1, 1, 1, 2, 0], 12)]
    cur, out = int(len(ladder) * (.4 + .2 * rng.random())), []
    for b, bar in enumerate(chs):
        last = b == len(chs) - 1
        rh = [2, -2] if last and dens != "sparse" else [4] if last else (r2 if b % 4 == 1 else r1)
        if final and last:
            rh = [4]
        p = 0
        parts = bar.split()
        for i, d in enumerate(rh):
            if d < 0:
                out.append(f"R:{-d:g}"); p -= d
                continue
            tones = [x % 12 for x in chord(parts[min(int(p / (4 / len(parts))), len(parts) - 1)])[1][:3]]
            cur += steps[(i + (3 if b % 4 == 2 else 0)) % 12] if (b or i) else 0
            mid = len(ladder) // 2 + (2 if b % 4 == 2 else 0)
            if cur > len(ladder) - 2 or cur < 1:
                cur = mid + int(np.sign(mid - cur))
            if p % 2 == 0 or d >= 1.5:
                near = [j for j, n in enumerate(ladder) if n % 12 in tones]
                if near:
                    cur = min(near, key=lambda j: (abs(j - cur), abs(j - mid)))
            n = ladder[int(np.clip(cur, 0, len(ladder) - 1))]
            out.append(f"{NAMES[n % 12]}{n // 12 - 1}:{d:g}")
            p += d
        out.append("|")
    return " ".join(out[:-1])


def auto_score(style="lofi", seconds=60, mood=None, bpm=None, key=None, loop=False, seed=None, title=None):
    if style not in STYLES:
        raise MusicError("沒有這個風格：%s（可用：%s）" % (style, "、".join(k + " " + v["zh"] for k, v in STYLES.items())))
    if mood and mood not in MOODS:
        raise MusicError(f"沒有這個情緒：{mood}（可用：{' '.join(MOODS)}）")
    if not 5 <= seconds <= 600:
        raise MusicError("長度要在 5 到 600 秒之間")
    st = STYLES[style]
    seed = int(seed if seed is not None else np.random.SeedSequence().entropy % 100000)
    rng = np.random.default_rng(seed)
    mmode, k = MOODS.get(mood, (None, 1))
    if key:
        root, mode = parse_key(key)
    else:
        root, mode = int(rng.integers(12)), mmode or st["mode"]
    scale = MODES[mode]
    tempo = float(bpm or rng.integers(st["bpm"][0], st["bpm"][1] + 1) * k)
    room = seconds if loop else max(seconds - 2.2, seconds * .7)
    raw = room * tempo / 240
    if bpm:
        bars = max(2, round(raw))
    else:
        bars = next((b for m, tol in ((4, .07), (2, .09), (1, 9)) for b in [max(m, 2, round(raw / m) * m)] if abs(b / raw - 1) < tol), max(2, round(raw)))
        tempo = bars * 240 / room
    prog = lambda pool: [_diatonic(root, scale, d, st["ext"]) for d in pool[rng.integers(len(pool))]]
    A, B = prog(st["a"]), prog(st["b"])
    mel = [t for t in st["tracks"] if t["role"] == "melody"]
    mk = lambda c, dens=st["density"], lift=0, fin=False: _melody(c, root, scale, rng, dens, st.get("penta"), mel[0].get("octave", 5), lift, fin)
    mA, mB, mA2 = mk(A), mk(B, lift=3), None
    blocks = -(-bars // 4)
    if loop:
        plan = ["A", "B", "A2", "B2"] if blocks > 1 else ["A"]
        kinds = [plan[i % 4] for i in range(blocks)]
    elif blocks <= 2:
        kinds = ["A", "end"][:blocks] if blocks == 2 else ["end"]
    else:
        mid = ["A", "A2", "B", "B2", "break", "A2", "B", "B2"]
        kinds = ["intro"] + [mid[i % 8] for i in range(blocks - 2)] + ["end"]
        if len(kinds) > 4 and kinds[-2] == "break":
            kinds[-2] = "B2"
    lev = dict(intro=1, A=3, A2=4, B=4, B2=4, **{"break": 2, "end": 3})
    en = dict(intro=.45, A=.68, A2=.75, B=.85, B2=.92, **{"break": .5, "end": .7})
    secs, left = [], bars
    for i, kd in enumerate(kinds):
        n = min(4, left)
        left -= n
        ch = list((B if kd in ("B", "B2") else A)[:n])
        s = dict(name=kd, energy=en[kd], chords=ch, play=[t["name"] for t in st["tracks"] if t["layer"] <= lev[kd]])
        if kd == "end":
            ch[-1] = _diatonic(root, scale, 1, "" if st["ext"] == "7" else st["ext"])
        line = mB if kd in ("B", "B2") else mA
        if n < 4 or kd == "end":
            line = mk(ch, fin=kd == "end")
        lead = [t for t in mel if t["name"] in s["play"]]
        if lead and kd not in ("intro",):
            s["notes"] = {t["name"]: line for t in lead}
            if len(lead) > 1:                       # 第二個旋律樂器只在最高潮加進來
                if kd not in ("B2", "A2"):
                    s["notes"].pop(lead[1]["name"])
        if st["drums"] and kd not in ("intro", "break") and lev[kd] > 1:
            s["drums"] = st["drums"]
            s["fill"] = n == 4 and kd in ("A2", "B2") and style not in ("lofi", "jazz", "chinese")
        secs.append(s)
    tracks = [{k: v for k, v in t.items() if k != "layer"} for t in st["tracks"]]
    sc = dict(title=title or f"{style} {seed}", style=style, mood=mood, bpm=round(tempo, 3), key=f"{NAMES[root]} {mode}", seed=seed, loop=bool(loop), tracks=tracks, sections=secs, reverb_seconds=st.get("rv", 1.8))
    sc.update({k: st[k] for k in ("swing", "swing_unit", "vinyl", "tape") if k in st})
    return sc


def produce(score, seconds=None, formats=("wav", "mp3"), stems=False, with_midi=True, folder=None):
    x, st = render(score, seconds)
    folder = Path(folder) if folder else outdir("instrumental")
    folder.mkdir(parents=True, exist_ok=True)
    name = safe(score.get("title"), "music")
    wav = fresh(folder, name, ".wav")
    save_wav(wav, x)
    files, note = {"wav": str(wav)}, None
    for f in formats:
        if f in ("mp3", "ogg", "flac", "m4a"):
            if ffmpeg(False):
                files[f] = str(encode(wav, wav.with_suffix("." + f), {"title": score.get("title")}))
            else:
                note = "這台電腦沒有 ffmpeg，只輸出 WAV。要 MP3 請執行：pip install imageio-ffmpeg"
    js = wav.with_suffix(".json")
    js.write_text(json.dumps(score, ensure_ascii=False, indent=1), "utf-8")
    files["score"] = str(js)
    if with_midi:
        midi(score, wav.with_suffix(".mid"))
        files["midi"] = str(wav.with_suffix(".mid"))
    if stems:
        d = wav.with_name(wav.stem + " 分軌")
        for k, v in st.items():
            save_wav(d / f"{safe(k)}.wav", np.clip(v, -1, 1))
        files["stems"] = str(d)
    r = dict(files=files, seconds=round(x.shape[1] / SR, 2), bpm=round(score["bpm"], 1), key=score.get("key"), seed=score.get("seed"),
             loudness_lufs=round(synth.lufs(x), 1), peak_db=round(float(20 * np.log10(np.abs(x).max())), 1), loop=bool(score.get("loop")))
    if note:
        r["note"] = note
    return r
