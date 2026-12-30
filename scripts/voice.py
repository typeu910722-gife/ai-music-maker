"""用使用者自己的聲音：錄音 -> 檢查 -> 訓練 -> 把歌聲換成本人。所有錄音都留在使用者自己的電腦。
  python voice.py doctor                              檢查這台電腦缺什麼
  python voice.py record --name 我                     打開錄音頁（只在本機開啟）
  python voice.py import --name 我 檔案或資料夾         匯入本人用手機錄好的聲音
  python voice.py check  --name 我                     看錄音夠不夠、品質好不好
  python voice.py train  --name 我 [--epochs 300]      開始訓練（背景執行）
  python voice.py status --name 我                     看訓練進度
  python voice.py add-model --name 我 --pth a.pth [--index a.index]   匯入在別處訓練好的模型
  python voice.py convert --name 我 --vocals 人聲.wav -o 本人.wav
  python voice.py delete --name 我 --yes               刪除這個人的所有錄音和模型"""
import argparse, json, os, re, secrets, shutil, subprocess, sys, threading, time, webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import numpy as np
from common import HOME, MusicError, config, ffmpeg, load, safe, save_wav, utf8
import synth

ASSET = Path(__file__).resolve().parent.parent / "assets"
VSR = 48000
CONSENT = "我是{name}。這是我自己的聲音，我同意用這些錄音，訓練我自己的 AI 歌聲模型。"


def vdir(name):
    return HOME / "voices" / safe(name, "me")


def mdir(name):
    """模型代號只用英數，避開訓練工具在中文路徑上的問題。"""
    d = vdir(name)
    f = d / "model_id.txt"
    if not f.exists():
        d.mkdir(parents=True, exist_ok=True)
        f.write_text("voice_" + secrets.token_hex(4))
    return f.read_text().strip()


# ---------- 音高與品質 ----------
def f0_track(x, sr, lo=65, hi=900):
    """自相關法抓音高，回傳有聲部分的頻率。"""
    k = max(1, sr // 12000)
    y = synth.lowpass(x, 2000 * synth.SR / sr) [::k]
    s, n, hop = sr / k, int(.05 * sr / k), int(.02 * sr / k)
    if len(y) < n * 2:
        return np.array([])
    fr = np.lib.stride_tricks.sliding_window_view(y, n)[::hop]
    rms = np.sqrt((fr ** 2).mean(axis=1))
    fr = fr[rms > max(rms.max() * .08, 1e-4)]
    if not len(fr):
        return np.array([])
    fr = (fr - fr.mean(axis=1, keepdims=True)) * np.hanning(n)
    m = 1 << int(np.ceil(np.log2(2 * n)))
    ac = np.fft.irfft(np.abs(np.fft.rfft(fr, m)) ** 2, m)[:, :n]
    w = np.fft.irfft(np.abs(np.fft.rfft(np.hanning(n), m)) ** 2, m)[:n]
    ac = ac / np.maximum(ac[:, :1], 1e-12) / np.maximum(w / w[0], .05)
    a, b = int(s / hi), min(int(s / lo), n * 3 // 4)
    seg = ac[:, a:b]
    pk = seg.max(axis=1)
    first = (seg > pk[:, None] * .9).argmax(axis=1)                   # 取第一個夠高的峰，避免低八度誤判
    out = []
    for r, i, p in zip(seg, first, pk):
        while i + 1 < len(r) and r[i + 1] > r[i]:
            i += 1
        if p > .6:
            out.append(s / (i + a))
    return np.array(out)


def quality(x, sr, room=None):
    """檢查一段錄音。room = 環境音的音量，用來判斷會不會太吵。"""
    n = int(.05 * sr)
    if len(x) < sr * .5:
        return dict(ok=False, seconds=len(x) / sr, voiced=0, issues=["太短了，請重錄"])
    fr = x[: len(x) // n * n].reshape(-1, n)
    db = 20 * np.log10(np.sqrt((fr ** 2).mean(axis=1)) + 1e-9)
    loud, floor = np.percentile(db, 90), np.percentile(db, 5)
    v = db > max((room + 8) if room is not None else -90, loud - 28)
    clip = float((np.abs(x) > .985).mean())
    iss = []
    if clip > 2e-4:
        iss.append("爆音了，麥克風離遠一點或把音量調小")
    if loud < -38:
        iss.append("太小聲，靠近麥克風一點")
    if room is not None and loud - room < 24:
        iss.append("背景太吵，關掉冷氣、風扇或換個安靜的房間")
    if v.mean() < .25:
        iss.append("大部分是空白，請再錄一次")
    return dict(ok=not iss, seconds=round(len(x) / sr, 1), voiced=round(float(v.sum() * .05), 1), level_db=round(float(loud), 1), snr_db=round(float(loud - (room if room is not None else floor)), 1), issues=iss)


def summary(name):
    d = vdir(name) / "raw"
    it = {}
    for f in sorted(d.glob("*.wav")):
        j = f.with_suffix(".json")
        if j.exists():
            it[f.stem] = json.loads(j.read_text("utf-8"))
    use = {k: v for k, v in it.items() if k not in ("consent", "noise") and v.get("ok")}
    mins = sum(v["voiced"] for v in use.values()) / 60
    sing = sum(v["voiced"] for k, v in use.items() if k.startswith("s")) / 60
    con = it.get("consent", {}).get("ok", False)
    need = []
    if not con:
        need.append("還沒錄本人同意聲明")
    if mins < 5:
        need.append(f"有效錄音 {mins:.1f} 分鐘，至少要 5 分鐘，建議 10 分鐘以上")
    if sing < 2:
        need.append(f"唱歌的部分只有 {sing:.1f} 分鐘，建議至少 2 分鐘，不然高音會不穩")
    rng = {}
    fs = [np.array(v["f0"]) for k, v in use.items() if v.get("f0") and k.startswith("s")] or [np.array(v["f0"]) for v in use.values() if v.get("f0")]
    if fs:
        allf = np.concatenate(fs)
        rng = dict(low=round(float(np.percentile(allf, 8))), median=round(float(np.median(allf))), high=round(float(np.percentile(allf, 94))))
    return dict(name=name, consent=con, minutes=round(mins, 1), singing_minutes=round(sing, 1), range_hz=rng, ready=con and mins >= 5, better_with=need,
                redo=[dict(id=k, issues=v["issues"]) for k, v in it.items() if not v.get("ok")])


def store(name, key, x, sr):
    d = vdir(name) / "raw"
    d.mkdir(parents=True, exist_ok=True)
    save_wav(d / f"{key}.wav", x, sr, 24)
    nf = d / "noise.json"
    if key == "noise":
        n = int(.05 * sr)
        lv = float(np.median(20 * np.log10(np.sqrt((x[: len(x) // n * n].reshape(-1, n) ** 2).mean(axis=1)) + 1e-9))) if len(x) > n else -90.0
        q = dict(ok=lv < -48, seconds=round(len(x) / sr, 1), voiced=0, room_db=round(lv, 1), issues=[] if lv < -48 else ["環境聲音偏大，關掉冷氣或風扇、關上窗戶會更好"])
    else:
        q = quality(x, sr, json.loads(nf.read_text("utf-8")).get("room_db") if nf.exists() else None)
    if key == "consent":
        q["recorded_at"] = datetime.now().isoformat(timespec="seconds"); q["statement"] = CONSENT.format(name=name)
        if q["voiced"] < 3:
            q["ok"] = False; q["issues"] = q["issues"] or ["同意聲明要完整唸完"]
    elif key != "noise":
        f = f0_track(x, sr)
        q["f0"] = [round(float(v), 1) for v in (np.percentile(f, np.linspace(3, 97, 40)) if len(f) > 20 else [])]
    (d / f"{key}.json").write_text(json.dumps(q, ensure_ascii=False), "utf-8")
    return {k: v for k, v in q.items() if k != "f0"}


# ---------- 錄音頁 ----------
def serve(name, port=0, open_browser=True):
    token = secrets.token_urlsafe(18)
    html = (ASSET / "recorder.html").read_text("utf-8")

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def out(self, code, body, typ="application/json; charset=utf-8"):
            b = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)).encode("utf-8")
            self.send_response(code); self.send_header("Content-Type", typ); self.send_header("Content-Length", str(len(b))); self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(b)

        def allowed(self):
            return self.headers.get("Host", "") in (f"127.0.0.1:{srv.server_port}", f"localhost:{srv.server_port}")

        def do_GET(self):
            if not self.allowed() or self.path.split("?")[0] != f"/{token}/":
                return self.out(404, {"error": "not found"})
            boot = json.dumps(dict(name=name, consent=CONSENT.format(name=name), summary=summary(name)), ensure_ascii=False).replace("<", "\\u003c")
            self.out(200, html.replace("__BOOT__", boot), "text/html; charset=utf-8")

        def do_POST(self):
            m = re.fullmatch(rf"/{re.escape(token)}/(save|finish)/([a-z0-9_]{{1,24}})\?sr=(\d{{4,6}})", self.path)
            n = int(self.headers.get("Content-Length") or 0)
            if not self.allowed() or not m or n > 80_000_000:
                return self.out(403, {"error": "forbidden"})
            raw = self.rfile.read(n)
            if m[1] == "finish":
                self.out(200, summary(name)); threading.Thread(target=srv.shutdown, daemon=True).start(); return
            sr = int(m[3])
            if not 16000 <= sr <= 192000 or n % 4:
                return self.out(400, {"error": "bad audio"})
            try:
                q = store(name, m[2], np.frombuffer(raw, "<f4").astype(float), sr)
                self.out(200, dict(result=q, summary=summary(name)))
            except Exception as e:
                self.out(500, {"error": str(e)})
    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    url = f"http://127.0.0.1:{srv.server_port}/{token}/"
    print(f"錄音頁：{url}\n錄完按「完成」，這個程式就會結束。", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return summary(name)


def import_files(name, paths):
    fs = []
    for p in map(Path, paths):
        fs += [q for q in sorted(p.rglob("*")) if q.suffix.lower() in (".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aac", ".webm", ".mp4")] if p.is_dir() else [p]
    if not fs:
        raise MusicError("沒有找到音檔")
    res = []
    for f in fs:
        x = load(f, VSR, mono=True)[0]
        st = f.stem.lower()
        if st in ("consent", "同意", "同意聲明"):
            res.append(dict(file=f.name, **store(name, "consent", x, VSR))); continue
        kind = "s" if re.search(r"sing|song|唱|歌", st) else "r"
        for i in range(0, max(1, len(x) // (VSR * 60) + (len(x) % (VSR * 60) > VSR * 3))):
            res.append(dict(file=f.name, **store(name, f"{kind}_in_{secrets.token_hex(3)}", x[i * VSR * 60:(i + 1) * VSR * 60], VSR)))
    return dict(imported=res, summary=summary(name))


# ---------- 訓練 ----------
def applio():
    c = config()
    cand = [os.environ.get("APPLIO_DIR"), c.get("applio_dir"), HOME / "Applio", Path.home() / "Applio", "C:/Applio", "D:/Applio", "E:/Applio"]
    for p in cand:
        if p and (Path(p) / "core.py").is_file():
            p = Path(p).resolve()
            py = [os.environ.get("APPLIO_PYTHON"), p / "env/python.exe", p / ".venv/Scripts/python.exe", p / ".venv/bin/python", p / "env/bin/python"]
            py = next((str(q) for q in py if q and Path(q).exists()), None)
            return p, py
    return None, None


def gpu():
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10)
        n, m = r.stdout.strip().splitlines()[0].rsplit(",", 1)
        return dict(name=n.strip(), vram_gb=round(int(m) / 1024, 1))
    except Exception:
        return None


def doctor():
    import importlib.util
    import song
    p, py = applio()
    g = gpu()
    free = shutil.disk_usage(HOME if HOME.exists() else Path.home()).free / 1e9
    r = dict(python=sys.version.split()[0], ffmpeg=bool(ffmpeg(False)), gpu=g, free_disk_gb=round(free), applio=str(p) if p else None, applio_ready=bool(py), song_server=song.alive(), separator=song.separator() is not None, mv_drawing=importlib.util.find_spec("skia") is not None)
    todo = []
    if not r["ffmpeg"]:
        todo.append("pip install imageio-ffmpeg")
    if not r["mv_drawing"]:
        todo.append("要畫 MV：pip install skia-python")
    if not r["song_server"]:
        todo.append("要有人聲的歌：安裝並啟動 ACE-Step 1.5（見 references/setup.md）")
    if not r["separator"]:
        todo.append("要換成本人聲音：pip install demucs")
    if not p:
        todo.append("要訓練本人聲音：安裝 Applio（見 references/setup.md），再執行 voice.py config --applio 資料夾")
    elif not py:
        todo.append("Applio 還沒裝好環境：執行它的 run-applio.bat，第一次會自動安裝")
    if not g:
        todo.append("沒有偵測到 NVIDIA 顯示卡：訓練可改用 Applio 官方的 Google Colab，再用 voice.py add-model 匯入")
    return dict(**r, todo=todo)


def prepare(name):
    """整理成訓練用的資料：去低頻、剪空白、音量一致。"""
    s = summary(name)
    if not s["consent"]:
        raise MusicError("還沒有本人的同意錄音，不能訓練。請本人打開錄音頁唸同意聲明。")
    if s["minutes"] < 5:
        raise MusicError("錄音還不夠：" + "；".join(s["better_with"]))
    src, dst = vdir(name) / "raw", vdir(name) / "dataset"
    import consent
    if consent.sha(src / "consent.wav") not in consent.book():                                 # 重錄過同意聲明就要重新確認
        consent.grant(src / "consent.wav", name, CONSENT.format(name=name))
    consent.need(src / "consent.wav")
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    for j in sorted(src.glob("*.json")):
        q = json.loads(j.read_text("utf-8"))
        if j.stem in ("consent", "noise") or not q.get("ok"):
            continue
        x = load(j.with_suffix(".wav"), VSR, mono=True)[0]
        x = synth.highpass(x, 55 * synth.SR / VSR)
        n = int(.02 * VSR)
        e = 20 * np.log10(np.sqrt((x[: len(x) // n * n].reshape(-1, n) ** 2).mean(axis=1)) + 1e-9)
        on = np.flatnonzero(e > np.percentile(e, 90) - 34)
        x = x[max(0, on[0] - 8) * n:(on[-1] + 12) * n]
        rms = np.sqrt((x ** 2).mean())
        x = np.tanh(x * min(8, .10 / max(rms, 1e-5)) * .9) / .9
        save_wav(dst / f"{j.stem}.wav", x * min(1, .95 / np.abs(x).max()), VSR)
    return dst


def _state(name, **kw):
    f = vdir(name) / "train.json"
    s = json.loads(f.read_text("utf-8")) if f.exists() else {}
    if kw:
        s.update(kw)
        f.write_text(json.dumps(s, ensure_ascii=False, indent=1), "utf-8")
    return s


def train_cmds(name, py, epochs, batch, dev="0"):
    mid, sr, core = mdir(name), "40000", [py, "core.py"]
    cpu = str(min(8, os.cpu_count() or 2))
    return [("下載需要的基礎模型", core + ["prerequisites"]),
            ("切割錄音", core + ["preprocess", "--model-name", mid, "--dataset-path", str((vdir(name) / "dataset").resolve()), "--sample-rate", sr, "--cpu-cores", cpu, "--cut-preprocess", "Automatic", "--normalization-mode", "none"]),
            ("分析音高與音色", core + ["extract", "--model-name", mid, "--f0-method", "rmvpe", "--cpu-cores", cpu, "--gpu", dev, "--sample-rate", sr, "--embedder-model", "contentvec", "--include-mutes", "2"]),
            ("訓練", core + ["train", "--model-name", mid, "--save-every-epoch", str(max(1, min(50, epochs // 4))), "--save-only-latest", "--total-epoch", str(epochs), "--sample-rate", sr, "--batch-size", str(batch), "--gpu", dev, "--index-algorithm", "Auto"])]


def _train_worker(name, epochs, batch, dev):
    p, py = applio()
    log = (vdir(name) / "train.log").open("w", encoding="utf-8", errors="replace")
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}
    try:
        for step, cmd in train_cmds(name, py, epochs, batch, dev):
            _state(name, status="running", step=step, updated=time.time())
            log.write(f"\n=== {step}\n"); log.flush()
            r = subprocess.run(cmd, cwd=p, stdout=log, stderr=subprocess.STDOUT, env=env)
            log.flush()
            tail = (vdir(name) / "train.log").read_text("utf-8", errors="replace").split("=== ")[-1]
            if r.returncode or re.search(r"(training|extraction|preprocessing|generation) failed", tail, re.I):     # 它失敗時也可能回傳 0
                raise MusicError(f"「{step}」失敗，詳情看 train.log")
        m = find_model(name, p)
        _state(name, status="done", step="完成", model=m, updated=time.time())
    except Exception as e:
        _state(name, status="failed", error=str(e), updated=time.time())


def find_model(name, p):
    mid = mdir(name)
    logs = Path(os.environ.get("APPLIO_LOGS_DIR") or p / "logs") / mid
    ps = [q for q in logs.glob(f"{mid}_*e_*s.pth")]
    if not ps:
        raise MusicError(f"找不到訓練好的模型（{logs}）")
    best = max(ps, key=lambda q: int(re.search(r"_(\d+)e_", q.name)[1]))
    out = vdir(name) / "model"
    out.mkdir(exist_ok=True)
    shutil.copy2(best, out / "voice.pth")
    ix = next(iter(logs.glob("*.index")), None)
    if ix:
        shutil.copy2(ix, out / "voice.index")
    return dict(pth=str(out / "voice.pth"), index=str(out / "voice.index") if ix else "", source=best.name)


def train(name, epochs=300, batch=None, dev=None, wait=False):
    p, py = applio()
    if not py:
        raise MusicError("還沒裝好 Applio。" + "；".join(doctor()["todo"]))
    st = _state(name)
    if st.get("status") == "running" and time.time() - st.get("started", 0) < 86400 and _alive(st.get("pid")):
        raise MusicError("已經在訓練了，用 status 看進度")
    prepare(name)
    g = gpu()
    dev = dev if dev is not None else ("0" if g else "-")
    batch = batch or (4 if not g or g["vram_gb"] < 7 else 8 if g["vram_gb"] < 14 else 12)
    _state(name, status="running", step="準備", epochs=epochs, started=time.time(), error=None)
    if wait:
        _train_worker(name, epochs, batch, dev)
        return status(name)
    k = dict(creationflags=0x00000008 | 0x00000200) if os.name == "nt" else dict(start_new_session=True)
    pr = subprocess.Popen([sys.executable, __file__, "_worker", "--name", name, "--epochs", str(epochs), "--batch", str(batch), "--gpu", dev], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **k)
    _state(name, pid=pr.pid)
    return dict(status="running", pid=pr.pid, epochs=epochs, batch=batch, note="已在背景開始訓練，紀錄在 train.log，可用 status 查進度。關機會中斷。")


def _alive(pid):
    if not pid:
        return False
    if os.name == "nt":
        r = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True, errors="replace")
        return str(pid) in r.stdout
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def status(name):
    s = _state(name)
    if not s:
        return dict(status="none", note="還沒開始訓練", recordings=summary(name))
    f = vdir(name) / "train.log"
    if f.exists():
        t = f.read_text("utf-8", errors="replace")
        e = re.findall(r"epoch[=\s:]+(\d+)", t, re.I)
        if e:
            s["epoch_now"] = int(e[-1])
        if s.get("status") == "failed":
            s["log_tail"] = t[-900:]
    if s.get("status") == "running" and s.get("pid") and not _alive(s["pid"]):
        s = _state(name, status="failed", error="訓練程式中斷了（可能關機或記憶體不足），可以重新 train")
    return s


def add_model(name, pth, index=None):
    if not summary(name)["consent"]:
        raise MusicError("匯入模型前，也要有本人的同意錄音")
    if not Path(pth).is_file():
        raise MusicError(f"找不到 {pth}")
    out = vdir(name) / "model"
    out.mkdir(parents=True, exist_ok=True)
    shutil.copy2(pth, out / "voice.pth")
    if index:
        shutil.copy2(index, out / "voice.index")
    m = dict(pth=str(out / "voice.pth"), index=str(out / "voice.index") if index else "", source=Path(pth).name)
    _state(name, status="done", step="已匯入", model=m)
    return m


def choose_pitch(name, vocals):
    """伴奏的調不能動，所以只用整個八度去靠近本人的音域。"""
    r = summary(name)["range_hz"]
    x = load(vocals, 24000, mono=True)[0]
    f = f0_track(x[: 24000 * 90], 24000)
    if not r or len(f) < 50:
        return 0, None
    med = float(np.median(f))
    lo, hi = np.log2(r["low"]) , np.log2(max(r["high"], r["low"] * 1.6))
    cost = {k: np.mean(np.maximum(0, lo - np.log2(f) - k / 12) + np.maximum(0, np.log2(f) + k / 12 - hi)) + abs(k) * .004 for k in (-12, 0, 12)}
    return min(cost, key=cost.get), round(med)


def convert(name, vocals, out, pitch=None, index_rate=.5, protect=.33):
    m = _state(name).get("model")
    if not m or not Path(m["pth"]).exists():
        raise MusicError("這個聲音還沒有訓練好的模型")
    p, py = applio()
    if not py:
        raise MusicError("還沒裝好 Applio")
    vocals, out = Path(vocals).resolve(), Path(out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    med = None
    if pitch is None:
        pitch, med = choose_pitch(name, vocals)
    tmp = vdir(name) / f"_in_{secrets.token_hex(3)}.wav"
    save_wav(tmp, load(vocals, 44100, mono=True), 44100)
    res = tmp.with_name(tmp.stem + "_out.wav")
    cmd = [py, "core.py", "infer", "--input-path", str(tmp.resolve()), "--output-path", str(res.resolve()), "--pth-path", str(Path(m["pth"]).resolve()), "--index-path", str(Path(m["index"]).resolve()) if m.get("index") else "",
           "--pitch", str(int(pitch)), "--index-rate", str(index_rate if m.get("index") else 0), "--protect", str(protect), "--f0-method", "rmvpe", "--embedder-model", "contentvec", "--export-format", "WAV"]
    try:
        r = subprocess.run(cmd, cwd=p, capture_output=True, text=True, encoding="utf-8", errors="replace", env={**os.environ, "PYTHONUTF8": "1"})
        if r.returncode or not res.exists():
            raise MusicError("換聲音失敗：" + ((r.stdout or "") + (r.stderr or ""))[-500:])
        shutil.move(str(res), out)
    finally:
        tmp.unlink(missing_ok=True)
        res.unlink(missing_ok=True)
    return dict(file=str(out), pitch=int(pitch), source_median_hz=med)


def delete(name):
    d = vdir(name)
    if not d.exists():
        raise MusicError(f"沒有「{name}」的資料")
    mid = mdir(name)
    p, _ = applio()
    shutil.rmtree(d)
    if p and (Path(os.environ.get("APPLIO_LOGS_DIR") or p / "logs") / mid).exists():
        shutil.rmtree(Path(os.environ.get("APPLIO_LOGS_DIR") or p / "logs") / mid)
    return dict(deleted=name)


def main():
    utf8()
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("cmd", choices="doctor config record import check train status add-model convert delete _worker".split()); a.add_argument("files", nargs="*")
    a.add_argument("--name", default="me"); a.add_argument("--port", type=int, default=0); a.add_argument("--no-open", action="store_true"); a.add_argument("--epochs", type=int, default=300); a.add_argument("--batch", type=int); a.add_argument("--gpu")
    a.add_argument("--pth"); a.add_argument("--index"); a.add_argument("--vocals"); a.add_argument("-o", "--out"); a.add_argument("--pitch", type=int); a.add_argument("--applio"); a.add_argument("--song-server"); a.add_argument("--yes", action="store_true"); a.add_argument("--wait", action="store_true")
    o = a.parse_args()
    n = o.name
    try:
        if o.cmd == "_worker":
            return _train_worker(n, o.epochs, o.batch or 4, o.gpu or "-")
        if o.cmd == "delete" and not o.yes:
            raise MusicError("刪除後救不回來，確定要刪請加 --yes")
        r = {"doctor": doctor, "config": lambda: config(applio_dir=o.applio, song_server=o.song_server), "record": lambda: serve(n, o.port, not o.no_open), "import": lambda: import_files(n, o.files), "check": lambda: summary(n),
             "train": lambda: train(n, o.epochs, o.batch, o.gpu, o.wait), "status": lambda: status(n), "add-model": lambda: add_model(n, o.pth, o.index), "convert": lambda: convert(n, o.vocals, o.out or "voice.wav", o.pitch), "delete": lambda: delete(n)}[o.cmd]()
        print(json.dumps(r, ensure_ascii=False, indent=1))
    except MusicError as e:
        sys.exit(f"錯誤：{e}")


if __name__ == "__main__":
    main()
