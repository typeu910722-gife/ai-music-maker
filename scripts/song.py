"""有人聲的整首歌：用開源的 ACE-Step 1.5。支援兩種裝法：
  A. 官方版（NVIDIA 顯示卡）：啟動 start_api_server，預設 http://127.0.0.1:8001
  B. acestep.cpp（一般 CPU、AMD、Mac 也能跑，只是比較慢）：設定資料夾就好
  python song.py make --title 歌名 --style "英文曲風描述" --lyrics 歌詞.txt [--seconds 180] [--count 2]
  python song.py split 歌曲.wav -o 資料夾        把人聲和伴奏分開（需要 demucs）"""
import argparse, importlib.util, json, os, shutil, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path
from common import MusicError, config, fresh, outdir, safe, utf8


def base():
    return (os.environ.get("ACESTEP_URL") or config().get("song_server") or "http://127.0.0.1:8001").rstrip("/")


def _req(path, body=None, timeout=60, raw=False):
    h = {"Content-Type": "application/json"}
    k = os.environ.get("ACESTEP_API_KEY")
    if k:
        h["Authorization"] = "Bearer " + k
    r = urllib.request.Request(base() + path, None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8"), h)
    op = urllib.request.build_opener(urllib.request.ProxyHandler({})) if urllib.parse.urlparse(base()).hostname in ("127.0.0.1", "localhost") else urllib.request.build_opener()
    with op.open(r, timeout=timeout) as f:
        d = f.read()
    if raw:
        return d
    j = json.loads(d)
    if j.get("code", 200) != 200 or j.get("error"):
        raise MusicError(f"歌曲伺服器回報錯誤：{j.get('error')}")
    return j.get("data")


def cpp():
    """acestep.cpp 的執行檔與模型資料夾"""
    d = os.environ.get("ACESTEP_CPP") or config().get("acestep_cpp")
    if not d:
        return None
    d = Path(d)
    for b in (d / "build", d / "build/Release", d / "build/bin", d):
        for e in ("", ".exe"):
            if (b / f"ace-lm{e}").is_file() and (b / f"ace-synth{e}").is_file():
                m = Path(os.environ.get("ACESTEP_MODELS") or config().get("acestep_models") or d / "models")
                return dict(lm=str(b / f"ace-lm{e}"), synth=str(b / f"ace-synth{e}"), models=m) if any(m.glob("*.gguf")) else None
    return None


def alive():
    if cpp():
        return "acestep.cpp"
    try:
        _req("/health", timeout=3)
        return base()
    except Exception:
        return None


def simp(t):
    """模型讀簡體比較準，字幕還是用原本的繁體。"""
    try:
        import opencc
        return opencc.OpenCC("t2s").convert(t)
    except ImportError:
        return t


def submit(style, lyrics, seconds=180, bpm=None, key=None, lang="zh", count=2, seed=None, quality=True):
    b = dict(prompt=style, lyrics=simp(lyrics) if lang == "zh" else lyrics, vocal_language=lang, audio_duration=float(seconds), audio_format="wav", batch_size=max(1, min(4, count)), thinking=bool(quality), use_cot_caption=False)
    if bpm:
        b["bpm"] = int(bpm)
    if key:
        b["key_scale"] = key
    if seed is not None:
        b.update(use_random_seed=False, seed=int(seed))
    try:
        return _req("/release_task", b)["task_id"]
    except urllib.error.URLError as e:
        raise MusicError(f"連不到歌曲伺服器 {base()}（{e.reason if hasattr(e, 'reason') else e}）。請先啟動 ACE-Step 的 start_api_server，做法見 references/setup.md")


def poll(task):
    d = _req("/query_result", {"task_id_list": [task]})
    d = d[0] if isinstance(d, list) else d
    st = int(d.get("status", 0))
    if st == 2:
        raise MusicError(f"生成失敗：{str(d.get('result'))[:300]}")
    return json.loads(d["result"]) if st == 1 else None


def fetch(items, title):
    out = []
    for it in items:
        u = it["file"]
        q = u if u.startswith("/v1/audio") else "/v1/audio?path=" + urllib.parse.quote(u, safe="")
        f = fresh(outdir("songs"), safe(title), ".wav")
        f.write_bytes(_req(q, timeout=300, raw=True))
        out.append(str(f))
    return out


def _cpp_make(c, title, style, lyrics, seconds, bpm, key, lang, count, seed):
    work = outdir("songs") / ("_" + safe(title) + "_work")
    work.mkdir(exist_ok=True)
    ms = sorted(c["models"].glob("*.gguf"))
    lm = max((m for m in ms if "-lm-" in m.name), key=lambda m: m.stat().st_size, default=None)
    dit = max((m for m in ms if m.name.startswith("acestep-v15")), key=lambda m: ("xl" in m.name, m.stat().st_size), default=None)
    if not lm or not dit:
        raise MusicError(f"{c['models']} 裡少了模型檔（需要 lm、acestep-v15、Qwen3-Embedding、vae 四種 gguf）")
    out = []
    for i in range(count):
        for f in work.glob("request*"):
            f.unlink()
        r = dict(caption=style, lyrics=simp(lyrics) if lang == "zh" else lyrics, duration=float(seconds), bpm=int(bpm or 0), keyscale=key or "", timesignature="4", vocal_language=lang, seed=int(seed if seed is not None else time.time() % 100000) + i, lm_model=lm.name, synth_model=dit.name, output_format="wav24", use_cot_caption=False)
        (work / "request.json").write_text(json.dumps(r, ensure_ascii=False), "utf-8")
        for cmd in ([c["lm"], "--models", str(c["models"]), "--request", "request.json", "--max-seq", "4096"], [c["synth"], "--models", str(c["models"]), "--request", "request0.json"]):
            p = subprocess.run(cmd, cwd=work, capture_output=True, text=True, encoding="utf-8", errors="replace")
            if p.returncode:
                raise MusicError("生成失敗：" + (p.stdout + p.stderr)[-500:])
        w = next(iter(work.glob("request0*.wav")), None)
        if not w:
            raise MusicError("沒有產生音檔")
        f = fresh(outdir("songs"), safe(title), ".wav")
        shutil.move(str(w), f)
        if (work / "request0.json").exists():                                               # 旋律計畫，之後可以同旋律再唱一版
            shutil.copy(work / "request0.json", f.with_suffix(".plan.json"))
        out.append(str(f))
    shutil.rmtree(work, ignore_errors=True)
    return out


def make(title, style, lyrics, seconds=180, bpm=None, key=None, lang="zh", count=2, seed=None, timeout=3600):
    if not 10 <= seconds <= 600:
        raise MusicError("歌曲長度要在 10 到 600 秒之間")
    if not (style or "").strip():
        raise MusicError("要寫曲風描述")
    lyrics = lyrics.strip() or "[Instrumental]"
    c = cpp()
    if c:
        fs = _cpp_make(c, title, style, lyrics, seconds, bpm, key, lang, count, seed)
    else:
        t, t0 = submit(style, lyrics, seconds, bpm, key, lang, count, seed), time.time()
        while (r := poll(t)) is None:
            if time.time() - t0 > timeout:
                raise MusicError(f"等太久了，任務代號 {t}，可以稍後再查")
            time.sleep(3)
        fs = fetch(r, title)
    Path(fs[0]).with_suffix(".txt").write_text(f"歌名：{title}\n曲風：{style}\n\n{lyrics}\n", "utf-8")
    return dict(files=fs, title=title)


def separator():
    if importlib.util.find_spec("demucs"):
        return [sys.executable, "-m", "demucs"]
    if shutil.which("demucs"):
        return ["demucs"]
    from common import env_python
    if (env_python("sing").parents[1] / "ok").exists():
        return [str(env_python("sing")), "-m", "demucs"]
    return None


def split(path, out, model="htdemucs_ft"):
    s = separator()
    if not s:
        raise MusicError("要分離人聲，跟使用者說大小，他同意後執行 ai_music.py install sing --yes")
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(s + ["-n", model, "--two-stems", "vocals", "--float32", "-o", str(out / "_d"), str(path)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    v = next(iter((out / "_d").rglob("vocals.wav")), None)
    if r.returncode or not v:
        raise MusicError("人聲分離失敗：" + (r.stdout + r.stderr)[-500:])
    a, b = out / "vocals.wav", out / "instrumental.wav"
    shutil.move(str(v), a); shutil.move(str(v.with_name("no_vocals.wav")), b); shutil.rmtree(out / "_d")
    return dict(vocals=str(a), instrumental=str(b))


def main():
    utf8()
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("cmd", choices=["make", "split", "alive"]); a.add_argument("file", nargs="?"); a.add_argument("-o", "--out", default=".")
    a.add_argument("--title", default="新歌"); a.add_argument("--style", default=""); a.add_argument("--lyrics"); a.add_argument("--seconds", type=float, default=180); a.add_argument("--bpm", type=int); a.add_argument("--key"); a.add_argument("--lang", default="zh"); a.add_argument("--count", type=int, default=2); a.add_argument("--seed", type=int)
    o = a.parse_args()
    try:
        if o.cmd == "alive":
            r = dict(server=alive())
        elif o.cmd == "split":
            r = split(o.file, o.out)
        else:
            r = make(o.title, o.style, Path(o.lyrics).read_text("utf-8") if o.lyrics else "", o.seconds, o.bpm, o.key, o.lang, o.count, o.seed)
        print(json.dumps(r, ensure_ascii=False, indent=1))
    except MusicError as e:
        sys.exit(f"錯誤：{e}")


if __name__ == "__main__":
    main()
