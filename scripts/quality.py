"""交件前的客觀檢查。你聽不到聲音，所以用量的：響度、破音、咬字、音準。有門檻，沒過就不要交。
  python quality.py 歌.wav [--vocal 人聲.wav --backing 伴奏.wav] [--lyrics lyrics.json 或 歌詞.txt]
同一個問題最多重做 3 次，還是沒過就把目前最好的版本給使用者聽，並說清楚哪裡沒過。"""
import argparse, difflib, json, re, subprocess, sys
from pathlib import Path

import numpy as np
from common import MusicError, ffmpeg, load, utf8

LIMIT = dict(lufs=(-16, -9), clip=.0002, silence=.35, words=.5, pitch=15)


def lyric_text(p):
    t = Path(p).read_text("utf-8")
    if str(p).endswith(".json"):
        return json.loads(t)
    return [dict(text=x) for x in t.splitlines() if x.strip() and not x.strip().startswith("[")]


def words(path, lines):
    """語音辨識聽到的字，有多少跟歌詞同音。歌聲本來就難辨識，AI 導唱約 0.8，換聲後約 0.7"""
    from faster_whisper import WhisperModel
    from pypinyin import lazy_pinyin
    r = subprocess.run([ffmpeg(), "-v", "error", "-i", str(path), "-ac", "1", "-ar", "16000", "-f", "f32le", "-"], capture_output=True); x = np.frombuffer(r.stdout, np.float32)
    m = WhisperModel("small", device="cpu", compute_type="int8"); f = lambda t: lazy_pinyin("".join(re.findall(r"[\w]", t))); hit = lambda a, b: sum(q.size for q in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())
    G = [lines[i:i + 3] for i in range(0, len(lines), 3)] if "start" in lines[0] else [lines]; got = n = 0
    for g in G:                                                                             # 有時間的歌詞三句一段來聽，整首一起聽分數會忽高忽低
        s = x[int(max(0, g[0]["start"] - .4) * 16000):int((g[-1]["end"] + .5) * 16000)] if "start" in g[0] else x; a = f("".join(q["text"] for q in g)); b = f("".join(q.text for q in m.transcribe(s, beam_size=3, condition_on_previous_text=False)[0])); got += hit(a, b); n += len(a)
    return round(got / max(1, n), 2)


def check(song, vocal=None, backing=None, lyrics=None):
    import synth
    x = load(song); r = dict(file=str(song), seconds=round(x.shape[1] / 44100, 1), lufs=round(float(synth.lufs(x)), 1), clipped=round(float((np.abs(x) > .999).mean()), 6)); bad, skip = [], []
    h = 22050; e = np.array([np.sqrt((x[:, i:i + h] ** 2).mean()) for i in range(0, x.shape[1] - h, h)]); r["silence"] = round(float((e < .003).mean()), 2)
    if not LIMIT["lufs"][0] <= r["lufs"] <= LIMIT["lufs"][1]:
        bad.append(f"響度 {r['lufs']} LUFS，應該在 {LIMIT['lufs'][0]} 到 {LIMIT['lufs'][1]} 之間")
    if r["clipped"] > LIMIT["clip"]:
        bad.append("有破音")
    if r["silence"] > LIMIT["silence"]:
        bad.append("沒聲音的時間太長")
    L = lyric_text(lyrics) if lyrics else None
    if vocal:
        v = load(vocal, mono=True)[0]
        if (np.abs(v) > .99).mean() > .0005:
            bad.append("人聲本身就有破音，要從換聲或分離那一步重做")
    if L:
        try:
            r["words"] = words(vocal or song, L)
            if r["words"] < LIMIT["words"]:
                bad.append(f"咬字只辨識出 {r['words']:.0%}，低於 {LIMIT['words']:.0%}")
        except ImportError:
            skip.append("咬字（要裝 requirements/mv.txt）")
    if vocal and backing:
        import tune
        try:
            k = tune.key(load(backing, mono=True)[0]); R = tune.report(v, k, L if L and "start" in L[0] else None); r["key"] = k["name"]; r["off_pitch_percent"] = round(float(np.mean([q["off_percent"] for q in R])), 1) if R else 0; w = [q for q in R if q["off_percent"] > 25]; r["worst"] = sorted(w, key=lambda q: -q["off_percent"])[:8]
            if r["off_pitch_percent"] > LIMIT["pitch"]:
                bad.append(f"平均 {r['off_pitch_percent']}% 的時間離音，高於 {LIMIT['pitch']}%，用 tune.py polish 修")
        except MusicError:
            skip.append("音準（要裝 requirements/mv.txt）")
    r.update(passed=not bad, problems=bad, not_checked=skip, note="分數過了不代表好聽，還是要請使用者聽。"); return r


def main():
    utf8(); a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument("song"); a.add_argument("--vocal"); a.add_argument("--backing"); a.add_argument("--lyrics"); o = a.parse_args()
    try:
        r = check(o.song, o.vocal, o.backing, o.lyrics); print(json.dumps(r, ensure_ascii=False, indent=1)); sys.exit(0 if r["passed"] else 2)
    except MusicError as e:
        sys.exit(f"錯誤：{e}")


if __name__ == "__main__":
    main()
