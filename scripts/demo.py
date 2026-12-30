"""混音、母帶、輸出可以直接發的 demo。
  python demo.py full --title 歌名 --style "英文曲風" --lyrics 歌詞.txt --voice 我      從頭做到尾，用本人的聲音
  python demo.py swap 歌曲.wav --title 歌名 --voice 我                                  把現成的歌換成本人的聲音
  python demo.py mix --vocals 人聲.wav --instrumental 伴奏.wav --title 歌名             只混音
  python demo.py master 歌曲.wav --title 歌名                                           只做母帶"""
import argparse, json, sys
from datetime import date
from pathlib import Path
import numpy as np
import synth
from common import MusicError, SR, encode, fresh, load, outdir, safe, save_wav, utf8, reexec


def comp(x, ratio=3.0, over=4.0, attack=.008, release=.12):
    """人聲壓縮：門檻自動設在平均音量附近，讓每個字都聽得清楚。"""
    n = int(.005 * SR)
    m = -(-x.shape[1] // n)
    e = np.sqrt((np.pad(x, ((0, 0), (0, m * n - x.shape[1]))) ** 2).mean(axis=0).reshape(m, n).mean(axis=1)) + 1e-9
    db = 20 * np.log10(e)
    on = db[db > db.max() - 30]
    th = on.mean() - over + 3
    g = -np.maximum(0, db - th) * (1 - 1 / ratio)
    s, ka, kr = np.empty(m), np.exp(-.005 / attack), np.exp(-.005 / release)
    c = 0.0
    for i, v in enumerate(g):
        c = (ka if v < c else kr) * c + (1 - (ka if v < c else kr)) * v
        s[i] = c
    return x * 10 ** (np.interp(np.arange(x.shape[1]), np.arange(m) * n + n / 2, s) / 20)


def deess(x, fc=5800, amount=.6):
    hi = synth.highpass(x, fc, 3)
    n = int(.004 * SR)
    m = -(-x.shape[1] // n)
    f = lambda y: np.sqrt((np.pad(y, ((0, 0), (0, m * n - y.shape[1]))) ** 2).mean(axis=0).reshape(m, n).mean(axis=1))
    r = f(hi) / (f(x) + 1e-6)
    g = 1 - amount * np.clip((r - .35) / .35, 0, 1)
    return x - hi * (1 - np.interp(np.arange(x.shape[1]), np.arange(m) * n + n / 2, np.convolve(g, np.ones(3) / 3, "same")))


def level(x):
    n = int(.1 * SR)
    e = np.sqrt((x[:, : x.shape[1] // n * n] ** 2).mean(axis=0).reshape(-1, n).mean(axis=1))
    e = e[e > e.max() * .06]
    return float(np.sqrt((e ** 2).mean())) if len(e) else 1e-6


def line_up(ref, x):
    """換聲音後可能慢了幾毫秒，對回原本的位置。"""
    n = int(.005 * SR)
    f = lambda y: np.sqrt((y[:, : y.shape[1] // n * n] ** 2).mean(axis=0).reshape(-1, n).mean(axis=1))
    a, b = f(ref), f(x)
    L = min(len(a), len(b))
    a, b = a[:L] - a[:L].mean(), b[:L] - b[:L].mean()
    k = 60
    sc = [float((a[max(0, -s):L - max(0, s)] * b[max(0, s):L - max(0, -s)]).sum()) for s in range(-k, k + 1)]
    s = (int(np.argmax(sc)) - k) * n
    return (x[:, s:] if s > 0 else np.pad(x, ((0, 0), (-s, 0)))), s / SR * 1000


def mix(vocals, instrumental, original=None, vocal_db=0.0, wet=.16):
    v, b = load(vocals), load(instrumental)
    shift = 0
    if original:
        o = load(original)
        v, shift = line_up(o, v)
        target = level(o) * 10 ** (.8 / 20)
    else:
        target = level(b) * 1.25
    v = synth.highpass(v, 85, 2)
    v = v - .35 * synth.bands(v, [(330, 110, 1.0)])                                        # 去掉悶悶的部分
    v = deess(comp(comp(v, 2.2, 6), 3.5, 1, .003, .07))
    v = synth.shelf(v, 7500, 2.2) + .18 * synth.bands(v, [(3300, 1100, 1.0)])
    v *= target / level(v) * 10 ** (vocal_db / 20)
    n = max(v.shape[1], b.shape[1])
    v, b = (np.pad(x, ((0, 0), (0, n - x.shape[1]))) for x in (v, b))
    fx = synth.highpass(synth.reverb(v, 1.9, 5200) * wet + synth.delay(v, .26, .25, 3) * wet * .45, 260, 1)
    k = int(.02 * SR)                                                                      # 有人唱歌時，伴奏中頻稍微讓開
    e = np.sqrt((np.pad(v, ((0, 0), (0, -n % k))) ** 2).mean(axis=0).reshape(-1, k).mean(axis=1))
    g = np.interp(np.arange(n), np.arange(len(e)) * k, np.convolve(np.clip(e / target, 0, 1), np.ones(9) / 9, "same"))
    b = b - synth.bands(b, [(2400, 1100, .22)]) * g
    return v + fx + b, round(shift, 1)


def finish(x, title, artist="", lyrics="", credits=(), loudness=-13.0, folder=None):
    x = synth.master(x, loudness)
    on = np.flatnonzero(np.abs(x).max(axis=0) > 10 ** (-52 / 20))
    if len(on):
        x = x[:, max(0, on[0] - int(.05 * SR)): min(x.shape[1], on[-1] + int(.6 * SR))].copy()
    f = min(int(.3 * SR), x.shape[1] // 10)
    x[:, -f:] *= np.linspace(1, 0, f)
    d = Path(folder) if folder else outdir("demo") / safe(title)
    d.mkdir(parents=True, exist_ok=True)
    w = fresh(d, safe(title), ".wav")
    save_wav(w, x, bits=24)
    m = encode(w, w.with_suffix(".mp3"), dict(title=title, artist=artist, date=str(date.today().year), comment="AI-assisted production"))
    info = [f"歌名：{title}"] + ([f"演唱：{artist}（本人授權的 AI 歌聲模型）"] if artist else []) + [f"完成日期：{date.today()}", "", "製作方式：", *[f"- {c}" for c in credits], "- 發布時請標示這首歌有使用 AI 製作，各平台規定不同，上架前請確認。"] + (["", "歌詞：", lyrics.strip()] if lyrics else [])
    t = w.with_name(w.stem + " 製作資訊.txt")
    t.write_text("\n".join(info) + "\n", "utf-8")
    return dict(wav=str(w), mp3=str(m), info=str(t), seconds=round(x.shape[1] / SR, 1), loudness_lufs=round(synth.lufs(x), 1), peak_db=round(float(20 * np.log10(np.abs(x).max())), 1))


def swap(path, title, voice, lyrics="", pitch=None, vocal_db=0.0, artist=None):
    import song
    import voice as V
    w = outdir("demo") / safe(title) / "工作檔"
    st = song.split(path, w)
    c = V.convert(voice, st["vocals"], w / "本人人聲.wav", pitch)
    x, sh = mix(c["file"], st["instrumental"], st["vocals"], vocal_db)
    r = finish(x, title, artist or voice, lyrics, ["詞曲與伴奏：ACE-Step 1.5（開源模型，MIT 授權）", "人聲分離：Demucs", "歌聲：使用者本人錄音訓練的模型（Applio）", "混音與母帶：ai-music-maker"])
    return dict(**r, voice=c, aligned_ms=sh, stems=str(w))


def full(title, style, lyrics, voice=None, **k):
    import song
    import voice as V
    if voice and not V._state(voice).get("model"):
        raise MusicError(f"「{voice}」還沒有訓練好的聲音，請先錄音和訓練")
    if voice:
        r = V.summary(voice)["range_hz"].get("median", 220)
        style = f"{style}, {'male' if r < 185 else 'female'} lead vocal, clear and dry upfront vocal, solo singer"
    s = song.make(title, style, lyrics, **k)
    if voice:
        return dict(**swap(s["files"][0], title, voice, lyrics), other_takes=s["files"][1:])
    return dict(**finish(load(s["files"][0]), title, "", lyrics, ["詞曲、演唱與伴奏：ACE-Step 1.5（開源模型，MIT 授權）", "母帶：ai-music-maker"]), other_takes=s["files"][1:])


def main():
    utf8(); reexec("sing", "torch", "diffusers")
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("cmd", choices=["full", "swap", "mix", "master"]); a.add_argument("file", nargs="?")
    a.add_argument("--title", default="demo"); a.add_argument("--artist", default=""); a.add_argument("--style", default=""); a.add_argument("--lyrics"); a.add_argument("--voice"); a.add_argument("--vocals"); a.add_argument("--instrumental"); a.add_argument("--original")
    a.add_argument("--seconds", type=float, default=180); a.add_argument("--bpm", type=int); a.add_argument("--key"); a.add_argument("--lang", default="zh"); a.add_argument("--count", type=int, default=2); a.add_argument("--seed", type=int); a.add_argument("--pitch", type=int); a.add_argument("--vocal-db", type=float, default=0); a.add_argument("--loudness", type=float, default=-13)
    o = a.parse_args()
    ly = Path(o.lyrics).read_text("utf-8") if o.lyrics else ""
    try:
        if o.cmd == "full":
            r = full(o.title, o.style, ly, o.voice, seconds=o.seconds, bpm=o.bpm, key=o.key, lang=o.lang, count=o.count, seed=o.seed)
        elif o.cmd == "swap":
            r = swap(o.file, o.title, o.voice, ly, o.pitch, o.vocal_db, o.artist or None)
        elif o.cmd == "mix":
            x, sh = mix(o.vocals, o.instrumental, o.original, o.vocal_db)
            r = finish(x, o.title, o.artist, ly, ["混音與母帶：ai-music-maker"], o.loudness)
        else:
            r = finish(load(o.file), o.title, o.artist, ly, ["母帶：ai-music-maker"], o.loudness)
        print(json.dumps(r, ensure_ascii=False, indent=1))
    except MusicError as e:
        sys.exit(f"錯誤：{e}")


if __name__ == "__main__":
    main()
