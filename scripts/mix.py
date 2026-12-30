"""把換好聲的人聲和伴奏混成成品：python mix.py 人聲.wav 伴奏.wav -o 歌曲.wav [--like 原導唱人聲.wav] [--vocal 0] [--room 0.16] [--lufs -13]"""
import argparse, json, re, subprocess, sys

import numpy as np
from common import MusicError, ffmpeg, load, save_wav, utf8

SR = 44100


def smooth(e, a, r, hop):
    """包絡：起音快、放開慢"""
    ka, kr = np.exp(-hop / (a * SR)), np.exp(-hop / (r * SR)); y = np.empty_like(e); s = 0.0
    for i, v in enumerate(e):
        k = ka if v > s else kr; s = k * s + (1 - k) * v; y[i] = s
    return y


def level(x, hop=128, win=1024):
    c = np.cumsum(np.r_[0, x.astype(np.float64) ** 2]); i = np.arange(0, len(x), hop); a, b = np.clip(i - win // 2, 0, len(x)), np.clip(i + win // 2, 0, len(x))
    return np.sqrt((c[b] - c[a]) / np.maximum(b - a, 1) + 1e-12)


def spread(g, n, hop=128):
    return np.interp(np.arange(n), np.arange(len(g)) * hop, g).astype(np.float32)


def band(x, lo=None, hi=None, slope=2):
    X = np.fft.rfft(x); f = np.fft.rfftfreq(len(x), 1 / SR) + 1e-3; g = np.ones(len(f))
    if lo:
        g /= np.sqrt(1 + (lo / f) ** (2 * slope))
    if hi:
        g /= np.sqrt(1 + (f / hi) ** (2 * slope))
    return np.fft.irfft(X * g, len(x)).astype(np.float32)


def bell(x, bands):
    X = np.fft.rfft(x); f = np.fft.rfftfreq(len(x), 1 / SR) + 1e-3; d = sum(g * np.exp(-.5 * (np.log2(f / c) / w) ** 2) for c, g, w in bands)
    return np.fft.irfft(X * 10 ** (d / 20), len(x)).astype(np.float32)


def follow(v, ref):
    """大小聲跟著原本的導唱走：以 1.5 秒為單位，最多補 6 dB"""
    a, b = level(v, 1024, int(1.5 * SR)), level(ref[:len(v)], 1024, int(1.5 * SR)); n = min(len(a), len(b)); on = (b[:n] > np.percentile(b, 95) * .06) & (a[:n] > a.max() * .02); g = np.zeros(n)
    g[on] = np.clip(20 * np.log10(b[:n][on] / a[:n][on]), -40, 40); m = np.median(g[on]) if on.any() else 0; g = np.where(on, np.clip(g, m - 6, m + 6), m); k = np.hanning(43); k /= k.sum()
    return v * spread(10 ** (np.convolve(np.pad(g, 21, "edge"), k, "valid") / 20), len(v), 1024)


def bright(v, ref, amount=.8, most=11):
    """手機錄的樣本通常悶，換出來的聲音少了 1 到 6 kHz，咬字會被伴奏蓋掉。照導唱的頻率分布補回來"""
    n = 4096; C = 2.0 ** np.arange(np.log2(110), np.log2(15000), 1 / 3)

    def curve(x):
        k = len(x) // n; P = np.abs(np.fft.rfft(x[:k * n].reshape(k, n) * np.hanning(n), axis=1)) ** 2; e = P.sum(1); P = P[e > np.percentile(e, 60)].mean(0); f = np.fft.rfftfreq(n, 1 / SR)
        return np.array([10 * np.log10(P[(f >= c / 2 ** .25) & (f < c * 2 ** .25)].mean() + 1e-12) for c in C])
    d = curve(ref) - curve(v); d -= np.mean(d[(C > 180) & (C < 900)]); d = np.convolve(np.pad(d, 1, "edge"), [.25, .5, .25], "valid"); d = np.clip(d * amount, -5, most); d[C < 180] = np.minimum(d[C < 180], 3)
    X = np.fft.rfft(v); f = np.fft.rfftfreq(len(v), 1 / SR) + 1; return np.fft.irfft(X * 10 ** (np.interp(np.log2(f), np.log2(C), d) / 20), len(v)).astype(np.float32)


def hall(seconds=1.7, pre=.022, seed=3):
    """自己算的空間殘響，左右不同才有寬度"""
    r = np.random.default_rng(seed); n = int(seconds * SR); t = np.arange(n) / SR; out = []
    for _ in range(2):
        w = r.standard_normal(n).astype(np.float32); d = band(w, 250, 2600) * np.exp(-t * 6.9 / seconds) + band(w, 2600, 7000) * np.exp(-t * 6.9 / (seconds * .55)) * .8; d *= np.clip(t / .012, 0, 1); d /= np.sqrt((d ** 2).sum()); out.append(np.r_[np.zeros(int(pre * SR)), d])
    return out


def conv(x, h):
    n = len(x) + len(h); m = 1 << int(np.ceil(np.log2(n))); return np.fft.irfft(np.fft.rfft(x, m) * np.fft.rfft(h, m), m)[:len(x)].astype(np.float32)


def voice_chain(v, ref=None, room=.16, tempo=None):
    v = bell(band(v, 85), [(260, -1.5, .7), (3200, 1.5, .8), (11000, 1.0, .8)])
    if ref is not None:
        e = level(ref[:len(v)], 256, 2048); g = np.clip((e / (np.percentile(e, 95) + 1e-9) - .012) / .02, 0, 1); k = np.ones(int(.09 * SR / 256) | 1); g = np.convolve(np.pad(g, len(k) // 2, "edge"), k / k.sum(), "valid"); v = v * np.clip(spread(np.clip(g * 1.6, 0, 1), len(v), 256), 0, 1)      # 導唱沒在唱的地方，換聲留下的雜音壓掉
        v = follow(bright(v, ref), ref)
    s = level(band(v, 5200, 10500), 128, 512); full = level(v, 128, 512); over = np.clip(20 * np.log10(s / (full * .38 + 1e-6)), 0, 8); v = v - band(v, 5200) * (1 - spread(10 ** (-smooth(over, .002, .04, 128) / 20), len(v)))   # 齒音太尖才壓
    e = level(v); p = np.percentile(e, 90); db = 20 * np.log10(smooth(e, .006, .14, 128) / p + 1e-9); v = v * spread(10 ** (-np.clip(db + 6, 0, None) * (1 - 1 / 2.6) / 20), len(v)) * 10 ** (3 / 20)
    send = band(v, 220, 6500); L, R = [conv(send, h) * room for h in hall()]; out = np.stack([v + L, v + R])
    if tempo:                                                                               # 跟拍子的淡淡回音
        d = int(60 / tempo * .75 * SR)
        for k, (g, a, b) in enumerate([(.10, .9, .35), (.05, .35, .9)], 1):
            w = np.r_[np.zeros(d * k, np.float32), band(v, 300, 3800)][:len(v)] * g; out += np.stack([w * a, w * b])
    return out


def duck(m, v, amount=1.6):
    """有唱歌時伴奏中頻讓開一點點，咬字更清楚"""
    e = level(v.mean(0), 512, 4096); g = np.clip(e / (np.percentile(e, 80) + 1e-9), 0, 1); g = 1 - 10 ** (-amount * smooth(g, .03, .25, 512) / 20); k = spread(g, m.shape[1], 512)
    return np.stack([c - band(c, 900, 4500) * k for c in m])


def master(x, out, lufs=-13.0):
    tmp = out + ".pre.wav"; save_wav(tmp, x / max(1, np.abs(x).max() / .98), SR, 24); q = f"loudnorm=I={lufs}:TP=-1:LRA=11"
    r = subprocess.run([ffmpeg(), "-hide_banner", "-i", tmp, "-af", q + ":print_format=json", "-f", "null", "-"], capture_output=True, text=True, errors="ignore").stderr; j = json.loads(re.search(r"\{[^{}]*\}\s*$", r[:r.rfind("}") + 1]).group())
    g = lufs - float(j["input_i"]); r = subprocess.run([ffmpeg(), "-y", "-v", "error", "-i", tmp, "-af", f"volume={g:.2f}dB,aresample=176400,alimiter=limit=0.87:attack=4:release=60:level=0,aresample={SR}", "-c:a", "pcm_s24le", out], capture_output=True, text=True)
    import os; os.remove(tmp)
    if r.returncode:
        raise MusicError("母帶處理失敗：" + r.stderr[-300:])


def mix(vocal, backing, out, like=None, gain=0.0, room=.16, lufs=-13.0, tempo=None):
    v = load(vocal, SR, mono=True)[0].astype(np.float32); m = load(backing, SR).astype(np.float32); m = np.repeat(m, 2, 0) if m.shape[0] == 1 else m[:2]; n = m.shape[1]; v = np.pad(v, (0, max(0, n - len(v))))[:n]
    ref = None
    if like:
        ref = load(like, SR, mono=True)[0].astype(np.float32); ref = np.pad(ref, (0, max(0, n - len(ref))))[:n]
    w = voice_chain(v, ref, room, tempo); e = lambda x: np.sqrt((x[level_mask] ** 2).mean()); lv = spread(level(ref if ref is not None else v, 512, 8192), n, 512); level_mask = lv > np.percentile(lv, 95) * .1
    goal = e(ref) if ref is not None else e(m.mean(0)) * 1.05; w *= goal / (e(w.mean(0)) + 1e-9) * 10 ** (gain / 20)
    master(duck(m, w) + w, out, lufs); return dict(file=out, seconds=round(n / SR, 1))


def main():
    utf8(); p = argparse.ArgumentParser(); p.add_argument("vocal"); p.add_argument("backing"); p.add_argument("-o", "--out", required=True); p.add_argument("--like", help="原本的導唱人聲，讓大小聲跟著它"); p.add_argument("--vocal-gain", type=float, default=0, help="人聲再加幾 dB"); p.add_argument("--room", type=float, default=.16); p.add_argument("--tempo", type=float, help="填 BPM 就加一點回音"); p.add_argument("--lufs", type=float, default=-13)
    a = p.parse_args(); print(json.dumps(mix(a.vocal, a.backing, a.out, a.like, a.vocal_gain, a.room, a.lufs, a.tempo), ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except MusicError as e:
        sys.exit(str(e))
