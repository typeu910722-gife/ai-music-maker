"""歌聲音準：找出伴奏的調、把飄掉的音高線拉回音符上，保留自然抖音。
  python tune.py check 人聲.wav 伴奏.wav [--lyrics lyrics.json]       每一句離音多少，列出要修的
  python tune.py polish 人聲.wav 伴奏.wav --like 導唱.wav -o 修好.wav  換聲後的微調（要 pip install praat-parselmouth）
換聲前就鎖準：vc.py convert ... --backing 伴奏.wav"""
import argparse, json, sys

import numpy as np
from common import MusicError, load, save_wav, utf8

SR = 44100
NAMES = "A A# B C C# D D# E F F# G G#".split()
MAJOR, MINOR = (0, 2, 4, 5, 7, 9, 11), (0, 2, 3, 5, 7, 8, 10)


def key(b):
    """伴奏的音準基準（音分）和調內的 7 個音"""
    n = 32768; H = np.zeros(1200); C = np.zeros(12); fr = np.fft.rfftfreq(n, 1 / SR)
    for i in range(0, len(b) - n, n):
        X = np.abs(np.fft.rfft(b[i:i + n] * np.hanning(n))); k = np.nonzero((X[1:-1] > X[:-2]) & (X[1:-1] > X[2:]) & (fr[1:-1] > 150) & (fr[1:-1] < 2000))[0] + 1; k = k[np.argsort(-X[k])[:25]]
        a, c, d = (np.log(X[k + o] + 1e-9) for o in (-1, 0, 1)); f = (k + .5 * (a - d) / (a - 2 * c + d - 1e-12)) * SR / n; np.add.at(H, (1200 * np.log2(f / 440) % 1200).astype(int) % 1200, X[k])
    z = float(np.angle((H * np.exp(2j * np.pi * np.arange(1200) / 100)).sum()) / (2 * np.pi) * 100)
    for j in range(1200):
        C[int(round((j - z) / 100)) % 12] += H[j]
    pM, pm = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88], [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]
    s, r, m = max((np.corrcoef(np.roll(p, k), C)[0, 1], k, m) for m, p in ((MAJOR, pM), (MINOR, pm)) for k in range(12))
    return dict(offset=round(z, 1), name=NAMES[r] + (" 大調" if m == MAJOR else " 小調"), scale=sorted((r + i) % 12 for i in m))


def cents(f, z=0.0):
    return np.where(f > 1, 1200 * np.log2(np.maximum(f, 1) / 440) - z, np.nan)


def notes(c, scale, dt, stay=5.0, off=25.0):
    """把音高線變成一個一個的音符（維特比：不會因為抖音就跳來跳去）"""
    lo, hi = int(np.nanmin(c) // 100) - 2, int(np.nanmax(c) // 100) + 3; S = np.arange(lo, hi + 1); pen = np.array([0 if s % 12 in scale else (off / 28) ** 2 for s in S]); E = np.minimum(((c[:, None] - S * 100) / 28) ** 2, 40) + pen
    J = stay * (.01 / dt) ** 0 * (1 - np.eye(len(S))) + .25 * np.abs(S[:, None] - S[None]); E *= dt / .01; B = np.zeros(E.shape, int); v = E[0]
    for i in range(1, len(E)):
        q = v[:, None] + J; B[i] = q.argmin(0); v = q.min(0) + E[i]
    p = np.empty(len(E), int); p[-1] = v.argmin()
    for i in range(len(E) - 1, 0, -1):
        p[i - 1] = B[i, p[i]]
    return S[p] * 100.0


def runs(on):
    d = np.diff(np.r_[0, on.astype(int), 0]); return list(zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]))


def smooth(x, n):
    n = max(3, int(n) | 1); w = np.hanning(n + 2)[1:-1]; return np.convolve(np.pad(x, n // 2, "edge"), w / w.sum(), "valid")


def target(c, scale, dt, amount=.88, vibrato=.5, glide=.07):
    """想唱成的音高線：音符中心＋一點自然抖音，滑音變短，句尾不往下掉"""
    out = c.copy()
    for a, b in runs(~np.isnan(c)):
        if (b - a) * dt < .06:
            continue
        y = c[a:b]; m = notes(y, scale, dt); g = runs(np.ones(len(m), bool)); e = np.r_[0, np.nonzero(np.diff(m))[0] + 1, len(m)]
        if len(e) > 2 and (e[-1] - e[-2]) * dt < .16 and m[-1] < m[e[-2] - 1]:                # 句尾掉下去的一小截，留在原本的音上
            m[e[-2]:] = m[e[-2] - 1]
        if len(e) > 2 and (e[1] - e[0]) * dt < .07:                                          # 開頭太短的滑音
            m[:e[1]] = m[e[1]]
        r = np.clip(y - m, -90, 90); slow = smooth(r, .22 / dt); vib = smooth(r, .045 / dt) - slow; t = smooth(m, glide / dt) + vibrato * np.clip(vib, -45, 45) + (1 - amount) * slow; k = np.where(np.abs(y - m) > 350, 0, 1.0); out[a:b] = np.where(k > 0, t, y)
    return out


def tune_f0(f, scale, z, dt, **k):
    c = cents(np.asarray(f, float), z); ok = ~np.isnan(c)
    if ok.sum() < 8:
        return f
    t = target(c, scale, dt, **k); g = np.array(f, float); g[ok] = 440 * 2 ** ((t[ok] + z) / 1200); return g


def pitch(x, dt=.005, lo=70, hi=900):
    try:
        import parselmouth
    except ImportError:
        raise MusicError("要先 pip install praat-parselmouth（約 10 MB，免費開源）。")
    p = parselmouth.Sound(x.astype(np.float64), SR).to_pitch_ac(time_step=dt, pitch_floor=lo, pitch_ceiling=hi, octave_jump_cost=.6, voicing_threshold=.5, silence_threshold=.02); f = p.selected_array["frequency"]; t = p.xs(); T = np.arange(0, len(x) / SR, dt)
    return T, f[np.clip(np.round((T - t[0]) / dt).astype(int), 0, len(f) - 1)]


def report(v, k, lines=None, dt=.005):
    """離音：每個時間點離應該在的音多遠。只算穩定的音，滑音不算"""
    T, f = pitch(v, dt); c = cents(f, k["offset"]); L = lines or [dict(start=i, end=i + 5, text="") for i in range(0, int(len(v) / SR), 5)]; R = []
    N = np.full(len(c), np.nan); S = N.copy()
    for a, b in runs(~np.isnan(c)):
        if (b - a) * dt > .1:
            N[a:b] = notes(c[a:b], k["scale"], dt); S[a:b] = smooth(c[a:b], .12 / dt)
    slope = np.abs(np.gradient(S) / dt); d = np.abs(S - N); ok = ~np.isnan(d) & (slope < 300)
    for q in L:
        a, b = int(q["start"] / dt), int((q["end"] + .2) / dt); m = ok[a:b]
        if m.sum() * dt > .25:
            e = d[a:b][m]; R.append(dict(start=q["start"], text=q.get("text", ""), cents=round(float(np.median(e)), 1), off_percent=round(100 * float((e > 25).mean()))))
    return R


def polish(v, k, amount=.85, dt=.005, like=None):
    """like：原本的導唱。給了就以它的旋律為準，不會把音拉到隔壁去"""
    import parselmouth
    from parselmouth.praat import call
    T, f = pitch(v, dt); c = cents(f, k["offset"]); t = target(c, k["scale"], dt, amount=amount, vibrato=.8, glide=.05); q = np.where(np.isnan(c), 0, t - np.nan_to_num(c))
    if like is not None:
        g = cents(pitch(like, dt)[1], k["offset"]); g = np.pad(g, (0, max(0, len(c) - len(g))), constant_values=np.nan)[:len(c)]; m = target(g, k["scale"], dt, amount=1, vibrato=0, glide=.05); both = ~np.isnan(m) & ~np.isnan(c); e = np.zeros(len(c))
        e[both] = (m[both] - c[both] + 600) % 1200 - 600                                    # 降過八度的段落也對得上
        for a, b in runs(both):                                                             # 只修慢的偏移，抖音留給歌手
            e[a:b] = smooth(e[a:b], .11 / dt) if (b - a) * dt > .06 else 0
        q = np.where(both, np.where(np.abs(e) < 260, e * amount, 0), q)
    q = np.clip(q, -200, 200); q = smooth(q, .03 / dt)
    m = call(parselmouth.Sound(v.astype(np.float64), SR), "To Manipulation", .005, 70, 900); p = call(m, "Extract pitch tier"); n = call("Create PitchTier", "x", 0, len(v) / SR)
    for i in range(1, call(p, "Get number of points") + 1):
        a = call(p, "Get time from index", i); call(n, "Add point", a, call(p, "Get value at index", i) * 2 ** (float(np.interp(a, T, q)) / 1200))
    call([n, m], "Replace pitch tier"); y = call(m, "Get resynthesis (overlap-add)").values[0]; y = np.pad(y, (0, max(0, len(v) - len(y))))[:len(v)]; g = np.interp(np.arange(len(v)) / SR, T, smooth((np.abs(q) > 4).astype(float), .05 / dt)); g = np.clip(g * 1.5, 0, 1)
    X = np.fft.rfft(np.stack([v, y])); fr = np.fft.rfftfreq(len(v), 1 / SR); h = 1 / (1 + (fr / 9000) ** 8); y = np.fft.irfft(X[1] * h + X[0] * (1 - h), len(v)); return (v * (1 - g) + y * g).astype(np.float32)     # 沒動到的地方保持原樣，氣音高頻不碰


def main():
    utf8(); p = argparse.ArgumentParser(); p.add_argument("cmd", choices=["check", "polish"]); p.add_argument("vocal"); p.add_argument("backing"); p.add_argument("-o", "--out"); p.add_argument("--lyrics"); p.add_argument("--like", help="原本的導唱人聲，旋律以它為準"); p.add_argument("--amount", type=float, default=.85); a = p.parse_args()
    v = load(a.vocal, SR, mono=True)[0]; k = key(load(a.backing, SR, mono=True)[0]); L = json.load(open(a.lyrics, encoding="utf-8")) if a.lyrics else None
    if a.cmd == "polish":
        if not a.out:
            raise MusicError("要用 -o 指定輸出檔。")
        v = polish(v, k, a.amount, like=load(a.like, SR, mono=True)[0] if a.like else None); save_wav(a.out, np.stack([v, v]), SR, 24)
    R = report(v, k, L); print(json.dumps(dict(key=k["name"], off_percent=round(float(np.mean([r["off_percent"] for r in R]))), fix=[r for r in R if r["off_percent"] > 25]), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    try:
        main()
    except MusicError as e:
        sys.exit(str(e))
