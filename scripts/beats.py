"""聽歌抓節拍：速度、每一拍、每小節第一拍、鼓點強弱、段落，給 MV 分鏡用。只需要 numpy。
  python beats.py song.wav -o beats.json [--bpm 104] [--shots 40]
做歌時已經知道速度就加 --bpm，比較準。輸出：
  bpm、offset（第一個重拍的秒數）、beats（每一拍秒數）、bars（每小節第一拍秒數）
  sections（段落起點和強度 0~1）、low（鼓和貝斯的強弱）、high（人聲和亮音的強弱），每秒 fps 筆，0~1
  cuts（建議切點：都落在小節第一拍，越激動切越快）
在分鏡裡："beats":"beats.json"，鏡頭的 start 就能寫 "B9"（第 9 小節第一拍）、"B9+.5"。"""
import argparse, json, sys
from pathlib import Path
import numpy as np
from common import MusicError, load, utf8

SRATE, HOP, WIN = 22050, 256, 1024


def spec(x):
    n = 1 + max(0, len(x) - WIN) // HOP; w = np.hanning(WIN).astype(np.float32); out = np.empty((n, WIN // 2 + 1), np.float32)
    for a in range(0, n, 4096):
        i = np.arange(a, min(n, a + 4096)); out[a:a + len(i)] = np.abs(np.fft.rfft(x[(i[:, None] * HOP) + np.arange(WIN)] * w, axis=1))
    return out


def smooth(v, n):
    n = max(1, int(n)); k = np.hanning(n + 2)[1:-1]
    return np.convolve(np.pad(v, n, "edge"), k / k.sum(), "same")[n:-n]


def flux(S):
    d = np.maximum(0, np.diff(np.log1p(20 * S), axis=0, prepend=np.log1p(20 * S[:1]))).sum(1)
    return np.maximum(0, d - smooth(d, 60)) / (d.std() + 1e-9)


def grid(o, fr, bpm):
    """固定速度下，拍子從哪裡開始最合：回傳（分數, 起點秒數）"""
    p = 60 / bpm; N = int(len(o) / fr / p) - 1
    if N < 4:
        return 0, 0
    ph = np.arange(0, p, .008); t = ph[:, None] + np.arange(N)[None] * p; s = np.interp(t * fr, np.arange(len(o)), o).mean(1); i = int(s.argmax())
    return float(s[i] - s.mean()), float(ph[i])


def analyze(fn, bpm=None, fps=24, shots=None, meter=4):
    x = load(fn, SRATE, mono=True)[0].astype(np.float32); dur = len(x) / SRATE
    if dur < 8:
        raise MusicError("音樂太短，至少要 8 秒才抓得到節拍。")
    x = np.pad(x, WIN // 2); S = spec(x); fr = SRATE / HOP; f = np.arange(S.shape[1]) * SRATE / WIN
    lo, hi = S[:, (f > 30) & (f < 160)], S[:, (f > 1500) & (f < 9000)]
    ol, oa = smooth(flux(lo), 3), smooth(flux(S[:, f < 9000]), 3); o = oa + .8 * ol
    if not bpm:                                                                             # 先用自相關找候選，再用整首歌對拍打分數
        a = o - o.mean(); n = 1 << int(np.ceil(np.log2(2 * len(a)))); ac = np.fft.irfft(np.abs(np.fft.rfft(a, n)) ** 2)[:int(fr * 4)]; ac /= ac[0]
        B = np.arange(60, 190, .5); lag = 60 / B * fr; at = lambda q: np.interp(q, np.arange(len(ac)), ac)
        c = (at(lag) + .6 * at(lag * 2) + .5 * at(lag * 4)) * np.exp(-.5 * (np.log2(B / 112) / .75) ** 2)
        pk = [i for i in range(1, len(B) - 1) if c[i] >= c[i - 1] and c[i] >= c[i + 1]] or [int(c.argmax())]
        b0 = B[max(pk, key=lambda i: c[i])]
        bpm = max(np.arange(b0 - 1.5, b0 + 1.5, .05), key=lambda q: grid(o, fr, q)[0])
        if abs(bpm - round(bpm)) < .16 and grid(o, fr, round(bpm))[0] > .93 * grid(o, fr, bpm)[0]:
            bpm = float(round(bpm))                                                          # 大部分的歌是整數速度
    sc, ph = grid(o, fr, bpm); p = 60 / bpm; beats = np.arange(ph, dur, p)
    conf = sc / (o.std() + 1e-9)
    e = np.interp(beats * fr, np.arange(len(ol)), ol); chroma = np.stack([S[:, (f > 60) & (np.round(12 * np.log2(np.maximum(f, 1) / 440)).astype(int) % 12 == k)].sum(1) for k in range(12)], 1)
    bc = np.array([chroma[int(a * fr):max(int(a * fr) + 1, int((a + p) * fr))].mean(0) for a in beats]); bc /= np.linalg.norm(bc, axis=1, keepdims=True) + 1e-9
    ch = np.r_[0, 1 - (bc[1:] * bc[:-1]).sum(1)]                                             # 和弦多半在小節第一拍換
    z = lambda v: (v - v.mean()) / (v.std() + 1e-9)
    down = int(max(range(meter), key=lambda k: (z(ch)[k::meter].mean() + .5 * z(e)[k::meter].mean()))); bars = beats[down::meter]
    env = lambda A: (lambda v: np.clip((v - np.percentile(v, 5)) / (np.percentile(v, 97) - np.percentile(v, 5) + 1e-9), 0, 1))(np.sqrt((A ** 2).sum(1)))
    n = int(dur * fps); at = lambda v: np.interp(np.arange(n) / fps * fr, np.arange(len(v)), v)
    low, high, loud = at(env(lo)), at(env(hi)), smooth(env(S), fr * 2)
    # 段落：前後各 4 小節比較音色和音量，差最多的地方就是換段
    bv = np.array([np.r_[np.log1p(S[int(a * fr):max(int(a * fr) + 1, int((a + p * meter) * fr))].mean(0)[::16])] for a in bars]); bv = (bv - bv.mean(0)) / (bv.std(0) + 1e-6); w = 4
    nov = np.array([np.linalg.norm(bv[i:i + w].mean(0) - bv[max(0, i - w):i].mean(0)) if 2 <= i <= len(bv) - 2 else 0 for i in range(len(bv))]); cut = []
    for i in np.argsort(-nov):
        if nov[i] > nov.mean() + .35 * nov.std() and all(abs(i - j) >= w for j in cut + [0]):
            cut.append(int(i))
    st = [0.0] + [float(bars[i]) for i in sorted(cut)]; lv = [float(loud[int(a * fr):int(b * fr)].mean()) for a, b in zip(st, st[1:] + [dur])]
    mn, mx = min(lv), max(lv); sec = [dict(start=round(a, 3), level=round((v - mn) / (mx - mn + 1e-9), 2)) for a, v in zip(st, lv)]
    # 建議切點：強的段落切得快
    bar = p * meter; cuts, t = [0.0], 0.0; base = dur / shots if shots else 4.2
    lvl = lambda q: next(s["level"] for s in reversed(sec) if s["start"] <= q + .01)
    ends = [s["start"] for s in sec[1:]] + [dur]
    half = sorted([*bars, *(b + bar / 2 for b in bars)])
    while True:
        want = t + base * (1.35 - .7 * lvl(t)); nx = next(q for q in ends if q > t + .01)
        t2 = nx if want > nx - base * .45 else min((h for h in half if h > t + .9), key=lambda h: abs(h - want), default=dur)
        if t2 >= dur - 1.2:
            break
        cuts.append(round(float(t2), 3)); t = t2
    r3 = lambda v: [round(float(q), 3) for q in v]
    return dict(bpm=round(float(bpm), 2), offset=round(float(bars[0]), 3), confidence=round(float(conf), 2), meter=meter, duration=round(dur, 2), beats=r3(beats), bars=r3(bars), sections=sec, cuts=cuts, fps=fps, low=[round(float(q), 2) for q in low], high=[round(float(q), 2) for q in high])


def when(v, bt):
    """"B9+.5" → 第 9 小節第一拍後 0.5 秒"""
    s = str(v)[1:]; k = next((i for i, c in enumerate(s) if c in "+-"), len(s)); n = int(s[:k])
    if not bt or not 1 <= n <= len(bt["bars"]):
        raise MusicError(f"看不懂 {v}：要先用 beats.py 產生節拍檔，而且小節編號要在 1 到 {len(bt['bars']) if bt else 0} 之間。")
    return max(0.0, bt["bars"][n - 1] + float(s[k:] or 0))


def read(b, d):
    """分鏡裡的 beats 欄位：檔名或直接放內容"""
    v = b.get("beats")
    return json.loads((Path(d) / v).read_text("utf-8")) if isinstance(v, str) else v


def level(bt, T, k="low"):
    if not bt:
        return 0.0
    v = bt[k]; i = T * bt["fps"]; a = int(i)
    return 0.0 if a < 0 or a + 1 >= len(v) else v[a] + (v[a + 1] - v[a]) * (i - a)


def main():
    utf8(); a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("audio"); a.add_argument("-o", "--out", default="beats.json"); a.add_argument("--bpm", type=float); a.add_argument("--shots", type=int); a.add_argument("--meter", type=int, default=4)
    o = a.parse_args()
    try:
        r = analyze(o.audio, o.bpm, shots=o.shots, meter=o.meter)
    except MusicError as e:
        sys.exit(f"錯誤：{e}")
    Path(o.out).write_text(json.dumps(r, ensure_ascii=False), "utf-8")
    print(json.dumps({**{k: r[k] for k in ("bpm", "offset", "confidence", "duration", "sections")}, "bars": len(r["bars"]), "cuts": len(r["cuts"]), "file": o.out, "note": "拍子不明顯，請聽過確認，或用 --bpm 指定速度" if r["confidence"] < .5 else None}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
